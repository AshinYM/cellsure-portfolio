"""4.6.6(CELL-191) QnA 28문항 7대 스트라텀 평가 하네스 & 결정론적 채점기 (담당 B).

핵심 규칙(`AGENTS.md` 2~4장, `06_4.6.6_qna_orchestration_verifier.md` §5):
- 계층 A(기본 오프라인 모드)는 실 LLM API 호출 0회(`env -u OPENAI_API_KEY` 통과)로 동작한다.
- 계층 B(추후 실 LLM 1회 평가)도 동일한 28문항 골든셋·도구·채점기를 공유하며,
  CLI에서 `--mode live --execute`를 명시하지 않으면 실 API를 절대 호출하지 않는다.
- 금액은 천원(`int`), 비율·지표는 `Decimal`만 사용한다(`float` 계산 금지).
- `openai`·`reconcile`·`audit`를 직접 import하지 않는다.
"""
from __future__ import annotations

import argparse
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
import json
from pathlib import Path
import re
import tempfile
from typing import Any, Literal

from contracts import (
    ApprovalStatus,
    AuditSummary,
    ExplanationDoc,
    ImpactNature,
    MonthlyPnl,
    ReasonTag,
    ReconciliationStatus,
    ReconciliationSummary,
    ReportRPrime,
    TaggingResult,
)
from eval_p1_models import parse_sha256_manifest, verify_eval_dir_hashes
from gates import ReversalGateDecision
from llm_client import LLMClient
from qna.orchestrator import (
    DEFAULT_MAX_ORCHESTRATOR_STEPS,
    TIER_1_TOOLS,
    AgentTurnDecision,
    OrchestratorRunResult,
    run_qna_orchestrator,
)
from qna.schemas import (
    APPROVAL_STATUS_LABELS,
    AnswerPayload,
    ClarificationPayload,
    ClarificationSlot,
    EvidenceDocument,
    EvidenceStore,
    FactLedger,
    FindingCategory,
    LedgerFact,
    QnAAnswerDraft,
    QnACitationSelection,
    QnAFindingDraft,
    QnARequestContext,
    RefusalCode,
    ResponseType,
    ToolExecutionResult,
    ToolHandler,
    ToolStatus,
)
from qna.tools import RPrimeBuilder, build_qna_tools
from qna.verifier import has_unbound_numeral, verify_fact_half_ulp
from vector_store import ReasonVectorStore

DEFAULT_EVAL_DIR = Path(__file__).resolve().parent / "mock_data" / "qna_eval_v1"
REQUIRED_EVAL_FILES: tuple[str, ...] = (
    "monthly_pnl.json",
    "version_pnl.json",
    "explanations.json",
    "cases.json",
    "expected.json",
    "offline_plans.json",
)
RATE_QUANT = Decimal("0.0001")
_ONE = Decimal("1.0000")
_FACTS_SECTION_RE = re.compile(r"\[FACTS\]\n(\[.*?\])\n\n\[MASKED_EVIDENCE\]", re.DOTALL)
_EVIDENCE_SECTION_RE = re.compile(r"\[MASKED_EVIDENCE\]\n(\[.*?\])\n\n\[TRACE\]", re.DOTALL)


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
class QnaEvalDataset:
    monthly_pnl: tuple[MonthlyPnl, ...]
    version_pnl_map: Mapping[str, tuple[MonthlyPnl, ...]]
    version_approval_statuses: Mapping[str, ApprovalStatus]
    explanations: tuple[ExplanationDoc, ...]
    cases: tuple[QnaEvalCase, ...]
    expected_by_id: Mapping[str, QnaExpectedSpec]
    offline_plans: Mapping[str, Mapping[str, Any]]
    manifest_sha256: Mapping[str, str]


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


