"""4.6.6(CELL-191) QnA 도구 공통 데이터 묶음·인자 파서·원장/근거 조립 헬퍼 (`qna/tool_common.py`, 담당 A).

핵심 규칙:
- 금액은 천원(`KRW_THOUSAND`) `StrictInt`, 비율·증감률은 `Decimal`만 사용한다(`float` 계산 금지).
- 버전 승인 상태는 Fail-Closed다: `version_approval_statuses`에 명시되지 않은 비기준 버전(`version_id != ctx.base_version_id`)은
  기본 `UNAPPROVED`로 취급해 LLM `version_id` 인자를 통한 미승인 자료 우회를 차단한다.
- `reconcile`·`audit`·`openai`를 직접 import하지 않는다.
"""
from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
import re
from typing import TYPE_CHECKING, Any, Protocol

from contracts import (
    YEAR_MONTH_PATTERN,
    ApprovalStatus,
    BoundSlot,
    ExplanationDoc,
    MonthlyPnl,
    ReportRPrime,
    SheetType,
    SlotDirection,
    SlotFavorability,
)
from gap_ranker_contrib import to_eok
from llm_client import LLMClient
from qna.auth_filter import AuthDecision, most_conservative_status
from qna.evidence_masking import mask_evidence_sentence
from qna.schemas import (
    EvidenceDocument,
    LedgerFact,
    MaskedEvidenceItem,
    Provenance,
    QnARequestContext,
    ToolExecutionResult,
    ToolStatus,
)

if TYPE_CHECKING:
    from vector_store import ReasonVectorStore

_YEAR_MONTH_RE = re.compile(YEAR_MONTH_PATTERN)
RPrimeBuilder = Callable[..., ReportRPrime]


class ReasonSearcher(Protocol):
    """Tier-2 소명 검색 전용 주입점(R'·F6용 `vector_store`와 분리).

    질문 임베딩과 정규화된 필터를 받아 `{"id", "document", "metadata": {"org_id", "org_name",
    "account_code", "year_month", "approval_status"}}` 레코드 목록을 돌려준다.

    - `query_embedding`은 `llm_client` 기본 모델의 3,072차원 원본이다. 차원 자르기·정규화는 어댑터 몫이다.
    - `top_k`는 보통 5다. 백엔드가 조직·계정 필터를 일부만 지원하면 어댑터가 최대 20건을 가져와 거른 뒤
      `top_k`로 자른다(필터로 0건이 되면 호출부가 인메모리 검색으로 조용히 폴백하기 때문).
    """

    def __call__(
        self,
        *,
        query_embedding: Sequence[float],
        org_ids: tuple[str, ...],
        year_month_from: str,
        year_month_to: str,
        account_codes: frozenset[str] | None,
        top_k: int,
    ) -> Sequence[Mapping[str, Any]]: ...


@dataclass
class _IdAllocator:
    """요청 단위 단조 증가 ID 발급기(멀티턴 `fact_id`·`ref_alias` 충돌 방지)."""

    fact_seq: int = 0
    ref_seq: int = 0

    def next_fact_id(self) -> str:
        self.fact_seq += 1
        return f"F_{self.fact_seq:04d}"

    def next_ref_alias(self) -> str:
        self.ref_seq += 1
        return f"REF-{self.ref_seq:02d}"


@dataclass(frozen=True)
class _ToolBundle:
    """도구 5종이 공유하는 읽기 전용 데이터·의존성 묶음."""

    monthly_pnl: tuple[MonthlyPnl, ...]
    explanations: tuple[ExplanationDoc, ...]
    vector_store: ReasonVectorStore | None
    llm_client: LLMClient | None
    r_prime_builder: RPrimeBuilder
    pnl_approval_statuses: Mapping[tuple[str, str, str], ApprovalStatus]
    version_pnl_map: Mapping[str, tuple[MonthlyPnl, ...]] | None
    version_approval_statuses: Mapping[str, ApprovalStatus]
    account_names: Mapping[str, str]
    allocator: _IdAllocator = field(default_factory=_IdAllocator)
    reason_searcher: ReasonSearcher | None = None


def _auth_error(decision: AuthDecision) -> ToolExecutionResult:
    return ToolExecutionResult(
        status=decision.status,
        error_code=decision.error_code,
        message=decision.message,
    )


def _arg_error(message: str) -> ToolExecutionResult:
    return ToolExecutionResult(
        status=ToolStatus.TOOL_TIMEOUT_OR_ERROR,
        error_code="INVALID_ARGUMENTS",
        message=message,
    )


