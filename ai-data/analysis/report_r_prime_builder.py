"""P2 소명 검증 통합 리포트 R' 빌더 (담당 B · FR-M6-14 · CELL-207).

패키지 경계 규칙(`AGENTS.md` 4장 3번):
- `reconcile/`(F5 금액 정합성)와 `audit/`(F6 과거 이력 대조 감사)를 함께 import할 수 있는 유일한 모듈이다.
- 패키지 내부 모듈을 직접 import하지 않고 각 패키지의 `__init__.py` 공개 `__all__`만 사용한다.
- 조직 권한 검증(`allowed_org_ids`)은 호출부(`qna/tools.py`·`qna/auth_filter.py`)에서
  R' 호출 전에 Fail-Closed로 완료하므로, 이 모듈은 `org_ids` 인자를 받지 않는다.
- 미승인·반려 소명 열람 선택 인자(`include_unapproved`, `unapproved_reason`)는
  `vector_store.py`와 동일한 이름·허용 값을 사용하며 당월 검증 대상 조회에만 적용한다.
  F6 과거 이력 대조는 `AGENTS.md` 4장 3번에 따라 항상 `APPROVED` 이력만 사용한다.
- `FR-M6-14`: 판별 결과는 참고용이며 승인·반려를 자동 결정하지 않는다.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from decimal import ROUND_HALF_UP, Decimal
import re
from typing import Any

from audit import AuditResult, audit_explanation
from contracts import (
    PLACEHOLDER_ID_PATTERN,
    AmountDirection,
    ApprovalStatus,
    AuditAlertCode,
    AuditSummary,
    ExplanationDoc,
    ExplanationMeta,
    ImpactNature,
    MentionedAmountItem,
    MonthlyPnl,
    ReconciliationStatus,
    ReconciliationSummary,
    ReportRPrime,
    SheetType,
)
from gap_ranker_contrib import to_eok
from llm_client import LLMClient
from reconcile import reconcile_explanation
from vector_store import (
    MISSING_APPROVAL_STATUS,
    VALID_UNAPPROVED_REASONS,
    ReasonVectorStore,
    UnapprovedReason,
    approval_status_label,
)

_PLACEHOLDER_RE = re.compile(PLACEHOLDER_ID_PATTERN.removeprefix("^").removesuffix("$"))
_PCT_QUANT = Decimal("0.1")
_HUNDRED = Decimal("100")

_NATURE_PRIORITY: dict[ImpactNature, int] = {
    ImpactNature.TIMING: 0,
    ImpactNature.ONE_OFF: 1,
    ImpactNature.RECURRING: 2,
    ImpactNature.UNKNOWN: 3,
}
_TIMING_TAGS = frozenset({"#시점차_이연", "#매출이연", "#집행이연", "#선집행이연", "#이연회수"})
_ONE_OFF_TAGS = frozenset({"#일회성", "#일회성_회계조정"})

_STATUS_KO: dict[ReconciliationStatus, str] = {
    ReconciliationStatus.MATCHED: "일치",
    ReconciliationStatus.UNDER_EXPLAINED: "과소 소명",
    ReconciliationStatus.OVER_EXPLAINED: "과다 소명",
    ReconciliationStatus.NO_AMOUNT_MENTIONED: "금액 미기재",
    ReconciliationStatus.SIGN_MISMATCH: "부호 불일치",
}
_ALERT_FOLLOWUP_QUESTIONS: dict[AuditAlertCode, str] = {
    AuditAlertCode.CHRONIC_ONE_OFF: (
        "[반복 일회성 점검] 과거 6개월 내 유사 일회성 소명이 반복되었습니다. "
        "구조적·경상 요인 여부와 연간 계획 반영 필요성을 확인해 주세요."
    ),
    AuditAlertCode.ZOMBIE_TIMING: (
        "[이연 회수 점검] 최근 3개월 내 동일 방향 이연이 연속되었으나 회수 이력이 확인되지 않습니다. "
        "실제 회수 일정과 실현 가능성을 보완해 주세요."
    ),
    AuditAlertCode.PHANTOM_REVERSAL: (
        "[전월 추정 역분개 확인] 직전 2개월 손익에서 반대 방향 갭이 확인되지 않습니다. "
        "전월 추정 계상 내역과 역분개 근거를 보완해 주세요."
    ),
}
_MIXED_ACCOUNTING_QUESTION = (
    "[회계 처리 구분 확인] 전월 추정 역분개와 신규 충당·일회성 표현이 혼재되어 있습니다. "
    "회계 처리 항목별 금액을 구분해 주세요."
)
_EMBEDDING_UNAVAILABLE_NOTICE = "임베딩 미제공으로 반복 일회성 대조 불가(수동 확인 필요)"
_EMBEDDING_UNAVAILABLE_QUESTION = (
    "[반복 일회성 수동 확인] 임베딩 미제공으로 반복 일회성 대조 불가(수동 확인 필요) — "
    "과거 6개월 동일 사유 반복 여부를 직접 확인해 주세요."
)
_FR_M6_14_NOTICE = (
    "> ※ 안내 (FR-M6-14): 본 검증 결과는 검토 참고용이며, 소명의 승인·반려를 자동으로 결정하지 않습니다."
)


def _validate_approval_policy(
    include_unapproved: bool,
    unapproved_reason: UnapprovedReason,
) -> frozenset[ApprovalStatus]:
    """승인본 열람 정책을 Fail-Closed로 검증하고 허용 ApprovalStatus 집합을 반환한다."""
    if not isinstance(include_unapproved, bool):
        raise TypeError("include_unapproved는 bool이어야 합니다.")
    if not include_unapproved:
        return frozenset({ApprovalStatus.APPROVED})
    if unapproved_reason not in VALID_UNAPPROVED_REASONS:
        raise ValueError(
            "미승인·반려 소명 열람은 허용된 사유(VERSION_COMPARISON 또는 EXPLANATION_VERIFICATION)가 필요합니다."
        )
    return frozenset({ApprovalStatus.APPROVED, ApprovalStatus.UNAPPROVED, ApprovalStatus.REJECTED})


def _find_target_pnl(
    monthly_pnl: Sequence[MonthlyPnl],
    *,
    org_id: str,
    account_code: str,
    year_month: str,
) -> MonthlyPnl:
    for row in monthly_pnl:
        if row.org_id == org_id and row.account_code == account_code and row.year_month == year_month:
            return row
    raise LookupError(
        f"당월 손익 데이터(MonthlyPnl)를 찾을 수 없습니다: ({org_id}, {account_code}, {year_month})"
    )


def _target_gap_basis(target_doc: ExplanationDoc, monthly_pnl: Sequence[MonthlyPnl]) -> tuple[int, str, SheetType]:
    """F5 비교 기준 (갭, 계정명, 시트). 승인본이 아닌 소명은 승인본 갭이 아니라 소명 자체 갭과 비교한다."""
    meta = target_doc.metadata
    key = {"org_id": meta.org_id, "account_code": meta.account_code, "year_month": meta.year_month}
    if meta.approval_status is ApprovalStatus.APPROVED:
        row = _find_target_pnl(monthly_pnl, **key)
        return row.gap_amount, row.account_name, row.sheet_type
    try:
        account_name = _find_target_pnl(monthly_pnl, **key).account_name
    except LookupError:
        account_name = meta.account_code  # 첫 제출이라 승인 행이 없으면 계정명 대신 계정 코드
    return meta.gap_amount, account_name, meta.sheet_type


def _find_target_in_memory(
    explanations: Sequence[ExplanationDoc],
    *,
    org_id: str,
    account_code: str,
    year_month: str,
    doc_id: str | None,
    allowed_statuses: frozenset[ApprovalStatus],
) -> ExplanationDoc | None:
    matched = [
        doc
        for doc in explanations
        if doc.metadata.org_id == org_id
        and doc.metadata.account_code == account_code
        and doc.metadata.year_month == year_month
        and (doc_id is None or doc.doc_id == doc_id)
        and doc.metadata.approval_status in allowed_statuses
    ]
    if not matched:
        return None
    # doc_id 없이 승인본과 검토 대기 소명이 함께 있으면 검증 대상인 미승인 소명을 고른다.
    matched.sort(key=lambda d: (d.metadata.approval_status is ApprovalStatus.APPROVED, d.doc_id))
    return matched[0]


def _record_to_explanation_doc(
    record: Mapping[str, Any],
) -> tuple[ExplanationDoc, tuple[float, ...] | None, ImpactNature | None]:
    meta = record["metadata"]
    raw_status = meta.get("approval_status", MISSING_APPROVAL_STATUS.value)
    raw_tags = meta.get("raw_tags", [])
    tags = [str(t) for t in raw_tags] if isinstance(raw_tags, (list, tuple)) else []
    doc = ExplanationDoc(
        doc_id=str(record["id"]),
        text=str(record["document"]),
        metadata=ExplanationMeta(
            org_id=str(meta["org_id"]),
            org_name=str(meta["org_name"]),
            account_code=str(meta["account_code"]),
            sheet_type=SheetType(meta["sheet_type"]),
            year_month=str(meta["year_month"]),
            gap_amount=int(meta["gap_amount"]),
            tags=tags,
            approval_status=ApprovalStatus(raw_status),
        ),
    )
    raw_emb = record.get("embedding")
    embedding = tuple(raw_emb) if raw_emb is not None else None
    raw_nature = meta.get("impact_nature")
    stored_nature = ImpactNature(raw_nature) if raw_nature in {n.value for n in ImpactNature} else None
    return doc, embedding, stored_nature


def _find_target_in_vector_store(
    vector_store: ReasonVectorStore,
    *,
    org_id: str,
    account_code: str,
    year_month: str,
    doc_id: str | None,
    include_unapproved: bool,
    unapproved_reason: UnapprovedReason,
    allowed_statuses: frozenset[ApprovalStatus],
) -> tuple[ExplanationDoc, tuple[float, ...] | None, ImpactNature | None] | None:
    records = vector_store.get_by_year_month(
        year_month,
        org_id=org_id,
        include_unapproved=include_unapproved,
        unapproved_reason=unapproved_reason,
    )
    candidates: list[tuple[ExplanationDoc, tuple[float, ...] | None, ImpactNature | None]] = []
    for rec in records:
        meta = rec.get("metadata", {})
        if str(meta.get("account_code", "")) != account_code:
            continue
        if doc_id is not None and str(rec.get("id", "")) != doc_id:
            continue
        parsed = _record_to_explanation_doc(rec)
        if parsed[0].metadata.approval_status in allowed_statuses:
            candidates.append(parsed)
    if not candidates:
        return None
    candidates.sort(key=lambda item: (item[0].metadata.approval_status is ApprovalStatus.APPROVED, item[0].doc_id))
    return candidates[0]


def _resolve_target_doc(
    *,
    org_id: str,
    account_code: str,
    year_month: str,
    doc_id: str | None,
    explanations: Sequence[ExplanationDoc],
    vector_store: ReasonVectorStore | None,
    include_unapproved: bool,
    unapproved_reason: UnapprovedReason,
    allowed_statuses: frozenset[ApprovalStatus],
) -> tuple[ExplanationDoc, tuple[float, ...] | None, ImpactNature | None]:
    mem_doc = _find_target_in_memory(
        explanations, org_id=org_id, account_code=account_code,
        year_month=year_month, doc_id=doc_id, allowed_statuses=allowed_statuses,
    )
    if mem_doc is not None:
        if vector_store is not None:
            vs_sup = _find_target_in_vector_store(
                vector_store, org_id=org_id, account_code=account_code, year_month=year_month,
                doc_id=mem_doc.doc_id, include_unapproved=include_unapproved,
                unapproved_reason=unapproved_reason, allowed_statuses=allowed_statuses,
            )
            if vs_sup is not None:
                return mem_doc, vs_sup[1], vs_sup[2]
        return mem_doc, None, None
    if vector_store is not None:
        vs_match = _find_target_in_vector_store(
            vector_store, org_id=org_id, account_code=account_code, year_month=year_month,
            doc_id=doc_id, include_unapproved=include_unapproved,
            unapproved_reason=unapproved_reason, allowed_statuses=allowed_statuses,
        )
        if vs_match is not None:
            return vs_match
    raise LookupError(
        f"검증 대상 소명 문서를 찾을 수 없습니다: ({org_id}, {account_code}, {year_month}, doc_id={doc_id})"
    )


def _item_weight_krw_thousand(item: MentionedAmountItem) -> int:
    if item.normalized_krw_thousand is not None:
        return abs(item.normalized_krw_thousand)
    if item.normalized_min_krw_thousand is not None and item.normalized_max_krw_thousand is not None:
        return (abs(item.normalized_min_krw_thousand) + abs(item.normalized_max_krw_thousand)) // 2
    return 0


def _derive_claimed_nature(
    explicit: ImpactNature | None,
    mentioned_items: Sequence[MentionedAmountItem],
    target_doc: ExplanationDoc,
    stored_nature: ImpactNature | None,
) -> ImpactNature:
    """claimed_nature 미지정 시 F5 leaf 항목 → 저장 메타 → 태그 순으로 일관된 규칙을 적용한다."""
    if explicit is not None:
        return explicit
    leaf_weights: dict[ImpactNature, int] = defaultdict(int)
    leaf_counts: dict[ImpactNature, int] = defaultdict(int)
    for item in mentioned_items:
        if item.is_duplicate_or_subtotal or item.direction is AmountDirection.NEUTRAL:
            continue
        nature = item.impact_nature
        if nature is None or nature is ImpactNature.UNKNOWN:
            continue
        leaf_weights[nature] += _item_weight_krw_thousand(item)
        leaf_counts[nature] += 1
    if leaf_counts:
        return min(
            leaf_counts,
            key=lambda n: (-leaf_weights[n], -leaf_counts[n], _NATURE_PRIORITY[n]),
        )
    if stored_nature is not None and stored_nature is not ImpactNature.UNKNOWN:
        return stored_nature
    tag_set = frozenset(target_doc.metadata.tags)
    if tag_set & _TIMING_TAGS:
        return ImpactNature.TIMING
    if tag_set & _ONE_OFF_TAGS:
        return ImpactNature.ONE_OFF
    return ImpactNature.UNKNOWN


def _to_audit_summary(result: AuditResult) -> AuditSummary:
    sorted_alerts = tuple(sorted(result.alerts, key=lambda a: a.code.value))
    return AuditSummary(
        claimed_nature=result.claimed_nature,
        audited_nature=result.audited_nature,
        is_reclassified_to_structural=result.is_reclassified_to_structural,
        alert_codes=tuple(a.code for a in sorted_alerts),
        alerts=sorted_alerts,
        reversal_gate_decision=result.reversal_gate_decision,
        exempt_missing_recovery_month=result.exempt_missing_recovery_month,
        requires_mixed_accounting_review=result.requires_mixed_accounting_review,
        evidence_doc_ids=result.evidence_doc_ids,
    )


def _sanitize_user_text(text: str) -> str:
    return _PLACEHOLDER_RE.sub("해당 금액 항목", text).strip()


def _collect_defects(
    reconciliation: ReconciliationSummary,
    audit_summary: AuditSummary,
) -> tuple[str, ...]:
    codes: list[str] = list(reconciliation.detected_defects)
    if reconciliation.sign_direction_conflict:
        codes.append("SIGN_DIRECTION_CONFLICT")
    codes.extend(code.value for code in audit_summary.alert_codes)
    if audit_summary.requires_mixed_accounting_review:
        codes.append("MIXED_ACCOUNTING_REVIEW")
    return tuple(dict.fromkeys(c for c in codes if c))


def _collect_followup_questions(
    reconciliation: ReconciliationSummary,
    audit_summary: AuditSummary,
    *,
    embedding_unavailable: bool = False,
) -> tuple[str, ...]:
    raw_questions: list[str] = list(reconciliation.followup_questions)
    for alert in audit_summary.alerts:
        raw_questions.append(_ALERT_FOLLOWUP_QUESTIONS[alert.code])
    if audit_summary.requires_mixed_accounting_review:
        raw_questions.append(_MIXED_ACCOUNTING_QUESTION)
    if embedding_unavailable:
        raw_questions.append(_EMBEDDING_UNAVAILABLE_QUESTION)
    cleaned = (_sanitize_user_text(q) for q in raw_questions)
    return tuple(dict.fromkeys(q for q in cleaned if q))


def _format_signed_eok(amount_krw_thousand: int) -> str:
    val = to_eok(amount_krw_thousand)
    if val == 0:
        return "0.00억원"
    sign = "+" if val > 0 else ""
    return f"{sign}{val:.2f}억원"


def _format_coverage_pct(rate: Decimal | None) -> str:
    if rate is None:
        return "산출 불가"
    pct = (rate * _HUNDRED).quantize(_PCT_QUANT, rounding=ROUND_HALF_UP)
    return f"{pct:.1f}%"


def _render_reconciliation_lines(reconciliation: ReconciliationSummary) -> list[str]:
    status_label = _STATUS_KO[reconciliation.status]
    lines = [
        "### 1. 금액 정합성 검증 (F5)",
        f"- 대상 갭: {_format_signed_eok(reconciliation.target_gap)}",
        f"- 소명 인정 합계: {_format_signed_eok(reconciliation.explained_sum)}",
        f"- 미소명 잔액: {_format_signed_eok(reconciliation.unexplained_gap)}",
        f"- 커버리지 비율: {_format_coverage_pct(reconciliation.coverage_rate)}",
        f"- 정합성 상태: {reconciliation.status.value} ({status_label})",
    ]
    if (
        reconciliation.explained_min_krw_thousand is not None
        and reconciliation.explained_max_krw_thousand is not None
    ):
        low_s = _format_signed_eok(reconciliation.explained_min_krw_thousand)
        high_s = _format_signed_eok(reconciliation.explained_max_krw_thousand)
        lines.append(f"- 소명 범위 합산: {low_s} ~ {high_s}")
    if reconciliation.sign_direction_conflict:
        lines.append("- 주의: 금액 부호와 서술 방향 충돌이 탐지되어 합산에서 제외되었습니다.")
    if reconciliation.unit_check_rejections:
        lines.append(f"- 단위 거절 사유: {', '.join(reconciliation.unit_check_rejections)}")
    return lines


def _render_audit_lines(
    audit_summary: AuditSummary,
    *,
    embedding_unavailable: bool = False,
) -> list[str]:
    reclass_note = " (구조적_경상 재분류)" if audit_summary.is_reclassified_to_structural else ""
    lines = [
        "### 2. 과거 이력 대조 감사 (F6)",
        f"- 주장 성격: {audit_summary.claimed_nature.value}",
        f"- 감사 후 성격: {audit_summary.audited_nature.value}{reclass_note}",
        f"- 역분개 어휘 게이트: {audit_summary.reversal_gate_decision.value}",
    ]
    if embedding_unavailable:
        lines.append(f"- 주의: {_EMBEDDING_UNAVAILABLE_NOTICE}")
    if audit_summary.alerts:
        for alert in audit_summary.alerts:
            lines.append(f"- 경고 [{alert.code.value}/{alert.severity.value}]: {alert.message}")
    else:
        lines.append("- 감사 경고: 특이 경고 없음")
    return lines


def _render_markdown(
    *,
    target_doc: ExplanationDoc,
    account_name: str,
    status_label: str,
    reconciliation: ReconciliationSummary,
    audit_summary: AuditSummary,
    detected_defects: tuple[str, ...],
    followup_questions: tuple[str, ...],
    embedding_unavailable: bool = False,
) -> str:
    prefix = f"{status_label} " if status_label else ""
    meta = target_doc.metadata
    header = [
        f"## {prefix}소명 검증 통합 리포트 R'",
        f"- 대상: {meta.org_name} ({meta.org_id}) / {account_name} ({meta.account_code}) / {meta.year_month}",
        f"- 문서 ID: {target_doc.doc_id} (승인 상태: {meta.approval_status.value})",
    ]
    defect_lines = ["### 3. 탐지 결함 및 보완 질문"]
    if detected_defects:
        defect_lines.append(f"- 탐지 결함: {', '.join(detected_defects)}")
    else:
        defect_lines.append("- 탐지 결함: 없음")
    if followup_questions:
        defect_lines.extend(f"- 보완 질문: {q}" for q in followup_questions)
    else:
        defect_lines.append("- 보완 질문: 없음")
    sections = [
        "\n".join(header),
        "\n".join(_render_reconciliation_lines(reconciliation)),
        "\n".join(_render_audit_lines(audit_summary, embedding_unavailable=embedding_unavailable)),
        "\n".join(defect_lines),
        _FR_M6_14_NOTICE,
    ]
    return _sanitize_user_text("\n\n".join(sections))


def _is_missing_embedding_error(exc: ValueError) -> bool:
    msg = str(exc)
    return "query_embedding이 필요합니다" in msg or "임베딩이 누락되었습니다" in msg


def _run_f6_audit(
    target_doc: ExplanationDoc,
    *,
    claimed_nature: ImpactNature,
    monthly_pnl: Sequence[MonthlyPnl],
    approved_history: Sequence[ExplanationDoc],
    vector_store: ReasonVectorStore | None,
    query_embedding: Sequence[float] | None,
    history_embeddings: Mapping[str, Sequence[float]] | None,
) -> tuple[AuditSummary, bool]:
    """F6 감사를 실행하고, 임베딩 미제공으로 CHRONIC_ONE_OFF 대조 불가 시 판단불가로 완화한다."""
    try:
        result = audit_explanation(
            target_doc, claimed_nature=claimed_nature, monthly_pnl=monthly_pnl,
            history_docs=approved_history, vector_store=vector_store,
            query_embedding=query_embedding, history_embeddings=history_embeddings,
        )
        return _to_audit_summary(result), False
    except ValueError as exc:
        if claimed_nature is not ImpactNature.ONE_OFF or not _is_missing_embedding_error(exc):
            raise
        fallback = audit_explanation(
            target_doc, claimed_nature=ImpactNature.UNKNOWN, monthly_pnl=monthly_pnl,
            history_docs=approved_history, vector_store=vector_store,
            query_embedding=query_embedding, history_embeddings=history_embeddings,
        )
        summary = _to_audit_summary(fallback).model_copy(
            update={
                "claimed_nature": claimed_nature,
                "audited_nature": ImpactNature.UNKNOWN,
                "is_reclassified_to_structural": False,
            },
        )
        return summary, True


def _assemble_report_r_prime(
    *,
    target_doc: ExplanationDoc,
    account_name: str,
    sheet_type: SheetType,
    mentioned_items: tuple[MentionedAmountItem, ...],
    reconciliation: ReconciliationSummary,
    audit_summary: AuditSummary,
    embedding_unavailable: bool = False,
) -> ReportRPrime:
    status_label = approval_status_label(target_doc.metadata.approval_status)
    detected_defects = _collect_defects(reconciliation, audit_summary)
    followup_questions = _collect_followup_questions(
        reconciliation, audit_summary, embedding_unavailable=embedding_unavailable,
    )
    markdown = _render_markdown(
        target_doc=target_doc, account_name=account_name, status_label=status_label,
        reconciliation=reconciliation, audit_summary=audit_summary,
        detected_defects=detected_defects, followup_questions=followup_questions,
        embedding_unavailable=embedding_unavailable,
    )
    meta = target_doc.metadata
    return ReportRPrime(
        doc_id=target_doc.doc_id, org_id=meta.org_id, org_name=meta.org_name,
        account_code=meta.account_code, account_name=account_name,
        sheet_type=sheet_type, year_month=meta.year_month,
        approval_status=meta.approval_status, status_label=status_label,
        mentioned_items=mentioned_items, reconciliation=reconciliation, audit=audit_summary,
        detected_defects=detected_defects, followup_questions=followup_questions,
        markdown=markdown,
    )


def _filter_approved_history(
    explanations: Sequence[ExplanationDoc],
    *,
    exclude_doc_id: str,
) -> tuple[ExplanationDoc, ...]:
    return tuple(
        doc
        for doc in explanations
        if doc.metadata.approval_status is ApprovalStatus.APPROVED and doc.doc_id != exclude_doc_id
    )


def _validate_build_options(
    include_unapproved: bool,
    unapproved_reason: UnapprovedReason,
    enable_logic_defects: bool,
    defect_model: str | None,
) -> frozenset[ApprovalStatus]:
    if not isinstance(enable_logic_defects, bool):
        raise TypeError(f"enable_logic_defects는 bool이어야 합니다: {enable_logic_defects!r}")
    if defect_model is not None and not isinstance(defect_model, str):
        raise TypeError(f"defect_model은 문자열 또는 None이어야 합니다: {defect_model!r}")
    return _validate_approval_policy(include_unapproved, unapproved_reason)


def build_report_r_prime(
    *,
    org_id: str,
    account_code: str,
    year_month: str,
    monthly_pnl: Sequence[MonthlyPnl],
    llm_client: LLMClient,
    doc_id: str | None = None,
    explanations: Sequence[ExplanationDoc] = (),
    vector_store: ReasonVectorStore | None = None,
    include_unapproved: bool = False,
    unapproved_reason: UnapprovedReason = "NONE",
    claimed_nature: ImpactNature | None = None,
    query_embedding: Sequence[float] | None = None,
    history_embeddings: Mapping[str, Sequence[float]] | None = None,
    enable_logic_defects: bool = True,
    defect_llm_client: LLMClient | None = None,
    defect_model: str | None = None,
) -> ReportRPrime:
    """단일 소명 건에 대해 F5 금액 정합성과 F6 일시/구조 감사를 통합한 리포트 R'를 조립한다.

    `enable_logic_defects=True`(기본) 시 결함 판정 실패는 Fail-Closed 전파(QnA에서는 오류 반환, 옵트아웃 가능).
    전파 예외: `ValueError`·`TypeError`·`LookupError`·`LabelingProtocolError`·`LLMBudgetExceeded`·`RuntimeError`.
    """
    allowed_statuses = _validate_build_options(include_unapproved, unapproved_reason, enable_logic_defects, defect_model)
    target_doc, stored_embedding, stored_nature = _resolve_target_doc(
        org_id=org_id, account_code=account_code, year_month=year_month, doc_id=doc_id,
        explanations=explanations, vector_store=vector_store, include_unapproved=include_unapproved,
        unapproved_reason=unapproved_reason, allowed_statuses=allowed_statuses,
    )
    target_gap, account_name, sheet_type = _target_gap_basis(target_doc, monthly_pnl)
    mentioned_items, reconciliation = reconcile_explanation(
        target_doc.text, target_gap, llm_client, account_name=account_name,
        sheet_type=sheet_type, enable_logic_defects=enable_logic_defects,
        defect_llm_client=defect_llm_client, defect_model=defect_model,
    )
    resolved_nature = _derive_claimed_nature(claimed_nature, mentioned_items, target_doc, stored_nature)
    audit_summary, embedding_unavailable = _run_f6_audit(
        target_doc, claimed_nature=resolved_nature, monthly_pnl=monthly_pnl,
        approved_history=_filter_approved_history(explanations, exclude_doc_id=target_doc.doc_id),
        vector_store=vector_store, query_embedding=query_embedding if query_embedding is not None else stored_embedding,
        history_embeddings=history_embeddings,
    )
    return _assemble_report_r_prime(
        target_doc=target_doc, account_name=account_name, sheet_type=sheet_type, mentioned_items=mentioned_items,
        reconciliation=reconciliation, audit_summary=audit_summary, embedding_unavailable=embedding_unavailable,
    )


__all__ = ["build_report_r_prime"]
