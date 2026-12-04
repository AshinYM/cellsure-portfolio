"""4.6.6(CELL-191) QnA 5종 도구 진입점 및 Tier-1 정량 조회 핸들러 (`qna/tools.py`, 담당 A).

핵심 규칙(`AGENTS.md` 3·4장, `06_4.6.6_qna_orchestration_verifier.md` §1~§2):
- 금액은 천원(`KRW_THOUSAND`) `StrictInt`, 비율·증감률은 `Decimal`만 사용한다(`float` 계산 금지).
- 모든 도구는 실행 최전방에서 `auth_filter.authorize_tool_access`로 서버 `ctx` 기준 Fail-Closed 검증한다.
- LLM 도구 인자의 보안 필드(`allowed_org_ids`, `include_unapproved` 등)는 절대 신뢰하지 않는다.
- `reconcile`·`audit`·`openai`를 직접 import하지 않으며, Tier-2 도구는 `qna/tier2_tools.py`,
  마스킹 엔진은 `qna/evidence_masking.py`, 공통 헬퍼는 `qna/tool_common.py`로 분리한다.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING, Any

from contracts import RATE_QUANT, ApprovalStatus, ExplanationDoc, MonthlyPnl, SheetType
from data_adapter import LocalJsonSource
from gap_ranker_contrib import (
    calendar_meta,
    contribution,
    recommended_baseline,
    shift_month,
    three_tier_gap,
    top_n_gaps,
    trend_comparison,
)
from llm_client import LLMClient
from qna.auth_filter import authorize_tool_access, filter_authorized_pnl, most_conservative_status
from qna.evidence_masking import mask_evidence_sentence, split_sentences
from qna.schemas import (
    EvidenceDocument,
    LedgerFact,
    MaskedEvidenceItem,
    Provenance,
    QnARequestContext,
    ToolExecutionResult,
    ToolHandler,
    ToolStatus,
)
from qna.tier2_tools import (
    _handle_reconcile_explanation_and_classify,
    _handle_search_explanations_and_issues,
)
from qna.tool_common import (
    RPrimeBuilder,
    ReasonSearcher,
    _ToolBundle,
    _ACCOUNT_CODES_MSG,
    _SHEET_TYPE_MSG,
    _auth_error,
    _classify_gap,
    _default_r_prime_builder,
    _first_arg_error,
    _make_amount_fact,
    _make_count_fact,
    _make_evidence_pair,
    _make_pnl_provenance,
    _make_rate_fact,
    _non_empty_str_msg,
    _parse_account_codes,
    _parse_optional_str,
    _parse_positive_int,
    _parse_sheet_type,
    _parse_year_month,
    _positive_int_msg,
    _resolve_default_version_status,
    _resolve_version_rows,
    _row_status,
    _unknown_account_error,
    _year_month_msg,
)

if TYPE_CHECKING:
    from vector_store import ReasonVectorStore

_HUNDRED = Decimal("100")


def _resolve_tier1_authorized_rows(
    bundle: _ToolBundle,
    req_version: str | None,
    ctx: QnARequestContext,
    org_ids: tuple[str, ...],
    has_match: Any,
) -> tuple[str, tuple[MonthlyPnl, ...], list[MonthlyPnl]]:
    """Tier-1 버전 조회. 미승인 검증(include_unapproved=True)에서 version_id를 생략하거나 기준 승인본을 지정했는데
    승인본에 대상이 없으면 권한 필터를 유지한 채 등록된 UNAPPROVED 버전(예: -pending)으로 폴백한다."""
    version_id, raw_rows, default_status = _resolve_version_rows(bundle, req_version, ctx)
    permitted = filter_authorized_pnl(
        raw_rows, ctx, org_ids=org_ids,
        approval_status_by_row=bundle.pnl_approval_statuses, default_approval_status=default_status,
    )
    if (
        has_match(permitted)
        or req_version not in (None, ctx.base_version_id)
        or not ctx.include_unapproved
        or bundle.version_pnl_map is None
    ):
        return version_id, raw_rows, permitted

    for cand_vid, cand_rows in bundle.version_pnl_map.items():
        if cand_vid == version_id:
            continue
        cand_status = _resolve_default_version_status(bundle, cand_vid, ctx)
        if cand_status is not ApprovalStatus.UNAPPROVED:
            continue
        cand_permitted = filter_authorized_pnl(
            cand_rows, ctx, org_ids=org_ids,
            approval_status_by_row=bundle.pnl_approval_statuses, default_approval_status=cand_status,
        )
        if has_match(cand_permitted):
            return cand_vid, cand_rows, cand_permitted
    return version_id, raw_rows, permitted


# =====================================================================
# Tool 1: get_pnl_version_data (Tier 1)
# =====================================================================


def _handle_get_pnl_version_data(
    bundle: _ToolBundle,
    args: dict[str, Any],
    ctx: QnARequestContext,
) -> ToolExecutionResult:
    decision = authorize_tool_access(args.get("org_ids"), ctx)
    if not decision.allowed:
        return _auth_error(decision)
    year_month = _parse_year_month(args.get("year_month"))
    account_codes, acc_ok = _parse_account_codes(args.get("account_codes"))
    sheet_type, sheet_ok = _parse_sheet_type(args.get("sheet_type"))
    req_version, ver_ok = _parse_optional_str(args.get("version_id"))
    arg_err = _first_arg_error(
        (year_month is not None, _year_month_msg("year_month")),
        (acc_ok, _ACCOUNT_CODES_MSG),
        (sheet_ok, _SHEET_TYPE_MSG),
        (ver_ok, _non_empty_str_msg("version_id")),
    ) or _unknown_account_error(bundle, account_codes)
    if arg_err is not None:
        return arg_err

    def _match_pnl(rows: Sequence[MonthlyPnl]) -> bool:
        return any(
            r.year_month == year_month
            and (account_codes is None or r.account_code in account_codes)
            and (sheet_type is None or r.sheet_type is sheet_type)
            for r in rows
        )

    version_id, _, permitted = _resolve_tier1_authorized_rows(
        bundle, req_version, ctx, decision.org_ids, _match_pnl,
    )
    matched = sorted(
        (
            r for r in permitted
            if r.year_month == year_month
            and (account_codes is None or r.account_code in account_codes)
            and (sheet_type is None or r.sheet_type is sheet_type)
        ),
        key=lambda r: (r.org_id, r.sheet_type.value, r.account_code),
    )
    if not matched:
        return ToolExecutionResult(status=ToolStatus.NO_DATA_FOUND, message=f"{year_month} 손익 데이터가 없습니다.")
    return _build_pnl_result(bundle, matched, version_id, ctx)


def _build_pnl_result(
    bundle: _ToolBundle,
    rows: Sequence[MonthlyPnl],
    version_id: str,
    ctx: QnARequestContext,
) -> ToolExecutionResult:
    facts: list[LedgerFact] = []
    docs: list[EvidenceDocument] = []
    masked: list[MaskedEvidenceItem] = []
    for row in rows:
        status = _row_status(bundle, row, version_id, ctx)
        prov = _make_pnl_provenance(row, version_id, status, "PNL")
        label = f"{row.org_name} {row.year_month} {row.account_name}({row.account_code})"
        direction, favorability = _classify_gap(row.gap_amount, is_opex=(row.sheet_type is SheetType.OPEX))
        facts.append(_make_amount_fact(bundle.allocator, prov, f"{label} 실적", row.curr_amount))
        facts.append(_make_amount_fact(bundle.allocator, prov, f"{label} 계획", row.base_amount))
        facts.append(_make_amount_fact(
            bundle.allocator, prov, f"{label} 계획 대비 갭", row.gap_amount,
            signed=True, direction=direction, favorability=favorability, rate_decimal=row.gap_rate,
        ))
        if row.gap_rate is not None:
            facts.append(_make_rate_fact(bundle.allocator, prov, f"{label} 증감률", row.gap_rate))
        ev_doc, masked_item = _make_evidence_pair(
            bundle.allocator, doc_id=f"DB-PNL-{version_id}-{row.org_id}-{row.account_code}-{row.year_month}",
            org_id=row.org_id, org_name=row.org_name, account_code=row.account_code, account_name=row.account_name,
            year_month=row.year_month, version_id=version_id, approval_status=status, raw_sentences=(),
        )
        docs.append(ev_doc)
        masked.append(masked_item)
    return ToolExecutionResult(status=ToolStatus.OK, facts=tuple(facts), evidence_docs=tuple(docs), masked_evidence=tuple(masked))


# =====================================================================
# Tool 2: calc_top_n_variance (Tier 1)
# =====================================================================


def _handle_calc_top_n_variance(
    bundle: _ToolBundle,
    args: dict[str, Any],
    ctx: QnARequestContext,
) -> ToolExecutionResult:
    decision = authorize_tool_access(args.get("org_ids"), ctx)
    if not decision.allowed:
        return _auth_error(decision)
    year_month = _parse_year_month(args.get("year_month"))
    top_n = _parse_positive_int(args.get("top_n"), default=5, max_value=50)
    sheet_type, sheet_ok = _parse_sheet_type(args.get("sheet_type"))
    req_version, ver_ok = _parse_optional_str(args.get("version_id"))
    arg_err = _first_arg_error(
        (year_month is not None, _year_month_msg("year_month")),
        (top_n is not None, _positive_int_msg("top_n")),
        (sheet_ok, _SHEET_TYPE_MSG),
        (ver_ok, _non_empty_str_msg("version_id")),
    )
    if arg_err is not None:
        return arg_err

    version_id, raw_rows, permitted = _resolve_tier1_authorized_rows(
        bundle, req_version, ctx, decision.org_ids,
        lambda rows: bool(top_n_gaps(rows, year_month, top_n, sheet_type=sheet_type)),
    )
    ranked = top_n_gaps(permitted, year_month, top_n, sheet_type=sheet_type)
    if not ranked:
        return ToolExecutionResult(status=ToolStatus.NO_DATA_FOUND, message=f"{year_month} 갭 상위 항목이 없습니다.")
    include_op_total = False
    if sheet_type is None and len(decision.org_ids) == 1:
        org_id = decision.org_ids[0]
        raw_count = sum(1 for r in raw_rows if r.org_id == org_id and r.year_month == year_month)
        perm_count = sum(1 for r in permitted if r.year_month == year_month)
        include_op_total = perm_count == raw_count
    return _build_top_n_result(bundle, permitted, ranked, year_month, version_id, sheet_type, include_op_total, ctx)


def _build_top_n_result(
    bundle: _ToolBundle,
    permitted: Sequence[MonthlyPnl],
    ranked: Sequence[MonthlyPnl],
    year_month: str,
    version_id: str,
    sheet_type: SheetType | None,
    include_op_total: bool,
    ctx: QnARequestContext,
) -> ToolExecutionResult:
    contrib = contribution(permitted, year_month, sheet_type=sheet_type)
    shares = {row.key: row for row in contrib.by_org_account}
    facts: list[LedgerFact] = []
    docs: list[EvidenceDocument] = []
    masked: list[MaskedEvidenceItem] = []

    for rank, row in enumerate(ranked, start=1):
        status = _row_status(bundle, row, version_id, ctx)
        prov = _make_pnl_provenance(row, version_id, status, "TOP_N")
        label = f"상위 {rank}위 {row.org_name} {row.account_name}({row.account_code})"
        direction, favorability = _classify_gap(row.gap_amount, is_opex=(row.sheet_type is SheetType.OPEX))
        facts.append(_make_amount_fact(
            bundle.allocator, prov, f"{label} 갭", row.gap_amount,
            signed=True, direction=direction, favorability=favorability, rate_decimal=row.gap_rate,
        ))
        if row.gap_rate is not None:
            facts.append(_make_rate_fact(bundle.allocator, prov, f"{label} 증감률", row.gap_rate))
        share = shares.get((row.org_id, row.account_code))
        if share is not None:
            ratio = (share.amount_share_pct / _HUNDRED).quantize(RATE_QUANT, rounding=ROUND_HALF_UP)
            facts.append(_make_rate_fact(
                bundle.allocator, prov, f"{label} 갭 기여 비중", ratio,
                signed=False, formatted=f"{share.amount_share_pct:.1f}%",
            ))
        ev_doc, masked_item = _make_evidence_pair(
            bundle.allocator, doc_id=f"DB-TOP-{version_id}-{row.org_id}-{row.account_code}-{row.year_month}",
            org_id=row.org_id, org_name=row.org_name, account_code=row.account_code, account_name=row.account_name,
            year_month=row.year_month, version_id=version_id, approval_status=status, raw_sentences=(),
        )
        docs.append(ev_doc)
        masked.append(masked_item)

    if include_op_total:
        facts.append(_make_three_tier_op_fact(bundle, permitted, ranked[0], year_month, version_id, ctx))
    return ToolExecutionResult(status=ToolStatus.OK, facts=tuple(facts), evidence_docs=tuple(docs), masked_evidence=tuple(masked))


def _aggregate_approval_status(
    bundle: _ToolBundle,
    rows: Sequence[MonthlyPnl],
    version_id: str,
    ctx: QnARequestContext,
) -> ApprovalStatus:
    return most_conservative_status(*(_row_status(bundle, r, version_id, ctx) for r in rows))


def _make_three_tier_op_fact(
    bundle: _ToolBundle,
    permitted: Sequence[MonthlyPnl],
    anchor: MonthlyPnl,
    year_month: str,
    version_id: str,
    ctx: QnARequestContext,
) -> LedgerFact:
    month_rows = [r for r in permitted if r.year_month == year_month]
    tiers = three_tier_gap(month_rows, year_month)
    status = _aggregate_approval_status(bundle, month_rows or [anchor], version_id, ctx)
    prov = Provenance(
        org_id=anchor.org_id,
        org_name=anchor.org_name,
        account_code="OP_TOTAL",
        account_name="영업이익",
        year_month=year_month,
        version_id=version_id,
        approval_status=status,
        source_row_id=f"TIER3:{version_id}:{anchor.org_id}:{year_month}",
    )
    direction, favorability = _classify_gap(tiers.operating_profit_gap, is_opex=False)
    return _make_amount_fact(
        bundle.allocator, prov, f"{anchor.org_name} {year_month} 영업이익 갭", tiers.operating_profit_gap,
        signed=True, direction=direction, favorability=favorability, rate_decimal=tiers.operating_profit_rate,
    )


# =====================================================================
# Tool 3: analyze_trend_and_baseline (Tier 1)
# =====================================================================


def _handle_analyze_trend_and_baseline(
    bundle: _ToolBundle,
    args: dict[str, Any],
    ctx: QnARequestContext,
) -> ToolExecutionResult:
    decision = authorize_tool_access(args.get("org_ids"), ctx)
    if not decision.allowed:
        return _auth_error(decision)
    year_month = _parse_year_month(args.get("year_month"))
    window_months = _parse_positive_int(args.get("window_months"), default=3, max_value=24)
    account_codes, acc_ok = _parse_account_codes(args.get("account_codes"))
    req_version, ver_ok = _parse_optional_str(args.get("version_id"))
    arg_err = _first_arg_error(
        (year_month is not None, _year_month_msg("year_month")),
        (window_months is not None, _positive_int_msg("window_months")),
        (acc_ok, _ACCOUNT_CODES_MSG),
        (ver_ok, _non_empty_str_msg("version_id")),
    ) or _unknown_account_error(bundle, account_codes)
    if arg_err is not None:
        return arg_err

    version_id, _, permitted = _resolve_tier1_authorized_rows(
        bundle, req_version, ctx, decision.org_ids,
        lambda rows: any(r.year_month == year_month and (account_codes is None or r.account_code in account_codes) for r in rows),
    )
    scoped = [r for r in permitted if account_codes is None or r.account_code in account_codes]
    window_set = frozenset(shift_month(year_month, -i) for i in range(window_months))
    pairs = sorted({(r.org_id, r.account_code) for r in scoped if r.year_month == year_month})
    if not pairs:
        return ToolExecutionResult(status=ToolStatus.NO_DATA_FOUND, message=f"{year_month} 추세 분석 대상 데이터가 없습니다.")
    return _build_trend_result(bundle, scoped, pairs, year_month, window_months, window_set, version_id, ctx)


def _build_single_trend_pair(
    bundle: _ToolBundle,
    pair_rows: Sequence[MonthlyPnl],
    *,
    year_month: str,
    window_months: int,
    window_set: frozenset[str],
    version_id: str,
    cal: Any,
    facts: list[LedgerFact],
    ctx: QnARequestContext,
) -> tuple[Provenance, EvidenceDocument, MaskedEvidenceItem, str]:
    window_rows = [r for r in pair_rows if r.year_month in window_set]
    anchor = next(r for r in window_rows if r.year_month == year_month)
    status = _aggregate_approval_status(bundle, pair_rows, version_id, ctx)
    prov = _make_pnl_provenance(anchor, version_id, status, "TREND")
    trend = trend_comparison(pair_rows, anchor.org_id, anchor.account_code, year_month)
    rec = recommended_baseline(trend, cal)
    rec_summary = f"추천 비교 기준: {rec.choice.value} ({rec.reason_code}), 영업일수 {cal.business_days}일"
    label = f"{anchor.org_name} {anchor.account_name}({anchor.account_code})"
    facts.append(_make_amount_fact(
        bundle.allocator, prov, f"{label} {year_month} 실적 [추천비교기준:{rec.choice.value}/{rec.reason_code}]", anchor.curr_amount,
    ))
    if {r.year_month for r in window_rows} == window_set:
        window_sum = sum(r.curr_amount for r in window_rows)
        facts.append(_make_amount_fact(bundle.allocator, prov, f"{label} 최근 {window_months}개월 합산 실적", window_sum))
    _append_trend_deltas(bundle.allocator, facts, prov, label, anchor.sheet_type is SheetType.OPEX, trend)
    ev_doc, masked_item = _make_evidence_pair(
        bundle.allocator, doc_id=f"DB-TREND-{version_id}-{anchor.org_id}-{anchor.account_code}-{year_month}",
        org_id=anchor.org_id, org_name=anchor.org_name, account_code=anchor.account_code, account_name=anchor.account_name,
        year_month=anchor.year_month, version_id=version_id, approval_status=status, raw_sentences=(),
    )
    return prov, ev_doc, masked_item, rec_summary


def _build_trend_result(
    bundle: _ToolBundle,
    scoped: Sequence[MonthlyPnl],
    pairs: Sequence[tuple[str, str]],
    year_month: str,
    window_months: int,
    window_set: frozenset[str],
    version_id: str,
    ctx: QnARequestContext,
) -> ToolExecutionResult:
    cal = calendar_meta(year_month)
    facts: list[LedgerFact] = []
    docs: list[EvidenceDocument] = []
    masked: list[MaskedEvidenceItem] = []
    first_rec_summary = ""
    anchor_prov: Provenance | None = None

    for org_id, account_code in pairs:
        pair_rows = [r for r in scoped if r.org_id == org_id and r.account_code == account_code]
        prov, ev_doc, masked_item, rec_summary = _build_single_trend_pair(
            bundle, pair_rows, year_month=year_month, window_months=window_months,
            window_set=window_set, version_id=version_id, cal=cal, facts=facts, ctx=ctx,
        )
        anchor_prov = anchor_prov or prov
        first_rec_summary = first_rec_summary or rec_summary
        docs.append(ev_doc)
        masked.append(masked_item)

    if anchor_prov is not None:
        facts.append(_make_count_fact(bundle.allocator, anchor_prov, f"{year_month} 영업일수", cal.business_days, "일"))
        facts.append(_make_count_fact(bundle.allocator, anchor_prov, f"{year_month} 전년 동월 대비 영업일수 차이", cal.business_days_diff, "일", signed=True))
    return ToolExecutionResult(
        status=ToolStatus.OK, facts=tuple(facts), evidence_docs=tuple(docs),
        masked_evidence=tuple(masked), message=first_rec_summary,
    )


def _append_trend_deltas(
    allocator: Any,
    facts: list[LedgerFact],
    prov: Provenance,
    label: str,
    is_opex: bool,
    trend: Any,
) -> None:
    if trend.yoy_change is not None:
        d, f = _classify_gap(trend.yoy_change, is_opex=is_opex)
        facts.append(_make_amount_fact(allocator, prov, f"{label} 전년 동월 대비 변동", trend.yoy_change, signed=True, direction=d, favorability=f, rate_decimal=trend.yoy_rate))
    if trend.yoy_rate is not None:
        facts.append(_make_rate_fact(allocator, prov, f"{label} 전년 동월비", trend.yoy_rate))
    if trend.qoq_change is not None:
        d, f = _classify_gap(trend.qoq_change, is_opex=is_opex)
        facts.append(_make_amount_fact(allocator, prov, f"{label} 전분기 대비 변동", trend.qoq_change, signed=True, direction=d, favorability=f, rate_decimal=trend.qoq_rate))
    if trend.qoq_rate is not None:
        facts.append(_make_rate_fact(allocator, prov, f"{label} 전분기비", trend.qoq_rate))


# =====================================================================
# 도구 팩토리 (요청 단위 상태 격리)
# =====================================================================


def build_qna_tools(
    *,
    monthly_pnl: Sequence[MonthlyPnl] | None = None,
    explanations: Sequence[ExplanationDoc] | None = None,
    data_source: LocalJsonSource | None = None,
    vector_store: ReasonVectorStore | None = None,
    llm_client: LLMClient | None = None,
    r_prime_builder: RPrimeBuilder | None = None,
    pnl_approval_statuses: Mapping[tuple[str, str, str], ApprovalStatus] | None = None,
    version_pnl_map: Mapping[str, Sequence[MonthlyPnl]] | None = None,
    version_approval_statuses: Mapping[str, ApprovalStatus] | None = None,
    reason_searcher: ReasonSearcher | None = None,
) -> dict[str, ToolHandler]:
    """요청 단위 격리 ID 발급기를 포함한 QnA 5종 도구 핸들러 사전을 생성한다.

    `pnl_approval_statuses`는 버전 구분 없는 `(org_id, account_code, year_month)` 행 키를 사용하므로,
    서버 호출부가 정확한 행·버전 승인 상태 맵을 주입해야 한다(미등록 비기준 버전은 `UNAPPROVED` 처리).
    """
    loaded_pnl = tuple(monthly_pnl) if monthly_pnl is not None else (tuple(data_source.monthly_pnl()) if data_source is not None else ())
    loaded_docs = tuple(explanations) if explanations is not None else (tuple(data_source.explanations()) if data_source is not None else ())
    v_map = {k: tuple(v) for k, v in version_pnl_map.items()} if version_pnl_map is not None else None
    all_pnl = list(loaded_pnl)
    if v_map is not None:
        for rows in v_map.values():
            all_pnl.extend(rows)
    account_names = {row.account_code: row.account_name for row in all_pnl}

    bundle = _ToolBundle(
        monthly_pnl=loaded_pnl,
        explanations=loaded_docs,
        vector_store=vector_store,
        llm_client=llm_client,
        r_prime_builder=r_prime_builder or _default_r_prime_builder,
        pnl_approval_statuses=dict(pnl_approval_statuses or {}),
        version_pnl_map=v_map,
        version_approval_statuses=dict(version_approval_statuses or {}),
        account_names=account_names,
        reason_searcher=reason_searcher,
    )
    return {
        "get_pnl_version_data": lambda args, ctx: _handle_get_pnl_version_data(bundle, args, ctx),
        "calc_top_n_variance": lambda args, ctx: _handle_calc_top_n_variance(bundle, args, ctx),
        "analyze_trend_and_baseline": lambda args, ctx: _handle_analyze_trend_and_baseline(bundle, args, ctx),
        "search_explanations_and_issues": lambda args, ctx: _handle_search_explanations_and_issues(bundle, args, ctx),
        "reconcile_explanation_and_classify": lambda args, ctx: _handle_reconcile_explanation_and_classify(bundle, args, ctx),
    }


__all__ = [
    "ReasonSearcher",
    "RPrimeBuilder",
    "build_qna_tools",
    "mask_evidence_sentence",
    "split_sentences",
]