# 인자 오류 메시지: 틀린 인자 하나와 기대 형식만 알려 준다(LLM 자가 교정용, 금액·원장 값 미포함)
_ACCOUNT_CODES_MSG = 'account_codes는 계정 코드 문자열 배열이어야 합니다(예: ["5200"]). 특정 계정이 없으면 인자를 생략하세요.'
_SHEET_TYPE_MSG = f"sheet_type 허용값: {', '.join(st.value for st in SheetType)} (생략 가능)."


def _year_month_msg(name: str) -> str:
    return f'{name}는 배열이 아닌 "YYYY-MM" 형식의 단일 문자열이어야 합니다(예: "2026-09").'


def _non_empty_str_msg(name: str) -> str:
    return f"{name}는 비어 있지 않은 문자열이어야 합니다."


def _positive_int_msg(name: str) -> str:
    return f"{name}는 1 이상의 정수여야 합니다(생략 가능)."


def _first_arg_error(*checks: tuple[bool, str]) -> ToolExecutionResult | None:
    """(통과 여부, 메시지) 중 처음 실패한 인자 하나만 지목한다."""
    for ok, message in checks:
        if not ok:
            return _arg_error(message)
    return None


def _unknown_account_error(bundle: _ToolBundle, account_codes: Collection[str] | None) -> ToolExecutionResult | None:
    """데이터에 없는 계정 코드면 허용 코드 목록(코드·계정명만)을 안내한다.

    상태는 NO_DATA_FOUND로 둬야 오케스트레이터가 단계 소진 시 "데이터 없음"으로 거절하고,
    error_code=INVALID_ARGUMENTS로 안내 메시지를 [TRACE]에 전달한다.
    """
    if not account_codes or not bundle.account_names:
        return None
    unknown = sorted(set(account_codes) - bundle.account_names.keys())
    if not unknown:
        return None
    allowed = ", ".join(f"{code}({name})" for code, name in sorted(bundle.account_names.items()))
    return ToolExecutionResult(
        status=ToolStatus.NO_DATA_FOUND,
        error_code="INVALID_ARGUMENTS",
        message=(
            f"데이터에 없는 계정 코드입니다: {unknown}. 허용 계정 코드: {allowed}. "
            "질문한 계정이 목록에 없으면 다른 코드로 바꾸지 말고 조회를 멈추세요."
        ),
    )


def _parse_year_month(value: Any) -> str | None:
    if isinstance(value, str) and _YEAR_MONTH_RE.fullmatch(value):
        return value
    return None


def _parse_sheet_type(value: Any) -> tuple[SheetType | None, bool]:
    if value is None:
        return None, True
    if not isinstance(value, str):
        return None, False
    try:
        return SheetType(value), True
    except ValueError:
        return None, False


def _parse_account_codes(value: Any) -> tuple[frozenset[str] | None, bool]:
    if value is None:
        return None, True
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        return None, False
    cleaned: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            return None, False
        cleaned.append(item)
    return (frozenset(cleaned), True) if cleaned else (None, False)


def _parse_positive_int(value: Any, *, default: int, max_value: int) -> int | None:
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        return None
    return min(value, max_value)


def _parse_optional_str(value: Any) -> tuple[str | None, bool]:
    if value is None:
        return None, True
    if isinstance(value, str) and value.strip():
        return value.strip(), True
    return None, False


def _direction(value: int | Decimal | None) -> SlotDirection:
    if value is None or value == 0:
        return SlotDirection.FLAT
    return SlotDirection.UP if value > 0 else SlotDirection.DOWN


def _classify_gap(gap_amount: int, *, is_opex: bool) -> tuple[SlotDirection, SlotFavorability]:
    direction = _direction(gap_amount)
    if direction is SlotDirection.FLAT:
        return direction, SlotFavorability.NEUTRAL
    favorable = (direction is SlotDirection.DOWN) if is_opex else (direction is SlotDirection.UP)
    return direction, (SlotFavorability.FAVORABLE if favorable else SlotFavorability.UNFAVORABLE)


def _make_amount_fact(
    allocator: _IdAllocator,
    provenance: Provenance,
    hint: str,
    amount: int,
    *,
    signed: bool = False,
    direction: SlotDirection = SlotDirection.FLAT,
    favorability: SlotFavorability = SlotFavorability.NEUTRAL,
    rate_decimal: Decimal | None = None,
) -> LedgerFact:
    fact_id = allocator.next_fact_id()
    eok = to_eok(amount)
    formatted = f"{eok:+,.2f}억원" if signed else f"{eok:,.2f}억원"
    slot = BoundSlot(
        slot_id=fact_id,
        formatted=formatted,
        amount_krw_thousand=amount,
        rate_decimal=rate_decimal,
        unit="억원",
        numeric_direction=direction if signed else SlotDirection.FLAT,
        business_favorability=favorability,
        semantic_hint=hint,
    )
    return LedgerFact(fact_id=fact_id, slot=slot, provenance=provenance)


