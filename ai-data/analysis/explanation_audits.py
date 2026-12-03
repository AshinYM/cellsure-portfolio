"""회차(월) 단위 소명 검증(R') 응답 생성 (CELL-227 · FR-M6-14).

패키지 경계 규칙(`AGENTS.md` 4장 3번):
- `reconcile/`·`audit/`를 직접 import하지 않고 `report_r_prime_builder.build_report_r_prime`만 호출한다.
- 최상위 응답은 BE `AnalysisService` 계약에 맞춰 JSON 객체(`ExplanationAuditReport`)로 반환한다.
- 응답 타입은 BE·FE 연동이 확정되면 `contracts.py`로 옮긴다.

공개 함수 `build_explanation_audits` 계약:
- 정렬·범위: 응답 `items`는 대상 갭 절대액이 큰 순(동률은 `org_id`·`account_code`·`doc_id` 순)이며,
  `included_statuses`에 이번 검증에 적용된 승인 상태 범위를, `excluded_counts`에 입력 로더 단계에서 사유 코드별로
  제외된 건수(0건 초과는 코드명 순, 없으면 `{}`)를 담는다(0건 응답의 원인 구분·"N건 중 M건 검증 제외" 안내용).
- LLM 호출(예상, 재시도 제외): 소명 N건 × (라벨링 1 + 결함 판정 1, `enable_logic_defects=False`면 라벨링만)
  + 임베딩 0~1회. 첫 호출 전에 `check_dry_run`으로 `max_calls`와 비교하고, 부족하면 `LLMBudgetExceeded`로
  비용을 쓰기 전에 중단한다. `defect_llm_client`를 주면 결함 판정 호출은 그 클라이언트 예산으로 따로 점검한다.
  실호출 10회 초과 사전 확인 규칙(`AGENTS.md` 2장)에 따라 `confirm_over_threshold=False`(기본)에서는 중단되며,
  운영자가 한도를 정해 둔 서버 입구에서만 `confirm_over_threshold=True`로 넘긴다.
- 임베딩(12/2 Chroma 미사용 결정): `use_embeddings=True`이고 직전 6개월 승인 `#일회성` 이력이 2건 이상 있는 셀이
  있을 때만 `llm_client.embed_texts`를 1회 배치 호출한다(`use_embeddings=False`면 0회). 임베딩 호출·응답 검증이
  실패하면 월 전체를 실패시키지 않고 경고 로그만 남긴 채 해당 소명을 "임베딩 미제공 — 수동 확인 필요"(보완 질문·markdown)로
  낮춰 진행한다. 예산 초과(`LLMBudgetExceeded`)는 그대로 전파한다.
- 승인·손익·권한 규칙: 과거 이력 대조(F6)는 `include_unapproved=True`일 때도 항상 `APPROVED` 이력만 사용한다.
  손익표는 `(org_id, account_code, year_month)`당 1행이어야 하며 어느 월이든 중복이면 LLM 호출 전에 `ValueError`를 낸다.
  같은 칸·같은 달에 소명이 여러 건이면 각각 칸 전체 갭과 개별 대조한다(분할 소명의 합산이 아니다).
  이 함수에는 조직 권한 필터가 없으므로 호출하는 쪽이 요청자 권한으로 먼저 걸러 넘겨야 한다.
- 전파 예외: `ValueError`, `TypeError`, `LookupError`, `LabelingProtocolError`, `LLMBudgetExceeded`, `RuntimeError`.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import logging
import re

from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator

from contracts import (
    YEAR_MONTH_PATTERN,
    ApprovalStatus,
    ExplanationDoc,
    MonthlyPnl,
    NonEmpty,
    ReconciliationStatus,
    ReportRPrime,
    YearMonth,
)
from gap_ranker_contrib import shift_month
from llm_client import LLMBudgetExceeded, LLMClient
from report_r_prime_builder import build_report_r_prime
from vector_store import VALID_UNAPPROVED_REASONS, UnapprovedReason

logger = logging.getLogger(__name__)
_FROZEN = ConfigDict(frozen=True, extra="forbid")
_YEAR_MONTH_RE = re.compile(YEAR_MONTH_PATTERN)
_CHRONIC_LOOKBACK_MONTHS = 6
_ONE_OFF_TAG = "#일회성"
_CHRONIC_MIN_HISTORY_HITS = 2


class ExplanationAuditItem(BaseModel):
    """회차 소명 검증 결과 1건(현업 제출 소명 원문 + 통합 리포트 R')."""

    model_config = _FROZEN

    source_text: NonEmpty
    report: ReportRPrime


class ExplanationAuditReport(BaseModel):
    """회차(월) 단위 소명 검증 통합 응답 (BE `POST /explanation-audits` JSON 객체)."""

    model_config = _FROZEN

    year_month: YearMonth
    total_count: StrictInt = Field(ge=0)
    defect_count: StrictInt = Field(ge=0)
    reclassified_count: StrictInt = Field(ge=0)
    status_counts: dict[ReconciliationStatus, StrictInt]
    # 이번 검증에 적용된 승인 상태 범위. 0건 응답이 "승인본만 봤다"인지 "소명이 없다"인지 구분하는 데 쓴다.
    included_statuses: tuple[ApprovalStatus, ...] = Field(min_length=1)
    # 입력 로더 단계에서 사유 코드별로 제외된 항목 건수(예: DUPLICATE_ACCOUNT_GAP, REASON_WITHOUT_GAP).
    excluded_counts: dict[NonEmpty, StrictInt] = Field(default_factory=dict)
    items: tuple[ExplanationAuditItem, ...]

    @model_validator(mode="after")
    def _check_consistency(self) -> "ExplanationAuditReport":
        if any(count < 0 for count in self.excluded_counts.values()):
            raise ValueError("excluded_counts의 건수는 0 이상이어야 합니다")
        if self.total_count != len(self.items):
            raise ValueError("total_count가 items 개수와 다릅니다")
        outside = [item.report.doc_id for item in self.items if item.report.approval_status not in self.included_statuses]
        if outside:
            raise ValueError(f"included_statuses 밖의 승인 상태 소명이 포함되었습니다: {outside}")
        doc_ids = [item.report.doc_id for item in self.items]
        if len(set(doc_ids)) != len(doc_ids):
            raise ValueError("items에 중복된 doc_id가 있습니다")
        wrong_months = [item.report.doc_id for item in self.items if item.report.year_month != self.year_month]
        if wrong_months:
            raise ValueError(f"응답 year_month({self.year_month})와 다른 소명이 포함되었습니다: {wrong_months}")
        expected_defects = sum(1 for item in self.items if item.report.detected_defects)
        if self.defect_count != expected_defects:
            raise ValueError("defect_count가 결함 탐지 건수와 다릅니다")
        expected_reclassified = sum(1 for item in self.items if item.report.audit.is_reclassified_to_structural)
        if self.reclassified_count != expected_reclassified:
            raise ValueError("reclassified_count가 구조적_경상 재분류 건수와 다릅니다")
        actual_counts = Counter(item.report.reconciliation.status for item in self.items)
        expected_counts = {status: actual_counts.get(status, 0) for status in ReconciliationStatus}
        if self.status_counts != expected_counts:
            raise ValueError("status_counts가 items의 정합성 상태 집계와 다릅니다")
        return self


def _validate_options(
    *,
    year_month: str,
    include_unapproved: bool,
    unapproved_reason: UnapprovedReason,
    exclude_rejected: bool,
    use_embeddings: bool,
    enable_logic_defects: bool,
    defect_model: str | None,
    confirm_over_threshold: bool,
) -> frozenset[ApprovalStatus]:
    if not isinstance(year_month, str) or not _YEAR_MONTH_RE.fullmatch(year_month):
        raise ValueError(f"유효한 year_month(YYYY-MM) 형식이 아닙니다: {year_month!r}")
    if not isinstance(include_unapproved, bool):
        raise TypeError("include_unapproved는 bool이어야 합니다.")
    if not isinstance(exclude_rejected, bool):
        raise TypeError("exclude_rejected는 bool이어야 합니다.")
    if not isinstance(use_embeddings, bool):
        raise TypeError("use_embeddings는 bool이어야 합니다.")
    if not isinstance(enable_logic_defects, bool):
        raise TypeError(f"enable_logic_defects는 bool이어야 합니다: {enable_logic_defects!r}")
    if defect_model is not None and not isinstance(defect_model, str):
        raise TypeError(f"defect_model은 문자열 또는 None이어야 합니다: {defect_model!r}")
    if not isinstance(confirm_over_threshold, bool):
        raise TypeError(f"confirm_over_threshold는 bool이어야 합니다: {confirm_over_threshold!r}")
    if not include_unapproved:
        return frozenset({ApprovalStatus.APPROVED})
    if unapproved_reason not in VALID_UNAPPROVED_REASONS:
        raise ValueError(
            "미승인·반려 소명 열람은 허용된 사유(VERSION_COMPARISON 또는 EXPLANATION_VERIFICATION)가 필요합니다."
        )
    if exclude_rejected:
        return frozenset({ApprovalStatus.APPROVED, ApprovalStatus.UNAPPROVED})
    return frozenset({ApprovalStatus.APPROVED, ApprovalStatus.UNAPPROVED, ApprovalStatus.REJECTED})


def _normalize_excluded_counts(excluded_counts: Mapping[str, int] | None) -> dict[str, int]:
    """입력 로더 제외 건수 사전을 검증·정규화한다(0건 항목 제외, 코드명 순 정렬)."""
    if excluded_counts is None:
        return {}
    if not isinstance(excluded_counts, Mapping):
        raise TypeError(f"excluded_counts는 Mapping 또는 None이어야 합니다: {type(excluded_counts).__name__}")
    normalized: dict[str, int] = {}
    for reason, count in excluded_counts.items():
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError(f"excluded_counts의 사유 코드는 비어 있지 않은 문자열이어야 합니다: {reason!r}")
        if isinstance(count, bool) or not isinstance(count, int):
            raise TypeError(f"excluded_counts의 건수는 정수여야 합니다: {reason!r}={count!r}")
        if count < 0:
            raise ValueError(f"excluded_counts의 건수는 0 이상이어야 합니다: {reason!r}={count}")
        if count > 0:
            normalized[reason.strip()] = count
    return dict(sorted(normalized.items()))


def _month_cells(pnl: Sequence[MonthlyPnl], year_month: str) -> dict[tuple[str, str], MonthlyPnl]:
    """당월 칸 색인을 만든다. 월과 상관없는 중복 행은 F6가 LLM 호출 뒤에야 거절하므로 여기서 먼저 막는다."""
    seen: set[tuple[str, str, str]] = set()
    cells: dict[tuple[str, str], MonthlyPnl] = {}
    for row in pnl:
        key = (row.org_id, row.account_code, row.year_month)
        if key in seen:
            raise ValueError(f"손익표에 같은 칸이 두 번 있습니다: {key}")
        seen.add(key)
        if row.year_month == year_month:
            cells[(row.org_id, row.account_code)] = row
    return cells


def _select_target_docs(
    explanations: Sequence[ExplanationDoc],
    cells: dict[tuple[str, str], MonthlyPnl],
    *,
    year_month: str,
    allowed_statuses: frozenset[ApprovalStatus],
) -> list[ExplanationDoc]:
    """당월·허용된 승인 상태의 검증 대상 소명만 고른다(정합성 갭은 R'가 손익표 칸 차이로 직접 계산한다)."""
    seen_ids: set[str] = set()
    target_docs: list[ExplanationDoc] = []
    for doc in explanations:
        if doc.doc_id in seen_ids:
            raise ValueError(f"소명 목록에 중복된 doc_id가 있습니다: {doc.doc_id}")
        seen_ids.add(doc.doc_id)
        meta = doc.metadata
        if meta.year_month != year_month or meta.approval_status not in allowed_statuses:
            continue
        if (meta.org_id, meta.account_code) not in cells:
            raise ValueError(f"손익표에 없는 칸의 소명입니다: {doc.doc_id}")
        target_docs.append(doc)
    return target_docs


def _plan_embedding_docs(
    target_docs: Sequence[ExplanationDoc],
    all_docs: Sequence[ExplanationDoc],
    *,
    year_month: str,
) -> list[ExplanationDoc]:
    """CHRONIC_ONE_OFF 대조가 필요한 대상 소명과 직전 6개월 승인 `#일회성` 이력(임베딩할 문서)을 고른다.

    당월 소명이 일회성인지는 F5 라벨링 뒤에야 알 수 있으므로, 이력이 2건 이상인 셀의 대상 소명은 성격과
    무관하게 선제로 포함한다(최대 1회 배치, 필요 없으면 결과만 쓰이지 않는다).
    """
    lookback_months = {shift_month(year_month, -offset) for offset in range(1, _CHRONIC_LOOKBACK_MONTHS + 1)}
    target_cells = {(doc.metadata.org_id, doc.metadata.account_code) for doc in target_docs}
    history_by_cell: dict[tuple[str, str], list[ExplanationDoc]] = {}
    for doc in all_docs:
        meta = doc.metadata
        cell = (meta.org_id, meta.account_code)
        if (
            meta.approval_status is ApprovalStatus.APPROVED
            and meta.year_month in lookback_months
            and cell in target_cells
            and _ONE_OFF_TAG in meta.tags
        ):
            history_by_cell.setdefault(cell, []).append(doc)

    cells_needing_embeddings = {
        cell for cell, docs in history_by_cell.items() if len(docs) >= _CHRONIC_MIN_HISTORY_HITS
    }
    to_embed: list[ExplanationDoc] = [
        doc for doc in target_docs if (doc.metadata.org_id, doc.metadata.account_code) in cells_needing_embeddings
    ]
    for cell in sorted(cells_needing_embeddings):
        to_embed.extend(history_by_cell[cell])
    return to_embed


def _check_vectors(vectors: Sequence[Sequence[float]], expected_count: int) -> None:
    if len(vectors) != expected_count:
        raise ValueError(f"임베딩 응답 개수({len(vectors)})가 요청 개수({expected_count})와 다릅니다")
    dimensions = {len(vector) for vector in vectors}
    if len(dimensions) != 1 or 0 in dimensions:
        raise ValueError(f"임베딩 벡터 차원이 비어 있거나 서로 다릅니다: {sorted(dimensions)}")


def _embed_docs(to_embed: Sequence[ExplanationDoc], llm_client: LLMClient) -> dict[str, list[float]]:
    """고른 문서를 `embed_texts` 1회 배치로 임베딩한다(문서가 없으면 호출하지 않는다).

    호출이나 응답 검증이 실패하면 경고만 남기고 빈 결과를 돌려준다. 그러면 R'가 해당 소명을
    "임베딩 미제공 — 수동 확인 필요"로 낮춰 진행한다. 예산 초과(`LLMBudgetExceeded`)는 그대로 전파한다.
    """
    if not to_embed:
        return {}
    try:
        vectors = llm_client.embed_texts([doc.text for doc in to_embed])
        _check_vectors(vectors, len(to_embed))
    except LLMBudgetExceeded:
        raise
    except Exception as exc:  # noqa: BLE001 - 임베딩 장애는 월 전체를 막지 않고 수동 확인으로 낮춘다
        logger.warning(
            "임베딩 불가로 반복 일회성 대조를 수동 확인으로 낮춥니다: %s (대상 %d건)", type(exc).__name__, len(to_embed),
        )
        return {}
    return {doc.doc_id: vector for doc, vector in zip(to_embed, vectors)}


def _check_call_budget(
    doc_count: int,
    embedding_calls: int,
    llm_client: LLMClient,
    *,
    enable_logic_defects: bool,
    defect_llm_client: LLMClient | None,
    confirm_over_threshold: bool,
) -> None:
    """소명 1건당 라벨링 1회 + 결함 판정 1회(+임베딩)의 예상 호출 수를 첫 호출 전에 클라이언트별로 점검한다.

    재시도·Structured Output 재호출은 포함하지 않은 추정이므로 `max_calls`에는 여유를 둬야 한다.
    """
    defect_calls = doc_count if enable_logic_defects else 0
    if defect_llm_client is None:
        llm_client.check_dry_run(
            doc_count, doc_count + defect_calls + embedding_calls, confirm_over_threshold=confirm_over_threshold,
        )
        return
    llm_client.check_dry_run(doc_count, doc_count + embedding_calls, confirm_over_threshold=confirm_over_threshold)
    if defect_calls:
        defect_llm_client.check_dry_run(doc_count, defect_calls, confirm_over_threshold=confirm_over_threshold)


def _assemble_report(
    items: Sequence[ExplanationAuditItem],
    *,
    year_month: str,
    included_statuses: tuple[ApprovalStatus, ...],
    excluded_counts: Mapping[str, int] | None = None,
) -> ExplanationAuditReport:
    """검증 결과를 갭 절대액 큰 순으로 정렬하고 건수 집계를 채워 응답으로 묶는다(0건도 같은 경로)."""
    ordered = sorted(
        items,
        key=lambda item: (
            -abs(item.report.reconciliation.target_gap),
            item.report.org_id,
            item.report.account_code,
            item.report.doc_id,
        ),
    )
    counts = Counter(item.report.reconciliation.status for item in ordered)
    return ExplanationAuditReport(
        year_month=year_month,
        total_count=len(ordered),
        defect_count=sum(1 for item in ordered if item.report.detected_defects),
        reclassified_count=sum(1 for item in ordered if item.report.audit.is_reclassified_to_structural),
        status_counts={status: counts.get(status, 0) for status in ReconciliationStatus},
        included_statuses=included_statuses,
        excluded_counts=dict(excluded_counts or {}),
        items=tuple(ordered),
    )


def _validate_workers(
    max_workers: int,
    worker_llm_factory: Callable[[], LLMClient] | None,
    worker_defect_llm_factory: Callable[[], LLMClient] | None,
    *,
    enable_logic_defects: bool,
    defect_llm_client: LLMClient | None,
) -> None:
    if isinstance(max_workers, bool) or not isinstance(max_workers, int) or max_workers < 1:
        raise ValueError(f"max_workers는 1 이상의 정수여야 합니다: {max_workers!r}")
    if max_workers == 1:
        return
    if worker_llm_factory is None:
        raise ValueError("max_workers > 1이면 건별 독립 LLMClient를 만드는 worker_llm_factory가 필요합니다.")
    if enable_logic_defects and defect_llm_client is not None and worker_defect_llm_factory is None:
        raise ValueError("결함 판정 클라이언트를 쓰는 병렬 실행은 worker_defect_llm_factory가 필요합니다(클라이언트 공유 금지).")


@dataclass(frozen=True)
class _AuditContext:
    """건마다 같은, 읽기 전용 검증 설정(스레드 간 공유해도 안전하다)."""

    monthly_pnl: Sequence[MonthlyPnl]
    explanations: Sequence[ExplanationDoc]
    year_month: str
    include_unapproved: bool
    unapproved_reason: UnapprovedReason
    embeddings: dict[str, list[float]]
    enable_logic_defects: bool
    defect_model: str | None


def _audit_one(
    doc: ExplanationDoc, ctx: _AuditContext, llm_client: LLMClient, defect_llm_client: LLMClient | None,
) -> ExplanationAuditItem:
    report = build_report_r_prime(
        org_id=doc.metadata.org_id, account_code=doc.metadata.account_code, year_month=ctx.year_month,
        doc_id=doc.doc_id, monthly_pnl=ctx.monthly_pnl, llm_client=llm_client, explanations=ctx.explanations,
        include_unapproved=ctx.include_unapproved, unapproved_reason=ctx.unapproved_reason,
        query_embedding=ctx.embeddings.get(doc.doc_id), history_embeddings=ctx.embeddings or None,
        enable_logic_defects=ctx.enable_logic_defects, defect_llm_client=defect_llm_client,
        defect_model=ctx.defect_model,
    )
    return ExplanationAuditItem(source_text=doc.text, report=report)


def _audit_serial(
    target_docs: Sequence[ExplanationDoc], ctx: _AuditContext, llm_client: LLMClient, defect_llm_client: LLMClient | None,
) -> list[ExplanationAuditItem]:
    return [_audit_one(doc, ctx, llm_client, defect_llm_client) for doc in target_docs]


def _audit_parallel(
    target_docs: Sequence[ExplanationDoc],
    ctx: _AuditContext,
    *,
    max_workers: int,
    worker_llm_factory: Callable[[], LLMClient],
    worker_defect_llm_factory: Callable[[], LLMClient] | None,
) -> list[ExplanationAuditItem]:
    """소명마다 독립 LLMClient를 만들어 병렬로 검증한다. 결과 순서는 입력(직렬)과 같고, 첫 예외는 그대로 전파한다."""

    def task(doc: ExplanationDoc) -> ExplanationAuditItem:
        defect = worker_defect_llm_factory() if worker_defect_llm_factory is not None else None
        return _audit_one(doc, ctx, worker_llm_factory(), defect)

    with ThreadPoolExecutor(max_workers=min(max_workers, len(target_docs))) as pool:
        futures = [pool.submit(task, doc) for doc in target_docs]
        try:
            return [future.result() for future in futures]
        except BaseException:
            for pending in futures:
                pending.cancel()  # 아직 시작하지 않은 건은 취소한다(진행 중인 건은 끝나길 기다린다)
            raise


def _run_audits(
    target_docs: Sequence[ExplanationDoc],
    to_embed: Sequence[ExplanationDoc],
    llm_client: LLMClient,
    *,
    ctx_args: Mapping[str, object],
    confirm_over_threshold: bool,
    defect_llm_client: LLMClient | None,
    max_workers: int,
    worker_llm_factory: Callable[[], LLMClient] | None,
    worker_defect_llm_factory: Callable[[], LLMClient] | None,
) -> list[ExplanationAuditItem]:
    """호출 수 선점검과 임베딩(둘 다 메인 스레드 1회)을 마친 뒤 직렬 또는 병렬로 소명을 검증한다."""
    _check_call_budget(
        len(target_docs), 1 if to_embed else 0, llm_client,
        enable_logic_defects=bool(ctx_args["enable_logic_defects"]), defect_llm_client=defect_llm_client,
        confirm_over_threshold=confirm_over_threshold,
    )
    ctx = _AuditContext(embeddings=_embed_docs(to_embed, llm_client), **ctx_args)  # type: ignore[arg-type]
    if max_workers == 1 or worker_llm_factory is None:
        return _audit_serial(target_docs, ctx, llm_client, defect_llm_client)
    return _audit_parallel(
        target_docs, ctx, max_workers=max_workers, worker_llm_factory=worker_llm_factory,
        worker_defect_llm_factory=worker_defect_llm_factory,
    )


def build_explanation_audits(
    monthly_pnl: Sequence[MonthlyPnl],
    explanations: Sequence[ExplanationDoc],
    llm_client: LLMClient,
    *,
    year_month: str,
    include_unapproved: bool = False,
    unapproved_reason: UnapprovedReason = "NONE",
    exclude_rejected: bool = True,
    use_embeddings: bool = True,
    enable_logic_defects: bool = True,
    defect_llm_client: LLMClient | None = None,
    defect_model: str | None = None,
    confirm_over_threshold: bool = False,
    excluded_counts: Mapping[str, int] | None = None,
    max_workers: int = 1,
    worker_llm_factory: Callable[[], LLMClient] | None = None,
    worker_defect_llm_factory: Callable[[], LLMClient] | None = None,
) -> ExplanationAuditReport:
    """소명 1건당 검증 결과 R'를 일괄 생성한다(계약은 모듈 독스트링). `max_workers > 1`이면 소명마다 `worker_*_factory()`로
    만든 독립 클라이언트로 병렬 검증하고, 기본 1은 공유 클라이언트로 직렬 실행한다."""
    allowed_statuses = _validate_options(
        year_month=year_month, include_unapproved=include_unapproved, unapproved_reason=unapproved_reason,
        exclude_rejected=exclude_rejected, use_embeddings=use_embeddings,
        enable_logic_defects=enable_logic_defects, defect_model=defect_model,
        confirm_over_threshold=confirm_over_threshold,
    )
    _validate_workers(max_workers, worker_llm_factory, worker_defect_llm_factory,
                      enable_logic_defects=enable_logic_defects, defect_llm_client=defect_llm_client)
    normalized_excluded = _normalize_excluded_counts(excluded_counts)
    included_statuses = tuple(status for status in ApprovalStatus if status in allowed_statuses)
    cells = _month_cells(monthly_pnl, year_month)
    target_docs = _select_target_docs(explanations, cells, year_month=year_month, allowed_statuses=allowed_statuses)
    if not target_docs:
        return _assemble_report([], year_month=year_month, included_statuses=included_statuses, excluded_counts=normalized_excluded)

    to_embed = _plan_embedding_docs(target_docs, explanations, year_month=year_month) if use_embeddings else []
    ctx_args = {"monthly_pnl": monthly_pnl, "explanations": explanations, "year_month": year_month,
                "include_unapproved": include_unapproved, "unapproved_reason": unapproved_reason,
                "enable_logic_defects": enable_logic_defects, "defect_model": defect_model}
    audited_items = _run_audits(
        target_docs, to_embed, llm_client, ctx_args=ctx_args, confirm_over_threshold=confirm_over_threshold,
        defect_llm_client=defect_llm_client, max_workers=max_workers, worker_llm_factory=worker_llm_factory,
        worker_defect_llm_factory=worker_defect_llm_factory,
    )
    return _assemble_report(audited_items, year_month=year_month, included_statuses=included_statuses, excluded_counts=normalized_excluded)


__all__ = [
    "ExplanationAuditItem",
    "ExplanationAuditReport",
    "build_explanation_audits",
]
