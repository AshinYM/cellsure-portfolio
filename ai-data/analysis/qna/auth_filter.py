"""4.6.6(CELL-191) QnA Fail-Closed 권한·승인본 필터 (`qna/auth_filter.py`, 담당 A).

핵심 규칙(`AGENTS.md` 4장 1·3번, `06_4.6.6_qna_orchestration_verifier.md` §2):
- 권한 범위(`allowed_org_ids`)와 미승인 열람 정책(`can_view_unapproved`, `include_unapproved`,
  `include_unapproved_reason`)은 반드시 서버가 주입한 `QnARequestContext`만 신뢰한다.
- LLM 도구 인자나 외부 입력으로 권한·승인 정책을 우회할 수 없다(Fail-Closed).
- Chroma `where` 필터는 긍정 화이트리스트(`$and`, `$in`, `$gte`, `$lte`)만 생성한다(`$ne`/`$nin` 금지).
- `reconcile`·`audit`·`openai`·`llm_client`를 import하지 않는다.
"""
from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
import re
from typing import Any, Literal

from contracts import YEAR_MONTH_PATTERN, ApprovalStatus, ExplanationDoc, MonthlyPnl
from qna.schemas import QnARequestContext, ToolStatus

UnapprovedReason = Literal["NONE", "VERSION_COMPARISON", "EXPLANATION_VERIFICATION"]
VALID_UNAPPROVED_REASONS = frozenset({"VERSION_COMPARISON", "EXPLANATION_VERIFICATION"})
_YEAR_MONTH_RE = re.compile(YEAR_MONTH_PATTERN)


def to_yyyymm_int(year_month: str) -> int:
    """YYYY-MM 문자열을 정수 YYYYMM으로 변환한다(Chroma 범위 필터용)."""
    if not isinstance(year_month, str) or not _YEAR_MONTH_RE.fullmatch(year_month):
        raise ValueError(f"유효한 연월(YYYY-MM) 형식이 아닙니다: {year_month!r}")
    return int(year_month[:4]) * 100 + int(year_month[5:])


@dataclass(frozen=True)
class AuthDecision:
    """도구 호출 사전 인가 판정 결과."""

    allowed: bool
    status: ToolStatus
    org_ids: tuple[str, ...]
    unapproved_reason: UnapprovedReason
    error_code: str | None = None
    message: str | None = None


def _deny(status: ToolStatus, error_code: str, message: str) -> AuthDecision:
    return AuthDecision(
        allowed=False,
        status=status,
        org_ids=(),
        unapproved_reason="NONE",
        error_code=error_code,
        message=message,
    )


def validate_org_scope(
    requested_org_ids: Sequence[str] | None,
    ctx: QnARequestContext,
) -> AuthDecision:
    """요청 조직 목록을 `ctx.allowed_org_ids` 대비 Fail-Closed 검증하고 순서 유지 중복 제거한다."""
    if not ctx.allowed_org_ids:
        return _deny(
            ToolStatus.PERMISSION_DENIED,
            "EMPTY_ALLOWED_ORGS",
            "조회 권한이 부여된 조직이 없습니다.",
        )
    if requested_org_ids is None or isinstance(requested_org_ids, (str, bytes)):
        return _deny(
            ToolStatus.PERMISSION_DENIED,
            "INVALID_ORG_IDS",
            "조회 대상 조직 목록 형식이 올바르지 않습니다.",
        )
    normalized: list[str] = []
    for org in requested_org_ids:
        if not isinstance(org, str) or not org.strip():
            return _deny(
                ToolStatus.PERMISSION_DENIED,
                "INVALID_ORG_IDS",
                "조회 대상 조직 ID가 비어 있거나 올바르지 않습니다.",
            )
        normalized.append(org)
    deduped = tuple(dict.fromkeys(normalized))
    if not deduped:
        return _deny(
            ToolStatus.PERMISSION_DENIED,
            "EMPTY_REQUESTED_ORGS",
            "조회 대상 조직이 지정되지 않았습니다.",
        )
    if any(org not in ctx.allowed_org_ids for org in deduped):
        return _deny(
            ToolStatus.PERMISSION_DENIED,
            "ORG_SCOPE_VIOLATION",
            "조회 권한이 없는 조직이 포함되어 요청을 거절합니다.",
        )
    return AuthDecision(
        allowed=True,
        status=ToolStatus.OK,
        org_ids=deduped,
        unapproved_reason="NONE",
    )


def validate_unapproved_policy(ctx: QnARequestContext) -> AuthDecision:
    """서버 컨텍스트의 미승인·반려 열람 권한과 허용 사유를 Fail-Closed 검증한다."""
    if not ctx.include_unapproved:
        return AuthDecision(
            allowed=True,
            status=ToolStatus.OK,
            org_ids=(),
            unapproved_reason="NONE",
        )
    if not ctx.can_view_unapproved:
        return _deny(
            ToolStatus.UNAPPROVED_ACCESS_DENIED,
            "UNAPPROVED_PERMISSION_DENIED",
            "미승인·반려 자료 조회 권한이 없어 승인본만 조회할 수 있습니다.",
        )
    if ctx.include_unapproved_reason not in VALID_UNAPPROVED_REASONS:
        return _deny(
            ToolStatus.UNAPPROVED_ACCESS_DENIED,
            "UNAPPROVED_REASON_REQUIRED",
            "미승인·반려 자료 조회는 허용된 사유가 필요합니다.",
        )
    return AuthDecision(
        allowed=True,
        status=ToolStatus.OK,
        org_ids=(),
        unapproved_reason=ctx.include_unapproved_reason,
    )