def _make_rate_fact(
    allocator: _IdAllocator,
    provenance: Provenance,
    hint: str,
    rate: Decimal,
    *,
    signed: bool = True,
    formatted: str | None = None,
) -> LedgerFact:
    fact_id = allocator.next_fact_id()
    text = formatted if formatted is not None else (f"{rate:+.2%}" if signed else f"{rate:.1%}")
    slot = BoundSlot(
        slot_id=fact_id,
        formatted=text,
        rate_decimal=rate,
        unit="%",
        numeric_direction=_direction(rate if signed else None),
        business_favorability=SlotFavorability.NEUTRAL,
        semantic_hint=hint,
    )
    return LedgerFact(fact_id=fact_id, slot=slot, provenance=provenance)


def _make_count_fact(
    allocator: _IdAllocator,
    provenance: Provenance,
    hint: str,
    count: int,
    unit: str,
    *,
    signed: bool = False,
) -> LedgerFact:
    fact_id = allocator.next_fact_id()
    slot = BoundSlot(
        slot_id=fact_id,
        formatted=f"{count:+,}{unit}" if signed else f"{count:,}{unit}",
        unit=unit,
        numeric_direction=_direction(count if signed else None),
        business_favorability=SlotFavorability.NEUTRAL,
        semantic_hint=hint,
    )
    return LedgerFact(fact_id=fact_id, slot=slot, provenance=provenance)


def _resolve_default_version_status(
    bundle: _ToolBundle,
    version_id: str,
    ctx: QnARequestContext,
) -> ApprovalStatus:
    """버전 기본 승인 상태를 Fail-Closed로 결정한다(기준 버전 외 미등록 버전은 UNAPPROVED)."""
    if version_id in bundle.version_approval_statuses:
        return bundle.version_approval_statuses[version_id]
    if version_id == ctx.base_version_id:
        return ApprovalStatus.APPROVED
    return ApprovalStatus.UNAPPROVED


def _row_status(
    bundle: _ToolBundle,
    row: MonthlyPnl,
    version_id: str,
    ctx: QnARequestContext,
) -> ApprovalStatus:
    key = (row.org_id, row.account_code, row.year_month)
    default_status = _resolve_default_version_status(bundle, version_id, ctx)
    row_status = bundle.pnl_approval_statuses.get(key)
    if row_status is None:
        return default_status
    return most_conservative_status(default_status, row_status)


def _resolve_version_rows(
    bundle: _ToolBundle,
    requested_version_id: str | None,
    ctx: QnARequestContext,
) -> tuple[str, tuple[MonthlyPnl, ...], ApprovalStatus]:
    version_id = requested_version_id or ctx.base_version_id
    default_status = _resolve_default_version_status(bundle, version_id, ctx)
    if bundle.version_pnl_map is not None:
        return version_id, bundle.version_pnl_map.get(version_id, ()), default_status
    if requested_version_id is not None and requested_version_id != ctx.base_version_id:
        return version_id, (), default_status
    return version_id, bundle.monthly_pnl, default_status


def _make_pnl_provenance(row: MonthlyPnl, version_id: str, status: ApprovalStatus, tag: str) -> Provenance:
    return Provenance(
        org_id=row.org_id,
        org_name=row.org_name,
        account_code=row.account_code,
        account_name=row.account_name,
        year_month=row.year_month,
        version_id=version_id,
        approval_status=status,
        source_row_id=f"{tag}:{version_id}:{row.org_id}:{row.account_code}:{row.year_month}",
    )


def _make_evidence_pair(
    allocator: _IdAllocator,
    *,
    doc_id: str,
    org_id: str,
    org_name: str,
    account_code: str,
    account_name: str,
    year_month: str,
    version_id: str,
    approval_status: ApprovalStatus,
    raw_sentences: tuple[str, ...],
) -> tuple[EvidenceDocument, MaskedEvidenceItem]:
    ref_alias = allocator.next_ref_alias()
    ev_doc = EvidenceDocument(
        ref_alias=ref_alias,
        doc_id=doc_id,
        org_id=org_id,
        org_name=org_name,
        account_code=account_code,
        account_name=account_name,
        year_month=year_month,
        version_id=version_id,
        approval_status=approval_status,
        sentences=raw_sentences,
    )
    masked_item = MaskedEvidenceItem(
        ref_alias=ref_alias,
        org_id=org_id,
        org_name=org_name,
        account_code=account_code,
        account_name=account_name,
        year_month=year_month,
        version_id=version_id,
        approval_status=approval_status,
        masked_sentences=tuple(mask_evidence_sentence(s) for s in raw_sentences),
    )
    return ev_doc, masked_item


def _default_r_prime_builder(**kwargs: Any) -> ReportRPrime:
    from report_r_prime_builder import build_report_r_prime

    return build_report_r_prime(**kwargs)
