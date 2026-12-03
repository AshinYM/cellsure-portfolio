"""4.6.6(CELL-191) QnA Tier-2 정성 근거 검색·소명 검증 도구 핸들러 (`qna/tier2_tools.py`, 담당 A).

핵심 규칙:
- `search_explanations_and_issues`와 `reconcile_explanation_and_classify` 2종을 제공한다.
- 모든 결과는 호출 전 `authorize_tool_access` + 호출 후 심층 방어(조직·승인 상태·기간·계정·R' 메타 대조)를 이중 적용한다.
- `reconcile`·`audit`·`openai`를 직접 import하지 않으며, 소명 검증은 `bundle.r_prime_builder`만 호출한다.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import logging
import re
from typing import Any

from contracts import ApprovalStatus, ExplanationDoc, MonthlyPnl, ReportRPrime, SheetType
from gap_ranker_contrib import shift_month
from llm_client import LLMBudgetExceeded
from qna.auth_filter import (
    AuthDecision,
    authorize_tool_access,
    build_chroma_where_filter,
    filter_authorized_explanations,
    filter_authorized_pnl,
    is_record_permitted,
    to_yyyymm_int,
)
from qna.evidence_masking import split_sentences
from qna.schemas import (
    EvidenceDocument,
    LedgerFact,
    MaskedEvidenceItem,
    Provenance,
    QnARequestContext,
    ToolExecutionResult,
    ToolStatus,
)
from qna.tool_common import (
    _ACCOUNT_CODES_MSG,
    _ToolBundle,
    _arg_error,
    _auth_error,
    _classify_gap,
    _first_arg_error,
    _make_amount_fact,
    _make_evidence_pair,
    _make_rate_fact,
    _non_empty_str_msg,
    _parse_account_codes,
    _parse_optional_str,
    _parse_positive_int,
    _parse_year_month,
    _positive_int_msg,
    _resolve_version_rows,
    _year_month_msg,
)

logger = logging.getLogger(__name__)


# =====================================================================
# Tool 4: search_explanations_and_issues (Tier 2)
# =====================================================================


@dataclass(frozen=True)
class _SearchCandidate:
    doc_id: str
    text: str
    org_id: str
    org_name: str
    account_code: str
    year_month: str
    approval_status: ApprovalStatus


def _keyword_score(query_text: str, text: str) -> int:
    tokens = [tok for tok in re.split(r"\s+", query_text.strip()) if tok]
    return sum(1 for tok in tokens if tok in text)


def _search_via_vector_store(
    bundle: _ToolBundle,
    *,
    query_text: str,
    org_ids: tuple[str, ...],
    year_month_from: str,
    year_month_to: str,
    account_codes: frozenset[str] | None,
    top_k: int,
    ctx: QnARequestContext,
    decision: AuthDecision,
) -> list[_SearchCandidate]:
    assert bundle.vector_store is not None
    store_count = bundle.vector_store.count()
    if store_count == 0:
        return []
    if bundle.llm_client is not None:
        query_embedding = bundle.llm_client.embed_texts([query_text])[0]
        where = build_chroma_where_filter(
            org_ids,
            year_month_from=year_month_from,
            year_month_to=year_month_to,
            account_codes=sorted(account_codes) if account_codes else None,
        )
        records = bundle.vector_store.query_similar(
            query_embedding,
            top_k=min(top_k, store_count),
            where=where,
            allowed_org_ids=org_ids,
            include_unapproved=ctx.include_unapproved,
            unapproved_reason=decision.unapproved_reason,
        )
    else:
        records = bundle.vector_store.get_by_month_range(
            year_month_from,
            year_month_to,
            allowed_org_ids=org_ids,
            include_unapproved=ctx.include_unapproved,
            unapproved_reason=decision.unapproved_reason,
        )
        if account_codes is not None:
            records = [
                r for r in records
                if str(r.get("metadata", {}).get("account_code", "")) in account_codes
            ]
        records.sort(key=lambda r: (-_keyword_score(query_text, str(r.get("document", ""))), str(r["id"])))
        records = records[:top_k]
    return [_record_to_candidate(r) for r in records]


def _search_via_reason_searcher(
    bundle: _ToolBundle,
    *,
    query_text: str,
    org_ids: tuple[str, ...],
    year_month_from: str,
    year_month_to: str,
    account_codes: frozenset[str] | None,
    top_k: int,
) -> list[_SearchCandidate]:
    """임베딩·검색기 일반 오류는 빈 목록(폴백 신호)으로 바꾸고 `LLMBudgetExceeded`는 전파한다."""
    assert bundle.reason_searcher is not None and bundle.llm_client is not None
    try:
        query_embedding = bundle.llm_client.embed_texts([query_text])[0]
        records = bundle.reason_searcher(
            query_embedding=query_embedding,
            org_ids=org_ids,
            year_month_from=year_month_from,
            year_month_to=year_month_to,
            account_codes=account_codes,
            top_k=top_k,
        )
        return [_record_to_candidate(r) for r in records]
    except LLMBudgetExceeded:
        raise
    except Exception as exc:
        logger.warning("reason_searcher failed: %s", type(exc).__name__)
        return []


def _record_to_candidate(record: Mapping[str, Any]) -> _SearchCandidate:
    meta = record["metadata"]
    raw_status = meta.get("approval_status", ApprovalStatus.UNAPPROVED.value)
    return _SearchCandidate(
        doc_id=str(record["id"]),
        text=str(record.get("document", "")),
        org_id=str(meta["org_id"]),
        org_name=str(meta["org_name"]),
        account_code=str(meta["account_code"]),
        year_month=str(meta["year_month"]),
        approval_status=ApprovalStatus(raw_status),
    )


def _search_in_memory(
    bundle: _ToolBundle,
    *,
    query_text: str,
    org_ids: tuple[str, ...],
    start_ym: int,
    end_ym: int,
    account_codes: frozenset[str] | None,
    top_k: int,
    ctx: QnARequestContext,
) -> list[_SearchCandidate]:
    permitted = filter_authorized_explanations(bundle.explanations, ctx, org_ids=org_ids)
    matched = [
        doc
        for doc in permitted
        if start_ym <= to_yyyymm_int(doc.metadata.year_month) <= end_ym
        and (account_codes is None or doc.metadata.account_code in account_codes)
    ]
    matched.sort(key=lambda d: (-_keyword_score(query_text, d.text), -abs(d.metadata.gap_amount), d.doc_id))
    return [
        _SearchCandidate(
            doc_id=d.doc_id,
            text=d.text,
            org_id=d.metadata.org_id,
            org_name=d.metadata.org_name,
            account_code=d.metadata.account_code,
            year_month=d.metadata.year_month,
            approval_status=d.metadata.approval_status,
        )
        for d in matched[:top_k]
    ]


def _search_arg_error(
    query_text: Any, ym_from: str | None, ym_to: str | None, *, acc_ok: bool, top_k: int | None,
) -> ToolExecutionResult | None:
    arg_err = _first_arg_error(
        (isinstance(query_text, str) and bool(query_text.strip()), _non_empty_str_msg("query_text")),
        (ym_from is not None, _year_month_msg("year_month_from")),
        (ym_to is not None, _year_month_msg("year_month_to")),
        (acc_ok, _ACCOUNT_CODES_MSG),
        (top_k is not None, _positive_int_msg("top_k")),
    )
    if arg_err is not None or ym_from is None or ym_to is None:
        return arg_err
    if to_yyyymm_int(ym_from) > to_yyyymm_int(ym_to):
        return _arg_error("year_month_from은 year_month_to보다 클 수 없습니다.")
    return None


def _gather_safe_candidates(
    bundle: _ToolBundle,
    *,
    query_text: str,
    ym_from: str,
    ym_to: str,
    account_codes: frozenset[str] | None,
    top_k: int,
    ctx: QnARequestContext,
    decision: AuthDecision,
) -> list[_SearchCandidate]:
    """검색 경로를 고르고 모든 경로에 사후 심층 방어 필터를 적용한다."""
    start_ym, end_ym = to_yyyymm_int(ym_from), to_yyyymm_int(ym_to)

    def _safe(cands: Sequence[_SearchCandidate]) -> list[_SearchCandidate]:
        return [
            c for c in cands
            if c.org_id in decision.org_ids
            and is_record_permitted(c.org_id, c.approval_status, ctx)
            and start_ym <= to_yyyymm_int(c.year_month) <= end_ym
            and (account_codes is None or c.account_code in account_codes)
        ]

    def _memory() -> list[_SearchCandidate]:
        return _safe(_search_in_memory(
            bundle, query_text=query_text, org_ids=decision.org_ids,
            start_ym=start_ym, end_ym=end_ym, account_codes=account_codes, top_k=top_k, ctx=ctx,
        ))

    if bundle.reason_searcher is not None and not ctx.include_unapproved and bundle.llm_client is not None:
        raw = _search_via_reason_searcher(
            bundle, query_text=query_text, org_ids=decision.org_ids,
            year_month_from=ym_from, year_month_to=ym_to, account_codes=account_codes, top_k=top_k,
        )
        found = _safe(raw)
        if found:
            return found
        # 검색기 오류·원본 0건·사후 필터 후 0건은 모두 인메모리 단어 검색으로 폴백한다(건수만 기록).
        logger.info("reason_searcher 결과 없음(원본 %d건, 필터 통과 0건): 인메모리 검색으로 폴백", len(raw))
        return _memory()
    if bundle.vector_store is not None:
        return _safe(_search_via_vector_store(
            bundle, query_text=query_text, org_ids=decision.org_ids,
            year_month_from=ym_from, year_month_to=ym_to, account_codes=account_codes,
            top_k=top_k, ctx=ctx, decision=decision,
        ))
    return _memory()


def _handle_search_explanations_and_issues(
    bundle: _ToolBundle,
    args: dict[str, Any],
    ctx: QnARequestContext,
) -> ToolExecutionResult:
    decision = authorize_tool_access(args.get("org_ids"), ctx)
    if not decision.allowed:
        return _auth_error(decision)
    query_text = args.get("query_text")
    ym_from = _parse_year_month(args.get("year_month_from"))
    ym_to = _parse_year_month(args.get("year_month_to"))
    account_codes, acc_ok = _parse_account_codes(args.get("account_codes"))
    top_k = _parse_positive_int(args.get("top_k"), default=5, max_value=20)
    arg_err = _search_arg_error(query_text, ym_from, ym_to, acc_ok=acc_ok, top_k=top_k)
    if arg_err is not None:
        return arg_err
    try:
        safe_candidates = _gather_safe_candidates(
            bundle, query_text=query_text, ym_from=ym_from, ym_to=ym_to,
            account_codes=account_codes, top_k=top_k, ctx=ctx, decision=decision,
        )
    except LLMBudgetExceeded:
        raise
    except Exception as exc:
        logger.warning("search_explanations_and_issues failed: %s", type(exc).__name__)
        return ToolExecutionResult(status=ToolStatus.TOOL_TIMEOUT_OR_ERROR, error_code="SEARCH_EXECUTION_ERROR", message="소명 검색 중 오류가 발생했습니다.")

    if not safe_candidates:
        return ToolExecutionResult(status=ToolStatus.NO_DATA_FOUND, message="조건에 해당하는 소명 문서가 없습니다.")
    return _build_search_result(bundle, safe_candidates, ctx.base_version_id)


def _build_search_result(
    bundle: _ToolBundle,
    candidates: Sequence[_SearchCandidate],
    version_id: str,
) -> ToolExecutionResult:
    ev_docs: list[EvidenceDocument] = []
    masked_items: list[MaskedEvidenceItem] = []
    for cand in candidates:
        sentences = split_sentences(cand.text)
        account_name = bundle.account_names.get(cand.account_code, cand.account_code)
        ev_doc, masked_item = _make_evidence_pair(
            bundle.allocator,
            doc_id=cand.doc_id,
            org_id=cand.org_id,
            org_name=cand.org_name,
            account_code=cand.account_code,
            account_name=account_name,
            year_month=cand.year_month,
            version_id=version_id,
            approval_status=cand.approval_status,
            raw_sentences=sentences,
        )
        ev_docs.append(ev_doc)
        masked_items.append(masked_item)
    return ToolExecutionResult(status=ToolStatus.OK, evidence_docs=tuple(ev_docs), masked_evidence=tuple(masked_items))


# =====================================================================
# Tool 5: reconcile_explanation_and_classify (Tier 2)
# =====================================================================


def _handle_reconcile_explanation_and_classify(
    bundle: _ToolBundle,
    args: dict[str, Any],
    ctx: QnARequestContext,
) -> ToolExecutionResult:
    org_id = args.get("org_id")
    decision = authorize_tool_access([org_id] if isinstance(org_id, str) else None, ctx)
    if not decision.allowed:
        return _auth_error(decision)
    account_code, acc_ok = _parse_optional_str(args.get("account_code"))
    year_month = _parse_year_month(args.get("year_month"))
    doc_id, doc_ok = _parse_optional_str(args.get("doc_id"))
    arg_err = _first_arg_error(
        (acc_ok and account_code is not None, _non_empty_str_msg("account_code")),
        (year_month is not None, _year_month_msg("year_month")),
        (doc_ok, _non_empty_str_msg("doc_id")),
    )
    if arg_err is not None:
        return arg_err

    authorized_org = decision.org_ids[0]
    window_set = frozenset(shift_month(year_month, offset) for offset in (-3, -2, -1, 0))
    _, raw_rows, default_status = _resolve_version_rows(bundle, None, ctx)
    permitted_pnl = filter_authorized_pnl(
        raw_rows, ctx, org_ids=(authorized_org,),
        approval_status_by_row=bundle.pnl_approval_statuses, default_approval_status=default_status,
    )
    window_pnl = tuple(
        sorted(
            (r for r in permitted_pnl if r.account_code == account_code and r.year_month in window_set),
            key=lambda r: r.year_month,
        )
    )
    permitted_docs = tuple(filter_authorized_explanations(bundle.explanations, ctx, org_ids=(authorized_org,)))
    report_or_err = _invoke_r_prime_builder(
        bundle, org_id=authorized_org, account_code=account_code, year_month=year_month,
        window_pnl=window_pnl, doc_id=doc_id, explanations=permitted_docs, ctx=ctx, decision=decision,
    )
    if isinstance(report_or_err, ToolExecutionResult):
        return report_or_err
    return _convert_r_prime_to_result(
        bundle, report_or_err, permitted_docs, ctx,
        expected_org_id=authorized_org,
        expected_account_code=account_code,
        expected_year_month=year_month,
        expected_doc_id=doc_id,
    )


def _invoke_r_prime_builder(
    bundle: _ToolBundle,
    *,
    org_id: str,
    account_code: str,
    year_month: str,
    window_pnl: tuple[MonthlyPnl, ...],
    doc_id: str | None,
    explanations: tuple[ExplanationDoc, ...],
    ctx: QnARequestContext,
    decision: AuthDecision,
) -> ReportRPrime | ToolExecutionResult:
    try:
        return bundle.r_prime_builder(
            org_id=org_id,
            account_code=account_code,
            year_month=year_month,
            monthly_pnl=window_pnl,
            llm_client=bundle.llm_client,
            doc_id=doc_id,
            explanations=explanations,
            vector_store=bundle.vector_store,
            include_unapproved=ctx.include_unapproved,
            unapproved_reason=decision.unapproved_reason,
        )
    except LookupError:
        return ToolExecutionResult(status=ToolStatus.NO_DATA_FOUND, error_code="EXPLANATION_NOT_FOUND", message="검증 대상 소명 문서를 찾을 수 없습니다.")
    except NotImplementedError:
        return ToolExecutionResult(status=ToolStatus.TOOL_TIMEOUT_OR_ERROR, error_code="R_PRIME_NOT_IMPLEMENTED", message="소명 정합성 검증 빌더가 아직 연결되지 않았습니다.")
    except LLMBudgetExceeded:
        raise
    except Exception as exc:
        logger.warning("reconcile_explanation_and_classify failed: %s", type(exc).__name__)
        return ToolExecutionResult(status=ToolStatus.TOOL_TIMEOUT_OR_ERROR, error_code="R_PRIME_EXECUTION_ERROR", message="소명 정합성 검증 실행 중 오류가 발생했습니다.")


def _validate_r_prime_result(
    report: ReportRPrime,
    ctx: QnARequestContext,
    *,
    expected_org_id: str,
    expected_account_code: str,
    expected_year_month: str,
    expected_doc_id: str | None,
) -> ToolExecutionResult | None:
    if report.org_id not in ctx.allowed_org_ids:
        return ToolExecutionResult(status=ToolStatus.PERMISSION_DENIED, error_code="ORG_SCOPE_VIOLATION", message="조회 권한이 없는 조직 결과입니다.")
    if not is_record_permitted(report.org_id, report.approval_status, ctx):
        return ToolExecutionResult(status=ToolStatus.UNAPPROVED_ACCESS_DENIED, error_code="UNAPPROVED_POLICY_VIOLATION", message="미승인 자료 접근이 거부되었습니다.")
    if (
        report.org_id != expected_org_id
        or report.account_code != expected_account_code
        or report.year_month != expected_year_month
        or (expected_doc_id is not None and report.doc_id != expected_doc_id)
    ):
        return ToolExecutionResult(
            status=ToolStatus.TOOL_TIMEOUT_OR_ERROR,
            error_code="R_PRIME_RESULT_MISMATCH",
            message="소명 검증 결과 메타데이터가 요청 조건과 일치하지 않습니다.",
        )
    return None


def _build_r_prime_facts(bundle: _ToolBundle, report: ReportRPrime, prov: Provenance, acc_name: str) -> tuple[LedgerFact, ...]:
    rec = report.reconciliation
    is_opex = report.sheet_type is SheetType.OPEX
    d_target, f_target = _classify_gap(rec.target_gap, is_opex=is_opex)
    d_expl, _ = _classify_gap(rec.explained_sum, is_opex=is_opex)
    d_unexpl, f_unexpl = _classify_gap(rec.unexplained_gap, is_opex=is_opex)
    facts: list[LedgerFact] = [
        _make_amount_fact(bundle.allocator, prov, f"{report.org_name} {acc_name} 대상 갭 [{rec.status.value}/{report.audit.audited_nature.value}]", rec.target_gap, signed=True, direction=d_target, favorability=f_target),
        _make_amount_fact(bundle.allocator, prov, f"{report.org_name} {acc_name} 소명 인정 합계", rec.explained_sum, signed=True, direction=d_expl),
        _make_amount_fact(bundle.allocator, prov, f"{report.org_name} {acc_name} 미소명 잔액", rec.unexplained_gap, signed=True, direction=d_unexpl, favorability=f_unexpl),
    ]
    if rec.coverage_rate is not None:
        facts.append(_make_rate_fact(bundle.allocator, prov, f"{report.org_name} {acc_name} 소명 커버리지", rec.coverage_rate, signed=False))
    return tuple(facts)


def _convert_r_prime_to_result(
    bundle: _ToolBundle,
    report: ReportRPrime,
    permitted_docs: Sequence[ExplanationDoc],
    ctx: QnARequestContext,
    *,
    expected_org_id: str,
    expected_account_code: str,
    expected_year_month: str,
    expected_doc_id: str | None,
) -> ToolExecutionResult:
    err = _validate_r_prime_result(
        report, ctx,
        expected_org_id=expected_org_id,
        expected_account_code=expected_account_code,
        expected_year_month=expected_year_month,
        expected_doc_id=expected_doc_id,
    )
    if err is not None:
        return err

    acc_name = report.account_name or bundle.account_names.get(report.account_code, report.account_code)
    prov = Provenance(
        org_id=report.org_id, org_name=report.org_name, account_code=report.account_code,
        account_name=acc_name, year_month=report.year_month, version_id=ctx.base_version_id,
        approval_status=report.approval_status, source_row_id=f"RPRIME:{report.doc_id}", doc_id=report.doc_id,
    )
    facts = _build_r_prime_facts(bundle, report, prov, acc_name)
    raw_sentences = _collect_r_prime_sentences(report, permitted_docs)
    ev_doc, masked_item = _make_evidence_pair(
        bundle.allocator, doc_id=report.doc_id, org_id=report.org_id, org_name=report.org_name,
        account_code=report.account_code, account_name=acc_name, year_month=report.year_month,
        version_id=ctx.base_version_id, approval_status=report.approval_status, raw_sentences=raw_sentences,
    )
    return ToolExecutionResult(
        status=ToolStatus.OK, facts=facts, evidence_docs=(ev_doc,), masked_evidence=(masked_item,),
        message=f"정합성 상태: {report.reconciliation.status.value}, 감사 성격: {report.audit.audited_nature.value}",
    )


def _collect_r_prime_sentences(report: ReportRPrime, permitted_docs: Sequence[ExplanationDoc]) -> tuple[str, ...]:
    matched_doc = next((d for d in permitted_docs if d.doc_id == report.doc_id), None)
    base = list(split_sentences(matched_doc.text)) if matched_doc is not None else list(split_sentences(report.markdown))
    extras = [*(a.message for a in report.audit.alerts), *report.followup_questions]
    for line in extras:
        cleaned = line.strip()
        if cleaned and cleaned not in base:
            base.append(cleaned)
    return tuple(base)