def authorize_tool_access(
    requested_org_ids: Sequence[str] | None,
    ctx: QnARequestContext,
) -> AuthDecision:
    """조직 범위와 미승인 열람 정책을 함께 Fail-Closed 검증한다."""
    org_decision = validate_org_scope(requested_org_ids, ctx)
    if not org_decision.allowed:
        return org_decision
    policy_decision = validate_unapproved_policy(ctx)
    if not policy_decision.allowed:
        return policy_decision
    return AuthDecision(
        allowed=True,
        status=ToolStatus.OK,
        org_ids=org_decision.org_ids,
        unapproved_reason=policy_decision.unapproved_reason,
    )


def is_record_permitted(
    org_id: str,
    approval_status: ApprovalStatus,
    ctx: QnARequestContext,
) -> bool:
    """조회된 단일 레코드에 대한 심층 방어(Defense-in-Depth) 권한·승인본 필터."""
    if org_id not in ctx.allowed_org_ids:
        return False
    if approval_status is ApprovalStatus.APPROVED:
        return True
    return (
        ctx.include_unapproved
        and ctx.can_view_unapproved
        and ctx.include_unapproved_reason in VALID_UNAPPROVED_REASONS
    )


def filter_authorized_explanations(
    docs: Sequence[ExplanationDoc],
    ctx: QnARequestContext,
    *,
    org_ids: Collection[str] | None = None,
) -> list[ExplanationDoc]:
    """허용 조직·승인 정책을 만족하는 소명 문서만 반환한다."""
    scope = frozenset(org_ids) if org_ids is not None else None
    return [
        doc
        for doc in docs
        if is_record_permitted(doc.metadata.org_id, doc.metadata.approval_status, ctx)
        and (scope is None or doc.metadata.org_id in scope)
    ]


def most_conservative_status(*statuses: ApprovalStatus) -> ApprovalStatus:
    """승인 상태 중 가장 보수적인 값(REJECTED > UNAPPROVED > APPROVED)을 반환한다(빈 입력은 UNAPPROVED)."""
    if not statuses:
        return ApprovalStatus.UNAPPROVED
    if ApprovalStatus.REJECTED in statuses:
        return ApprovalStatus.REJECTED
    if ApprovalStatus.UNAPPROVED in statuses:
        return ApprovalStatus.UNAPPROVED
    return ApprovalStatus.APPROVED


def filter_authorized_pnl(
    rows: Sequence[MonthlyPnl],
    ctx: QnARequestContext,
    *,
    org_ids: Collection[str] | None = None,
    approval_status_by_row: Mapping[tuple[str, str, str], ApprovalStatus] | None = None,
    default_approval_status: ApprovalStatus = ApprovalStatus.UNAPPROVED,
) -> list[MonthlyPnl]:
    """허용 조직·승인 정책을 만족하는 월별 손익 행만 반환한다(버전 기본·행 상태 중 보수적 값 적용)."""
    scope = frozenset(org_ids) if org_ids is not None else None
    filtered: list[MonthlyPnl] = []
    for row in rows:
        if scope is not None and row.org_id not in scope:
            continue
        key = (row.org_id, row.account_code, row.year_month)
        row_status = approval_status_by_row.get(key) if approval_status_by_row else None
        status = (
            most_conservative_status(default_approval_status, row_status)
            if row_status is not None
            else default_approval_status
        )
        if is_record_permitted(row.org_id, status, ctx):
            filtered.append(row)
    return filtered


def build_chroma_where_filter(
    org_ids: Sequence[str],
    *,
    year_month_from: str,
    year_month_to: str,
    account_codes: Sequence[str] | None = None,
) -> dict[str, Any]:
    """긍정 화이트리스트(`$and`·`$in`·`$gte`·`$lte`) 전용 Chroma `where` 조건을 생성한다."""
    start_ym = to_yyyymm_int(year_month_from)
    end_ym = to_yyyymm_int(year_month_to)
    if start_ym > end_ym:
        raise ValueError(f"시작 연월({year_month_from})이 종료 연월({year_month_to})보다 클 수 없습니다")
    deduped_orgs = sorted(set(org_ids))
    if not deduped_orgs:
        raise ValueError("조직 ID 목록은 비어 있을 수 없습니다")
    conditions: list[dict[str, Any]] = [
        {"org_id": {"$in": deduped_orgs}},
        {"yyyymm_int": {"$gte": start_ym}},
        {"yyyymm_int": {"$lte": end_ym}},
    ]
    if account_codes:
        deduped_accounts = sorted(set(account_codes))
        conditions.append({"account_code": {"$in": deduped_accounts}})
    return {"$and": conditions}


__all__ = [
    "AuthDecision",
    "authorize_tool_access",
    "build_chroma_where_filter",
    "filter_authorized_explanations",
    "filter_authorized_pnl",
    "is_record_permitted",
    "most_conservative_status",
    "validate_org_scope",
    "validate_unapproved_policy",
]
