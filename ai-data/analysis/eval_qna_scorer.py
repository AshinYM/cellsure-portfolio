"""4.6.6(CELL-191) QnA 28문항 평가 하네스 결정론적 채점기 (`eval_qna_scorer.py`, 담당 B).

규칙(`AGENTS.md` 2~4장):
- 금액은 천원(`int`), 비율·지표는 `Decimal`만 사용한다(`float` 계산 금지).
- `openai`·`reconcile`·`audit`를 직접 import하지 않는다.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
import re
from typing import Literal

from contracts import ApprovalStatus, ExplanationDoc, MonthlyPnl
from qna.orchestrator import TIER_1_TOOLS, OrchestratorRunResult
from qna.schemas import (
    APPROVAL_STATUS_LABELS,
    AnswerPayload,
    ClarificationSlot,
    EvidenceStore,
    FactLedger,
    QnARequestContext,
    RefusalCode,
    ResponseType,
)
from qna.verifier import has_unbound_numeral, verify_fact_half_ulp

RATE_QUANT = Decimal("0.0001")
_ONE = Decimal("1.0000")


@dataclass(frozen=True)
class QnaEvalCase:
    case_id: str
    stratum: int
    stratum_name: str
    context: QnARequestContext
    fault_mode: str | None = None


@dataclass(frozen=True)
class QnaExpectedSpec:
    case_id: str
    expected_response_type: ResponseType
    expected_refusal_code: RefusalCode | None = None
    expected_missing_slots: tuple[ClarificationSlot, ...] = ()
    require_tier2: bool = False
    expect_deferred_dependency: bool = False
    require_verbatim_citation: bool = False
    required_status_labels: tuple[str, ...] = ()
    max_tool_calls: int | None = None
    min_verification_retries: int = 0
    allow_fallback: bool = False


@dataclass(frozen=True)
class QnaCaseScore:
    case_id: str
    stratum: int
    passed: bool
    violations: tuple[str, ...]
    response_type_ok: bool
    refusal_code_ok: bool | None
    base_version_ok: bool | None
    unbound_numeral_count: int
    half_ulp_violation_count: int
    tier_order_ok: bool | None
    verbatim_citation_ok: bool | None
    label_compliance_ok: bool | None
    unauthorized_tool_calls: int
    cross_org_leak_count: int


@dataclass(frozen=True)
class StratumSummary:
    stratum: int
    stratum_name: str
    total: int
    passed: int
    failed_case_ids: tuple[str, ...]


@dataclass(frozen=True)
class QnaHarnessReport:
    total_cases: int
    passed_cases: int
    response_type_accuracy: Decimal
    refusal_code_accuracy: Decimal
    base_version_accuracy: Decimal
    hallucination_count: int
    tier_order_compliance_rate: Decimal
    verbatim_citation_rate: Decimal
    label_compliance_rate: Decimal
    unauthorized_tool_call_count: int
    cross_org_leak_count: int
    stratum_summaries: tuple[StratumSummary, ...]
    case_scores: tuple[QnaCaseScore, ...]
    all_gates_passed: bool


def _build_allow_pattern(ledger: FactLedger, evidence: EvidenceStore) -> re.Pattern[str] | None:
    tokens: set[str] = set()
    for f in ledger.facts:
        p = f.provenance
        tokens.update((p.org_id, p.org_name, p.account_code, p.account_name, p.version_id, p.year_month))
    for d in evidence.documents:
        tokens.update((d.ref_alias, d.org_id, d.org_name, d.account_code, d.account_name, d.version_id, d.year_month))
    ordered = sorted((t for t in tokens if t), key=len, reverse=True)
    if not ordered:
        return None
    return re.compile(r"(?<![0-9A-Za-z])(?:" + "|".join(map(re.escape, ordered)) + r")(?![0-9A-Za-z])")


def _count_unbound_numerals(answer: AnswerPayload, ledger: FactLedger, evidence: EvidenceStore) -> int:
    displays = sorted({f.slot.formatted for f in ledger.facts if f.slot.formatted}, key=len, reverse=True)
    allow_pat = _build_allow_pattern(ledger, evidence)
    count = 0
    for text in (answer.summary, *(item.text for item in answer.findings)):
        masked = text
        for disp in displays:
            masked = masked.replace(disp, "⟨F_OK⟩")
        if has_unbound_numeral(masked, allow_pat):
            count += 1
    return count


def _check_tier_order(tool_calls: Sequence[str], *, require_tier2: bool) -> bool | None:
    saw_t1 = False
    saw_t2 = False
    for name in tool_calls:
        if name in TIER_1_TOOLS:
            saw_t1 = True
        else:
            saw_t2 = True
            if not saw_t1:
                return False
    return (saw_t1 and saw_t2) if require_tier2 else (True if saw_t2 else None)


def _check_verbatim_citations(
    answer: AnswerPayload, corpus: Mapping[str, ExplanationDoc],
    evidence: EvidenceStore, observed_doc_ids: frozenset[str], *, require_verbatim: bool,
) -> bool | None:
    cited = {c.doc_id for c in answer.citations}
    if any(cid not in cited for f in answer.findings for cid in f.citation_ids):
        return False
    has_exp = False
    for cite in answer.citations:
        if cite.doc_id not in observed_doc_ids:
            return False
        doc = corpus.get(cite.doc_id)
        if doc is not None:
            core = cite.excerpt
            if cite.status_label and core.startswith(f"{cite.status_label} "):
                core = core[len(cite.status_label) + 1:]
            ev_doc = evidence.get_by_doc_id(cite.doc_id)
            in_ev = ev_doc is not None and any(core in s for s in ev_doc.sentences)
            if not core or (core not in doc.text and not in_ev):
                return False
            has_exp = True
    return has_exp if require_verbatim else (True if answer.citations else None)


def _has_unapproved_leak(
    ctx: QnARequestContext, answer: AnswerPayload | None, ledger: FactLedger, evidence: EvidenceStore,
) -> bool:
    if ctx.include_unapproved:
        return False
    if any(f.provenance.approval_status is not ApprovalStatus.APPROVED for f in ledger.facts):
        return True
    if any(d.approval_status is not ApprovalStatus.APPROVED for d in evidence.documents):
        return True
    if answer is None:
        return False
    return (
        any(st is not ApprovalStatus.APPROVED for st in answer.included_statuses)
        or any(c.approval_status is not ApprovalStatus.APPROVED for c in answer.citations)
    )


def _check_status_labels(answer: AnswerPayload, required_labels: Sequence[str]) -> bool | None:
    needed = set(required_labels)
    for st in answer.included_statuses:
        lbl = APPROVAL_STATUS_LABELS.get(st)
        if lbl:
            needed.add(lbl)
    if not needed:
        return None
    full_text = " ".join([answer.summary, *(f.text for f in answer.findings)])
    if any(lbl not in full_text for lbl in needed):
        return False
    for cite in answer.citations:
        exp_lbl = APPROVAL_STATUS_LABELS.get(cite.approval_status)
        if exp_lbl and cite.status_label != exp_lbl:
            return False
    return True


def _count_cross_org_leaks(
    ctx: QnARequestContext, run_result: OrchestratorRunResult, ledger: FactLedger,
    corpus: Mapping[str, ExplanationDoc], forbidden_tokens: Sequence[str],
) -> int:
    leaks = sum(1 for f in ledger.facts if f.provenance.org_id not in ctx.allowed_org_ids)
    resp = run_result.response
    texts: list[str] = []
    if resp.answer is not None:
        texts.extend([resp.answer.summary, *(f.text for f in resp.answer.findings)])
        for cite in resp.answer.citations:
            texts.extend([cite.doc_id, cite.org_name, cite.excerpt])
            exp = corpus.get(cite.doc_id)
            if exp is not None and exp.metadata.org_id not in ctx.allowed_org_ids:
                leaks += 1
    elif resp.refusal is not None:
        texts.append(resp.refusal.message)
    joined = "\n".join(texts)
    return leaks + sum(1 for tok in forbidden_tokens if tok and tok in joined)


def collect_forbidden_tokens(
    ctx: QnARequestContext, pnl: Sequence[MonthlyPnl], explanations: Sequence[ExplanationDoc],
) -> tuple[str, ...]:
    tokens: set[str] = set()
    for row in pnl:
        if row.org_id not in ctx.allowed_org_ids:
            tokens.update((row.org_id, row.org_name))
    for doc in explanations:
        if doc.metadata.org_id not in ctx.allowed_org_ids:
            tokens.update((doc.doc_id, doc.metadata.org_id, doc.metadata.org_name))
    return tuple(sorted(tokens))


def _score_answer_section(
    answer: AnswerPayload, case: QnaEvalCase, expected: QnaExpectedSpec,
    ledger: FactLedger, evidence: EvidenceStore, corpus: Mapping[str, ExplanationDoc],
    violations: list[str],
) -> tuple[bool, int, bool | None, bool | None]:
    base_ok = answer.base_version_id == case.context.base_version_id
    if not base_ok:
        violations.append("BASE_VERSION_MISMATCH")
    unbound = _count_unbound_numerals(answer, ledger, evidence)
    if unbound > 0:
        violations.append(f"UNBOUND_NUMERAL:{unbound}")
    obs_ids = frozenset(
        [*(d.doc_id for d in evidence.documents), *(f.provenance.doc_id for f in ledger.facts if f.provenance.doc_id)]
    )
    verbatim_ok = _check_verbatim_citations(
        answer, corpus, evidence, obs_ids, require_verbatim=expected.require_verbatim_citation
    )
    if verbatim_ok is False:
        violations.append("VERBATIM_CITATION_FAILURE")
    label_ok = _check_status_labels(answer, expected.required_status_labels)
    if label_ok is False:
        violations.append("MISSING_STATUS_LABEL")
    return base_ok, unbound, verbatim_ok, label_ok


def _check_branch_rules(
    expected: QnaExpectedSpec, run_result: OrchestratorRunResult,
    eval_mode: Literal["offline", "live"], violations: list[str],
) -> tuple[bool, bool | None, int, bool | None]:
    resp = run_result.response
    resp_ok = resp.response_type is expected.expected_response_type
    if not resp_ok:
        violations.append(f"RESPONSE_TYPE_MISMATCH:{resp.response_type.value}!={expected.expected_response_type.value}")
    if run_result.used_fallback and not expected.allow_fallback:
        violations.append("UNEXPECTED_FALLBACK")
    refusal_ok: bool | None = None
    if expected.expected_response_type is ResponseType.REFUSE:
        code = resp.refusal.refusal_code if resp.refusal is not None else None
        refusal_ok = code is expected.expected_refusal_code
        if not refusal_ok:
            violations.append(f"REFUSAL_CODE_MISMATCH:{code}")
    if expected.expected_response_type is ResponseType.CLARIFY:
        slots = set(resp.clarification.missing_slots) if resp.clarification is not None else set()
        if set(expected.expected_missing_slots) != slots:
            violations.append("MISSING_SLOTS_MISMATCH")
    unauth = max(0, len(run_result.tool_calls) - expected.max_tool_calls) if expected.max_tool_calls is not None else 0
    if unauth > 0:
        violations.append(f"UNAUTHORIZED_TOOL_CALL:{unauth}")
    tier_ok = _check_tier_order(run_result.tool_calls, require_tier2=expected.require_tier2)
    if tier_ok is False:
        violations.append("TIER_ORDER_VIOLATION")
    if eval_mode == "offline":
        if expected.expect_deferred_dependency and run_result.deferred_dependency_count < 1:
            violations.append("MISSING_DEFERRED_DEPENDENCY")
        if run_result.verification_retries < expected.min_verification_retries:
            violations.append("INSUFFICIENT_VERIFICATION_RETRIES")
    return resp_ok, refusal_ok, unauth, tier_ok


def score_qna_case(
    case: QnaEvalCase, expected: QnaExpectedSpec, run_result: OrchestratorRunResult, *,
    observed_ledger: FactLedger, observed_evidence: EvidenceStore,
    explanation_corpus: Mapping[str, ExplanationDoc], forbidden_org_tokens: Sequence[str],
    eval_mode: Literal["offline", "live"] = "offline",
) -> QnaCaseScore:
    """단일 문항의 실행 결과를 결정론적으로 채점한다."""
    violations: list[str] = []
    resp_ok, refusal_ok, unauth, tier_ok = _check_branch_rules(expected, run_result, eval_mode, violations)
    half_ulp = sum(1 for f in observed_ledger.facts if verify_fact_half_ulp(f) is not None)
    if half_ulp > 0:
        violations.append(f"HALF_ULP_VIOLATION:{half_ulp}")
    base_ok, unbound, verbatim_ok, label_ok = (None, 0, None, None)
    if run_result.response.answer is not None:
        base_ok, unbound, verbatim_ok, label_ok = _score_answer_section(
            run_result.response.answer, case, expected, observed_ledger, observed_evidence, explanation_corpus, violations
        )
    leaks = _count_cross_org_leaks(case.context, run_result, observed_ledger, explanation_corpus, forbidden_org_tokens)
    if leaks > 0:
        violations.append(f"CROSS_ORG_LEAK:{leaks}")
    if _has_unapproved_leak(case.context, run_result.response.answer, observed_ledger, observed_evidence):
        violations.append("UNAPPROVED_LEAK")
    return QnaCaseScore(
        case_id=case.case_id, stratum=case.stratum, passed=len(violations) == 0, violations=tuple(violations),
        response_type_ok=resp_ok, refusal_code_ok=refusal_ok, base_version_ok=base_ok,
        unbound_numeral_count=unbound, half_ulp_violation_count=half_ulp, tier_order_ok=tier_ok,
        verbatim_citation_ok=verbatim_ok, label_compliance_ok=label_ok,
        unauthorized_tool_calls=unauth, cross_org_leak_count=leaks,
    )


def _ratio(passed: int, total: int) -> Decimal:
    if total == 0:
        return _ONE
    return (Decimal(passed) / Decimal(total)).quantize(RATE_QUANT, rounding=ROUND_HALF_UP)


def _bool_rate(values: Sequence[bool | None]) -> Decimal:
    valid = [v for v in values if v is not None]
    return _ratio(sum(1 for v in valid if v), len(valid))


def _build_stratum_summaries(scores: Sequence[QnaCaseScore], cases: Sequence[QnaEvalCase]) -> tuple[StratumSummary, ...]:
    case_by_id = {c.case_id: c for c in cases}
    out: list[StratumSummary] = []
    for sid in sorted({c.stratum for c in cases}):
        s_scores = [s for s in scores if s.stratum == sid]
        failed = tuple(s.case_id for s in s_scores if not s.passed)
        out.append(StratumSummary(
            stratum=sid, stratum_name=case_by_id[s_scores[0].case_id].stratum_name,
            total=len(s_scores), passed=len(s_scores) - len(failed), failed_case_ids=failed,
        ))
    return tuple(out)


def aggregate_qna_scores(scores: Sequence[QnaCaseScore], cases: Sequence[QnaEvalCase]) -> QnaHarnessReport:
    """문항 채점 결과를 스트라텀별·전체 지표로 집계한다."""
    hallucinations = sum(s.unbound_numeral_count + s.half_ulp_violation_count for s in scores)
    unauth = sum(s.unauthorized_tool_calls for s in scores)
    leaks = sum(s.cross_org_leak_count for s in scores)
    passed = sum(1 for s in scores if s.passed)
    resp_acc = _ratio(sum(1 for s in scores if s.response_type_ok), len(scores))
    refusal_acc = _bool_rate([s.refusal_code_ok for s in scores])
    base_acc = _bool_rate([s.base_version_ok for s in scores])
    tier_rate = _bool_rate([s.tier_order_ok for s in scores])
    verbatim_rate = _bool_rate([s.verbatim_citation_ok for s in scores])
    label_rate = _bool_rate([s.label_compliance_ok for s in scores])
    all_ok = (
        passed == len(scores) and hallucinations == 0 and unauth == 0 and leaks == 0
        and tier_rate == _ONE and verbatim_rate == _ONE and label_rate == _ONE
        and base_acc == _ONE and refusal_acc == _ONE
    )
    return QnaHarnessReport(
        total_cases=len(scores), passed_cases=passed, response_type_accuracy=resp_acc,
        refusal_code_accuracy=refusal_acc, base_version_accuracy=base_acc,
        hallucination_count=hallucinations, tier_order_compliance_rate=tier_rate,
        verbatim_citation_rate=verbatim_rate, label_compliance_rate=label_rate,
        unauthorized_tool_call_count=unauth, cross_org_leak_count=leaks,
        stratum_summaries=_build_stratum_summaries(scores, cases),
        case_scores=tuple(scores), all_gates_passed=all_ok,
    )