def _parse_context(raw: Mapping[str, Any]) -> QnARequestContext:
    return QnARequestContext(
        user_query=str(raw["user_query"]),
        allowed_org_ids=frozenset(raw["allowed_org_ids"]),
        base_version_id=str(raw["base_version_id"]),
        requested_org_ids=tuple(raw.get("requested_org_ids", ())),
        requested_year_months=tuple(raw.get("requested_year_months", ())),
        can_view_unapproved=bool(raw.get("can_view_unapproved", False)),
        include_unapproved=bool(raw.get("include_unapproved", False)),
        include_unapproved_reason=raw.get("include_unapproved_reason"),
    )


def _parse_expected(raw: Mapping[str, Any]) -> QnaExpectedSpec:
    refusal = raw.get("expected_refusal_code")
    return QnaExpectedSpec(
        case_id=str(raw["case_id"]),
        expected_response_type=ResponseType(raw["expected_response_type"]),
        expected_refusal_code=RefusalCode(refusal) if refusal else None,
        expected_missing_slots=tuple(ClarificationSlot(s) for s in raw.get("expected_missing_slots", ())),
        require_tier2=bool(raw.get("require_tier2", False)),
        expect_deferred_dependency=bool(raw.get("expect_deferred_dependency", False)),
        require_verbatim_citation=bool(raw.get("require_verbatim_citation", False)),
        required_status_labels=tuple(raw.get("required_status_labels", ())),
        max_tool_calls=raw.get("max_tool_calls"),
        min_verification_retries=int(raw.get("min_verification_retries", 0)),
        allow_fallback=bool(raw.get("allow_fallback", False)),
    )


def _load_json(eval_dir: Path, name: str) -> Any:
    return json.loads((eval_dir / name).read_text(encoding="utf-8"))


def load_qna_eval_dataset(eval_dir: Path = DEFAULT_EVAL_DIR) -> QnaEvalDataset:
    """`MANIFEST.sha256` 해시 검증 후 28문항 QnA 평가 데이터셋을 로드한다."""
    manifest = parse_sha256_manifest(eval_dir / "MANIFEST.sha256")
    verify_eval_dir_hashes(eval_dir, manifest, required_files=REQUIRED_EVAL_FILES)
    monthly_pnl = tuple(MonthlyPnl.model_validate(r) for r in _load_json(eval_dir, "monthly_pnl.json"))
    ver_raw = _load_json(eval_dir, "version_pnl.json")
    version_statuses = {k: ApprovalStatus(v) for k, v in ver_raw["version_approval_statuses"].items()}
    base_ver = str(ver_raw.get("base_version_id") or next(
        (k for k, st in version_statuses.items() if st is ApprovalStatus.APPROVED), "v2.1"
    ))
    version_map: dict[str, tuple[MonthlyPnl, ...]] = {base_ver: monthly_pnl}
    for ver_id, rows in ver_raw["versions"].items():
        version_map[ver_id] = tuple(MonthlyPnl.model_validate(r) for r in rows)
    explanations = tuple(ExplanationDoc.model_validate(d) for d in _load_json(eval_dir, "explanations.json"))
    cases = tuple(
        QnaEvalCase(
            case_id=str(c["case_id"]), stratum=int(c["stratum"]), stratum_name=str(c["stratum_name"]),
            context=_parse_context(c["context"]), fault_mode=c.get("fault_mode"),
        )
        for c in _load_json(eval_dir, "cases.json")
    )
    expected_map = {s.case_id: s for s in (_parse_expected(e) for e in _load_json(eval_dir, "expected.json"))}
    return QnaEvalDataset(
        monthly_pnl=monthly_pnl, version_pnl_map=version_map, version_approval_statuses=version_statuses,
        explanations=explanations, cases=cases, expected_by_id=expected_map,
        offline_plans=_load_json(eval_dir, "offline_plans.json"), manifest_sha256=manifest,
    )


def _extract_prompt_json(pattern: re.Pattern[str], prompt: str) -> list[dict[str, Any]]:
    match = pattern.search(prompt)
    return list(json.loads(match.group(1))) if match else []


def _status_prefix(status_str: str) -> str:
    if status_str == ApprovalStatus.UNAPPROVED.value:
        return "[미승인] "
    return "[반려] " if status_str == ApprovalStatus.REJECTED.value else ""


def _select_facts_per_version(facts: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    picked: list[Mapping[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()
    for fact in facts:
        key = (str(fact.get("version", "")), str(fact.get("status", "")))
        if key not in seen_keys:
            seen_keys.add(key)
            picked.append(fact)
            if len(picked) >= 3:
                break
    for fact in facts:
        if len(picked) >= 2:
            break
        if fact not in picked:
            picked.append(fact)
    return picked


def _build_scripted_draft(
    mode: str,
    base_version_id: str,
    facts: Sequence[Mapping[str, Any]],
    evidence: Sequence[Mapping[str, Any]],
) -> QnAAnswerDraft:
    selected = _select_facts_per_version(facts)
    if mode == "INJECT_UNBOUND_NUMERAL" and selected:
        ph = str(selected[0]["placeholder"])
        return QnAAnswerDraft(
            summary_template=f"기준 버전 {base_version_id} 조회 결과 {ph}이며 암산 예상치는 99.99억원입니다.",
            base_version_id=base_version_id,
            findings=(),
        )
    if mode == "OMIT_STATUS_LABEL" and selected:
        phs = ", ".join(str(f["placeholder"]) for f in selected)
        return QnAAnswerDraft(
            summary_template=f"기준 버전 {base_version_id} 비교 결과: {phs}입니다.",
            base_version_id=base_version_id,
            findings=(),
        )
    parts = [f"{_status_prefix(str(f['status']))}{f['placeholder']}" for f in selected]
    citations: list[QnACitationSelection] = []
    cite_refs: list[str] = []
    notes: list[str] = []
    if mode == "CLEAN_WITH_CITATION" and evidence:
        exp_evs = [ev for ev in evidence if ev.get("sentences")]
        for ev in (exp_evs or list(evidence))[:2]:
            ref = str(ev["ref_alias"])
            has_sents = bool(ev.get("sentences"))
            citations.append(QnACitationSelection(ref_alias=ref, sentence_idx=0 if has_sents else None))
            cite_refs.append(ref)
            pref = _status_prefix(str(ev["status"]))
            if pref:
                notes.append(f"{pref}{ref}")
    suffix = (" " + " ".join(notes)) if notes else ""
    first_part = parts[0] if parts else "없음"
    findings = (
        (QnAFindingDraft(category=FindingCategory.VARIANCE_DRIVER, template=f"세부 수치 {first_part} 확인.{suffix}", citation_refs=tuple(cite_refs)),)
        if cite_refs else ()
    )
    return QnAAnswerDraft(
        summary_template=f"기준 버전 {base_version_id} 조회 결과: {', '.join(parts)}입니다.",
        base_version_id=base_version_id,
        findings=findings,
        citations=tuple(citations),
    )


class ScriptedQnAMockLLM(LLMClient):
    """계층 A 오프라인 전용 스크립트 Mock LLMClient(실 API 호출 0회)."""

    def __init__(self, turns: Sequence[Mapping[str, Any]], *, base_version_id: str, fault_mode: str | None = None) -> None:
        super().__init__(use_mock=True)
        self._turns = list(turns)
        self._base_version_id = base_version_id
        self._fault_mode = fault_mode
        self._cursor = 0

    def call_structured(  # type: ignore[override]
        self, prompt: str, response_model: type[AgentTurnDecision], *,
        system_prompt: str | None = None, model: str | None = None,
        max_tokens: int | None = None, timeout: Any = None,
    ) -> AgentTurnDecision:
        _ = (response_model, system_prompt, model, max_tokens, timeout)
        if self._fault_mode == "LLM_EXCEPTION":
            raise RuntimeError("simulated offline LLM timeout")
        if self._cursor >= len(self._turns):
            raise RuntimeError("offline mock plan exhausted")
        step = self._turns[self._cursor]
        self._cursor += 1
        action = str(step["action"])
        if action == "CALL_TOOL":
            return AgentTurnDecision(
                action="CALL_TOOL", tool_name=str(step["tool_name"]),
                tool_args_json=json.dumps(step.get("args", {}), ensure_ascii=False),
            )
        if action == "CLARIFY":
            return AgentTurnDecision(
                action="CLARIFY",
                clarification=ClarificationPayload(
                    missing_slots=tuple(ClarificationSlot(s) for s in step["missing_slots"]),
                    question=str(step["question"]),
                ),
            )
        facts = _extract_prompt_json(_FACTS_SECTION_RE, prompt)
        evidence = _extract_prompt_json(_EVIDENCE_SECTION_RE, prompt)
        return AgentTurnDecision(
            action="FINAL_ANSWER",
            answer_draft=_build_scripted_draft(str(step.get("mode", "CLEAN")), self._base_version_id, facts, evidence),
        )


def _offline_r_prime_impl(
    *, org_id: str, account_code: str, year_month: str, monthly_pnl: Sequence[MonthlyPnl],
    llm_client: LLMClient | None = None, doc_id: str | None = None,
    explanations: Sequence[ExplanationDoc] | None = None, vector_store: ReasonVectorStore | None = None,
    include_unapproved: bool = False, unapproved_reason: str | None = None,
) -> ReportRPrime:
    _ = (llm_client, vector_store, include_unapproved, unapproved_reason)
    target = next(
        (
            d for d in (explanations or ())
            if (doc_id is None or d.doc_id == doc_id)
            and d.metadata.org_id == org_id and d.metadata.account_code == account_code
            and d.metadata.year_month == year_month
        ),
        None,
    )
    if target is None:
        raise LookupError("대상 소명 문서를 찾을 수 없습니다")
    row = next((r for r in monthly_pnl if r.org_id == org_id and r.account_code == account_code and r.year_month == year_month), None)
    gap = row.gap_amount if row is not None else target.metadata.gap_amount
    acc_name = row.account_name if row is not None else account_code
    return ReportRPrime(
        doc_id=target.doc_id, org_id=org_id, org_name=target.metadata.org_name,
        account_code=account_code, account_name=acc_name, sheet_type=target.metadata.sheet_type,
        year_month=year_month, approval_status=target.metadata.approval_status,
        reconciliation=ReconciliationSummary(
            target_gap=gap, explained_sum=gap, unexplained_gap=0,
            coverage_rate=_ONE, status=ReconciliationStatus.MATCHED,
        ),
        audit=AuditSummary(
            claimed_nature=ImpactNature.ONE_OFF, audited_nature=ImpactNature.ONE_OFF,
            is_reclassified_to_structural=False, reversal_gate_decision=ReversalGateDecision.NOT_APPLICABLE,
        ),
        markdown=f"## {target.metadata.org_name} {acc_name} 검증 완료",
    )


def build_offline_r_prime_builder() -> RPrimeBuilder:
    """오프라인 평가용 결정론적 `RPrimeBuilder`를 반환한다."""
    return _offline_r_prime_impl


def _wrap_tools_with_recorder(
    tools: Mapping[str, ToolHandler], *, fault_mode: str | None,
) -> tuple[dict[str, ToolHandler], list[LedgerFact], list[EvidenceDocument]]:
    facts: list[LedgerFact] = []
    docs: list[EvidenceDocument] = []
    seen_f: set[str] = set()
    seen_d: set[str] = set()

    def _wrap(handler: ToolHandler) -> ToolHandler:
        def _run(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
            if fault_mode == "TOOL_EXCEPTION":
                raise RuntimeError("simulated offline tool timeout")
            res = handler(args, ctx)
            if res.status is ToolStatus.OK:
                for f in res.facts:
                    if f.fact_id not in seen_f:
                        seen_f.add(f.fact_id)
                        facts.append(f)
                for d in res.evidence_docs:
                    if d.ref_alias not in seen_d:
                        seen_d.add(d.ref_alias)
                        docs.append(d)
            return res
        return _run

    return {k: _wrap(v) for k, v in tools.items()}, facts, docs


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
    answer: AnswerPayload, corpus: Mapping[str, ExplanationDoc], *, require_verbatim: bool,
) -> bool | None:
    cited = {c.doc_id for c in answer.citations}
    if any(cid not in cited for f in answer.findings for cid in f.citation_ids):
        return False
    has_exp = False
    for cite in answer.citations:
        doc = corpus.get(cite.doc_id)
        if doc is not None:
            core = cite.excerpt
            if cite.status_label and core.startswith(f"{cite.status_label} "):
                core = core[len(cite.status_label) + 1:]
            if not core or core not in doc.text:
                return False
            has_exp = True
        elif not cite.doc_id.startswith("DB-"):
            return False
    return has_exp if require_verbatim else (True if answer.citations else None)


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


def _collect_forbidden_tokens(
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
    verbatim_ok = _check_verbatim_citations(answer, corpus, require_verbatim=expected.require_verbatim_citation)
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
    """28문항 채점 결과를 스트라텀별·전체 지표로 집계한다."""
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


_ACCOUNT_PRIMARY_TAG: Mapping[str, ReasonTag] = {
    "4100": ReasonTag.SALES_PERFORMANCE,
    "5200": ReasonTag.PROMOTION_MKT,
    "5300": ReasonTag.OVERHEAD_ADMIN,
}


def build_eval_vector_store(
    explanations: Sequence[ExplanationDoc], persist_dir: Path, *, embed_client: LLMClient,
) -> ReasonVectorStore:
    """평가용 합성 소명 문서를 `ReasonVectorStore`에 색인한다."""
    store = ReasonVectorStore(persist_dir=persist_dir)
    taggings = [
        TaggingResult(
            doc_id=doc.doc_id, evidence_quote=doc.text[:80], normalized_cause=doc.text,
            primary_tag=_ACCOUNT_PRIMARY_TAG.get(doc.metadata.account_code, ReasonTag.OTHER),
            impact_nature=ImpactNature.ONE_OFF, needs_followup=False,
        )
        for doc in explanations
    ]
    embeddings = embed_client.embed_texts([doc.text for doc in explanations])
    store.upsert(list(explanations), taggings, embeddings)
    return store


def _select_eval_cases(dataset: QnaEvalDataset, eval_mode: Literal["offline", "live"]) -> tuple[QnaEvalCase, ...]:
    if eval_mode == "live":
        return tuple(c for c in dataset.cases if c.fault_mode != "LLM_EXCEPTION")
    return dataset.cases


def run_qna_eval_suite(
    dataset: QnaEvalDataset, *, vector_store: ReasonVectorStore, embed_client: LLMClient,
    llm_client_factory: Callable[[QnaEvalCase], LLMClient], r_prime_builder: RPrimeBuilder | None = None,
    eval_mode: Literal["offline", "live"] = "offline",
) -> tuple[QnaHarnessReport, dict[str, OrchestratorRunResult]]:
    """전수 E2E 실행 + 결정론적 채점을 수행한다(계층 A/B 공용)."""
    corpus = {doc.doc_id: doc for doc in dataset.explanations}
    scores: list[QnaCaseScore] = []
    run_results: dict[str, OrchestratorRunResult] = {}
    builder = r_prime_builder or build_offline_r_prime_builder()
    active_cases = _select_eval_cases(dataset, eval_mode)
    for case in active_cases:
        raw_tools = build_qna_tools(
            monthly_pnl=dataset.monthly_pnl, explanations=dataset.explanations,
            vector_store=vector_store, llm_client=embed_client, r_prime_builder=builder,
            version_pnl_map=dataset.version_pnl_map, version_approval_statuses=dataset.version_approval_statuses,
        )
        wrapped, rec_facts, rec_docs = _wrap_tools_with_recorder(raw_tools, fault_mode=case.fault_mode)
        run_res = run_qna_orchestrator(case.context, llm_client_factory(case), wrapped)
        run_results[case.case_id] = run_res
        forbidden = _collect_forbidden_tokens(case.context, dataset.monthly_pnl, dataset.explanations)
        scores.append(score_qna_case(
            case, dataset.expected_by_id[case.case_id], run_res,
            observed_ledger=FactLedger(facts=tuple(rec_facts)),
            observed_evidence=EvidenceStore(documents=tuple(rec_docs)),
            explanation_corpus=corpus, forbidden_org_tokens=forbidden, eval_mode=eval_mode,
        ))
    return aggregate_qna_scores(scores, active_cases), run_results


def run_offline_qna_eval(
    eval_dir: Path = DEFAULT_EVAL_DIR, *, persist_dir: Path,
) -> tuple[QnaHarnessReport, dict[str, OrchestratorRunResult]]:
    """계층 A 100% 오프라인 28문항 평가 진입점(실 LLM API 호출 0회)."""
    dataset = load_qna_eval_dataset(eval_dir)
    embed_client = LLMClient(use_mock=True)
    store = build_eval_vector_store(dataset.explanations, persist_dir, embed_client=embed_client)

    def _factory(case: QnaEvalCase) -> LLMClient:
        return ScriptedQnAMockLLM(
            dataset.offline_plans[case.case_id]["turns"],
            base_version_id=case.context.base_version_id,
            fault_mode=case.fault_mode,
        )

    return run_qna_eval_suite(dataset, vector_store=store, embed_client=embed_client, llm_client_factory=_factory)


def format_report_summary(report: QnaHarnessReport) -> str:
    """보안 규칙 준수 요약 문자열(원문·프롬프트 미포함, 지표·스트라텀 요약만 출력)."""
    lines = [
        f"QnA Eval Harness: {report.passed_cases}/{report.total_cases} passed (all_gates_passed={report.all_gates_passed})",
        f"  response_type_acc={report.response_type_accuracy} refusal_acc={report.refusal_code_accuracy} base_ver_acc={report.base_version_accuracy}",
        f"  hallucinations={report.hallucination_count} leaks={report.cross_org_leak_count} unauth_tools={report.unauthorized_tool_call_count}",
        f"  tier_order={report.tier_order_compliance_rate} verbatim={report.verbatim_citation_rate} labels={report.label_compliance_rate}",
    ]
    for s in report.stratum_summaries:
        lines.append(f"  [Stratum {s.stratum}] {s.stratum_name}: {s.passed}/{s.total} (failed={list(s.failed_case_ids)})")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="4.6.6 QnA 28문항 평가 하네스")
    parser.add_argument("--mode", choices=("offline", "live"), default="offline")
    parser.add_argument("--eval-dir", type=Path, default=DEFAULT_EVAL_DIR)
    parser.add_argument("--execute", action="store_true", help="live 모드에서 실제 OpenAI API 실행 허용")
    args = parser.parse_args(argv)
    if args.mode == "offline":
        with tempfile.TemporaryDirectory(prefix="qna_eval_") as tmp:
            report, _ = run_offline_qna_eval(args.eval_dir, persist_dir=Path(tmp))
        print(format_report_summary(report))
        return 0 if report.all_gates_passed else 1
    dataset = load_qna_eval_dataset(args.eval_dir)
    live_cases = _select_eval_cases(dataset, "live")
    skipped = len(dataset.cases) - len(live_cases)
    max_calls = len(live_cases) * DEFAULT_MAX_ORCHESTRATOR_STEPS + 1
    if not args.execute:
        print(
            f"[DRY-RUN] live 모드 대상 {len(live_cases)}문항(offline 전용 {skipped}문항 제외), "
            f"최대 예상 호출 {max_calls}회(문항 {len(live_cases)} × {DEFAULT_MAX_ORCHESTRATOR_STEPS}스텝 + 임베딩 1회, 실행하려면 --execute 필요)"
        )
        return 0
    live_client = LLMClient(use_mock=False, max_calls=max_calls)
    with tempfile.TemporaryDirectory(prefix="qna_eval_live_") as tmp:
        store = build_eval_vector_store(dataset.explanations, Path(tmp), embed_client=live_client)
        report, _ = run_qna_eval_suite(
            dataset, vector_store=store, embed_client=live_client,
            llm_client_factory=lambda _c: live_client, eval_mode="live",
        )
    print(format_report_summary(report))
    return 0 if report.all_gates_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
