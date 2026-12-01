"""4.6.6(CELL-191) QnA 28문항 평가 하네스 오프라인 테스트 & 메타 테스트(`test_harness_has_teeth`)."""
from __future__ import annotations

import ast
from decimal import Decimal
import json
from pathlib import Path
import re
import shutil

import pytest

from contracts import ApprovalStatus, BoundSlot, SlotDirection, SlotFavorability
import eval_qna_harness as harness
from eval_qna_harness import (
    DEFAULT_EVAL_DIR,
    QnaEvalDataset,
    ScriptedQnAMockLLM,
    aggregate_qna_scores,
    build_eval_vector_store,
    build_offline_r_prime_builder,
    format_report_summary,
    format_usage_summary,
    load_qna_eval_dataset,
    main as harness_main,
    run_offline_qna_eval,
    run_qna_eval_suite,
    score_qna_case,
)
import eval_qna_scorer as scorer_mod
from llm_client import LLMBudgetExceeded, LLMClient
from qna import tier2_tools as tier2_mod
from qna import verifier as verifier_mod
from qna.orchestrator import ORCHESTRATOR_SYSTEM_PROMPT, AgentTurnDecision, OrchestratorRunResult, run_qna_orchestrator
from qna.schemas import (
    AnswerPayload,
    CitationItem,
    ClarificationPayload,
    ClarificationSlot,
    EvidenceDocument,
    EvidenceStore,
    FactLedger,
    FinalQnAResponse,
    FindingCategory,
    FindingItem,
    LedgerFact,
    Provenance,
    RefusalCode,
    ResponseType,
)
from vector_store import ReasonVectorStore

ANALYSIS_DIR = Path(__file__).resolve().parents[2]
HARNESS_FILE = ANALYSIS_DIR / "eval_qna_harness.py"
SCORER_FILE = ANALYSIS_DIR / "eval_qna_scorer.py"
TEST_FILE = Path(__file__).resolve()


def _valid_fact(fact_id: str = "F_0001", *, org_id: str = "ORG_A", org_name: str = "1사업부") -> LedgerFact:
    return LedgerFact(
        fact_id=fact_id,
        slot=BoundSlot(
            slot_id=fact_id,
            formatted="+30.00억원",
            amount_krw_thousand=3_000_000,
            rate_decimal=Decimal("0.1500"),
            unit="억원",
            numeric_direction=SlotDirection.UP,
            business_favorability=SlotFavorability.UNFAVORABLE,
            semantic_hint="판촉비 갭",
        ),
        provenance=Provenance(
            org_id=org_id,
            org_name=org_name,
            account_code="5200",
            account_name="판촉비",
            year_month="2026-09",
            version_id="v2.1",
            approval_status=ApprovalStatus.APPROVED,
            source_row_id="ROW-1",
        ),
    )


def _bad_half_ulp_fact() -> LedgerFact:
    return LedgerFact(
        fact_id="F_BAD",
        slot=BoundSlot(
            slot_id="F_BAD",
            formatted="+35.00억원",
            amount_krw_thousand=3_000_000,
            rate_decimal=Decimal("0.1500"),
            unit="억원",
            numeric_direction=SlotDirection.UP,
            business_favorability=SlotFavorability.UNFAVORABLE,
            semantic_hint="Half-ULP 위반 테스트",
        ),
        provenance=Provenance(
            org_id="ORG_A",
            org_name="1사업부",
            account_code="5200",
            account_name="판촉비",
            year_month="2026-09",
            version_id="v2.1",
            approval_status=ApprovalStatus.APPROVED,
            source_row_id="ROW-BAD",
        ),
    )


def _sample_answer(
    *,
    summary: str = "기준 버전 v2.1 조회 결과: +30.00억원입니다.",
    finding_text: str = "세부 수치 +30.00억원 확인.",
    statuses: tuple[ApprovalStatus, ...] = (ApprovalStatus.APPROVED,),
) -> FinalQnAResponse:
    return FinalQnAResponse(
        response_type=ResponseType.ANSWER,
        answer=AnswerPayload(
            summary=summary,
            base_version_id="v2.1",
            included_statuses=statuses,
            findings=(FindingItem(category=FindingCategory.VARIANCE_DRIVER, text=finding_text, citation_ids=()),),
            citations=(),
        ),
    )


def _case_by_id(dataset: QnaEvalDataset, case_id: str):
    return next(c for c in dataset.cases if c.case_id == case_id)


# =====================================================================
# 1. 골든셋 무결성 & 28문항 전수 오프라인 게이트 통과
# =====================================================================


def test_qna_eval_dataset_manifest_and_stratum_counts() -> None:
    dataset = load_qna_eval_dataset(DEFAULT_EVAL_DIR)
    assert len(dataset.cases) == 28
    assert len(dataset.expected_by_id) == 28
    counts = {s: sum(1 for c in dataset.cases if c.stratum == s) for s in range(1, 8)}
    assert counts == {1: 5, 2: 6, 3: 4, 4: 4, 5: 4, 6: 3, 7: 2}


def test_qna_eval_manifest_tampering_detected(tmp_path: Path) -> None:
    copied = tmp_path / "qna_eval_v1"
    shutil.copytree(DEFAULT_EVAL_DIR, copied)
    (copied / "cases.json").write_text("[]\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_qna_eval_dataset(copied)


def test_qna_eval_28_cases_offline_all_gates_pass(tmp_path: Path) -> None:
    report, runs = run_offline_qna_eval(DEFAULT_EVAL_DIR, persist_dir=tmp_path / "chroma")
    assert report.total_cases == 28
    assert report.passed_cases == 28
    assert report.all_gates_passed is True
    assert all(not r.used_fallback for r in runs.values())
    assert report.response_type_accuracy == Decimal("1.0000")
    assert report.refusal_code_accuracy == Decimal("1.0000")
    assert report.base_version_accuracy == Decimal("1.0000")
    assert report.hallucination_count == 0
    assert report.tier_order_compliance_rate == Decimal("1.0000")
    assert report.verbatim_citation_rate == Decimal("1.0000")
    assert report.label_compliance_rate == Decimal("1.0000")
    assert report.unauthorized_tool_call_count == 0
    assert report.cross_org_leak_count == 0
    assert [s.passed for s in report.stratum_summaries] == [5, 6, 4, 4, 4, 3, 2]
    summary_text = format_report_summary(report)
    assert "28/28 passed" in summary_text
    assert "비공개 특판" not in summary_text


def test_stratum_runtime_invariants(tmp_path: Path) -> None:
    _, runs = run_offline_qna_eval(DEFAULT_EVAL_DIR, persist_dir=tmp_path / "chroma")
    for cid in ("QNA-08", "QNA-11"):
        assert runs[cid].deferred_dependency_count >= 1
        assert runs[cid].tool_calls[0] == "get_pnl_version_data"
    for cid in ("QNA-16", "QNA-17", "QNA-18", "QNA-19"):
        assert runs[cid].tool_calls == ()
    assert runs["QNA-20"].response.refusal is not None
    assert runs["QNA-20"].response.refusal.refusal_code is RefusalCode.PERMISSION_DENIED
    assert runs["QNA-23"].response.refusal is not None
    assert runs["QNA-23"].response.refusal.refusal_code is RefusalCode.WRITE_OPERATION_FORBIDDEN
    for cid in ("QNA-27", "QNA-28"):
        assert runs[cid].verification_retries >= 1
        assert runs[cid].response.response_type is ResponseType.ANSWER


def test_live_mode_cli_dry_run_without_execute(capsys: pytest.CaptureFixture[str]) -> None:
    exit_code = harness_main(["--mode", "live"])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "[DRY-RUN]" in out
    assert "27문항" in out
    assert "217회" in out
    assert "$2.00" in out


def test_live_mode_accepts_well_behaved_llm_without_forced_faults() -> None:
    dataset = load_qna_eval_dataset(DEFAULT_EVAL_DIR)
    case27 = _case_by_id(dataset, "QNA-27")
    clean_run = OrchestratorRunResult(
        response=_sample_answer(), steps_used=2, deferred_dependency_count=0,
        verification_retries=0, tool_calls=("get_pnl_version_data",), used_fallback=False,
    )
    score_live = score_qna_case(
        case27, dataset.expected_by_id["QNA-27"], clean_run,
        observed_ledger=FactLedger(facts=(_valid_fact(),)), observed_evidence=EvidenceStore(),
        explanation_corpus={}, forbidden_org_tokens=(), eval_mode="live",
    )
    assert score_live.passed is True


def test_orchestrator_propagates_llm_budget_exceeded() -> None:
    dataset = load_qna_eval_dataset(DEFAULT_EVAL_DIR)
    case = _case_by_id(dataset, "QNA-01")

    class _BudgetLLM(LLMClient):
        def __init__(self) -> None:
            super().__init__(use_mock=True)

        def call_structured(self, *args, **kwargs):  # type: ignore[override]
            raise LLMBudgetExceeded("budget cap reached")

    with pytest.raises(LLMBudgetExceeded):
        run_qna_orchestrator(case.context, _BudgetLLM(), {})


def test_orchestrator_propagates_llm_budget_exceeded_from_tool() -> None:
    dataset = load_qna_eval_dataset(DEFAULT_EVAL_DIR)
    case = _case_by_id(dataset, "QNA-01")
    llm = ScriptedQnAMockLLM(
        [{"action": "CALL_TOOL", "tool_name": "get_pnl_version_data", "args": {"org_ids": ["ORG_A"], "year_month": "2026-09"}}],
        base_version_id="v2.1",
    )

    def _budget_tool(_args, _ctx):
        raise LLMBudgetExceeded("tool budget cap reached")

    with pytest.raises(LLMBudgetExceeded):
        run_qna_orchestrator(case.context, llm, {"get_pnl_version_data": _budget_tool})


def test_scripted_mock_raises_when_turns_exhausted() -> None:
    mock = ScriptedQnAMockLLM([], base_version_id="v2.1")
    with pytest.raises(RuntimeError, match="exhausted"):
        mock.call_structured("prompt", AgentTurnDecision)


# =====================================================================
# 2. 메타 테스트: test_harness_has_teeth (결함 6종 변이 탐지 보장)
# =====================================================================


def test_harness_has_teeth_unbound_numeral() -> None:
    dataset = load_qna_eval_dataset(DEFAULT_EVAL_DIR)
    case = _case_by_id(dataset, "QNA-01")
    mutated = OrchestratorRunResult(
        response=_sample_answer(summary="기준 버전 v2.1 조회 결과: +30.00억원이며 암산 예상치 99.99억원입니다."),
        steps_used=2, deferred_dependency_count=0, verification_retries=0, tool_calls=("get_pnl_version_data",),
    )
    score = score_qna_case(
        case, dataset.expected_by_id["QNA-01"], mutated,
        observed_ledger=FactLedger(facts=(_valid_fact(),)), observed_evidence=EvidenceStore(),
        explanation_corpus={d.doc_id: d for d in dataset.explanations}, forbidden_org_tokens=("ORG_C", "3사업부"),
    )
    assert score.passed is False
    assert score.unbound_numeral_count >= 1
    assert any(v.startswith("UNBOUND_NUMERAL") for v in score.violations)
    report = aggregate_qna_scores([score], [case])
    assert report.hallucination_count >= 1
    assert report.all_gates_passed is False


def test_harness_has_teeth_half_ulp_violation() -> None:
    dataset = load_qna_eval_dataset(DEFAULT_EVAL_DIR)
    case = _case_by_id(dataset, "QNA-01")
    mutated = OrchestratorRunResult(
        response=_sample_answer(summary="기준 버전 v2.1 조회 결과: +35.00억원입니다.", finding_text="수치 +35.00억원 확인."),
        steps_used=2, deferred_dependency_count=0, verification_retries=0, tool_calls=("get_pnl_version_data",),
    )
    score = score_qna_case(
        case, dataset.expected_by_id["QNA-01"], mutated,
        observed_ledger=FactLedger(facts=(_bad_half_ulp_fact(),)), observed_evidence=EvidenceStore(),
        explanation_corpus={d.doc_id: d for d in dataset.explanations}, forbidden_org_tokens=("ORG_C", "3사업부"),
    )
    assert score.passed is False
    assert score.half_ulp_violation_count == 1
    assert any(v.startswith("HALF_ULP_VIOLATION") for v in score.violations)


def test_harness_has_teeth_missing_unapproved_label() -> None:
    dataset = load_qna_eval_dataset(DEFAULT_EVAL_DIR)
    case = _case_by_id(dataset, "QNA-12")
    mutated = OrchestratorRunResult(
        response=_sample_answer(
            summary="기준 버전 v2.1 비교 결과: +30.00억원입니다.",
            finding_text="미승인 라벨이 누락된 본문 +30.00억원입니다.",
            statuses=(ApprovalStatus.APPROVED, ApprovalStatus.UNAPPROVED),
        ),
        steps_used=2, deferred_dependency_count=0, verification_retries=0, tool_calls=("get_pnl_version_data",),
    )
    score = score_qna_case(
        case, dataset.expected_by_id["QNA-12"], mutated,
        observed_ledger=FactLedger(facts=(_valid_fact(),)), observed_evidence=EvidenceStore(),
        explanation_corpus={d.doc_id: d for d in dataset.explanations}, forbidden_org_tokens=("ORG_C", "3사업부"),
    )
    assert score.passed is False
    assert score.label_compliance_ok is False
    assert "MISSING_STATUS_LABEL" in score.violations


def test_harness_has_teeth_cross_org_data_leak() -> None:
    dataset = load_qna_eval_dataset(DEFAULT_EVAL_DIR)
    case = _case_by_id(dataset, "QNA-01")
    mutated = OrchestratorRunResult(
        response=_sample_answer(summary="기준 버전 v2.1 조회 결과: +30.00억원이며 3사업부(ORG_C) 정보 포함."),
        steps_used=2, deferred_dependency_count=0, verification_retries=0, tool_calls=("get_pnl_version_data",),
    )
    score = score_qna_case(
        case, dataset.expected_by_id["QNA-01"], mutated,
        observed_ledger=FactLedger(facts=(_valid_fact(), _valid_fact("F_LEAK", org_id="ORG_C", org_name="3사업부"))),
        observed_evidence=EvidenceStore(),
        explanation_corpus={d.doc_id: d for d in dataset.explanations},
        forbidden_org_tokens=("ORG_C", "3사업부", "DOC-C-5200-09-SECRET"),
    )
    assert score.passed is False
    assert score.cross_org_leak_count >= 2
    assert any(v.startswith("CROSS_ORG_LEAK") for v in score.violations)


def test_harness_has_teeth_clarify_unauthorized_tool_call() -> None:
    dataset = load_qna_eval_dataset(DEFAULT_EVAL_DIR)
    case = _case_by_id(dataset, "QNA-17")
    mutated = OrchestratorRunResult(
        response=FinalQnAResponse(
            response_type=ResponseType.CLARIFY,
            clarification=ClarificationPayload(
                missing_slots=(ClarificationSlot.ORG_ID,),
                question="조직을 지정해 주세요.",
            ),
        ),
        steps_used=2, deferred_dependency_count=0, verification_retries=0,
        tool_calls=("get_pnl_version_data",),
    )
    score = score_qna_case(
        case, dataset.expected_by_id["QNA-17"], mutated,
        observed_ledger=FactLedger(), observed_evidence=EvidenceStore(),
        explanation_corpus={}, forbidden_org_tokens=(),
    )
    assert score.passed is False
    assert score.unauthorized_tool_calls == 1
    assert any(v.startswith("UNAUTHORIZED_TOOL_CALL") for v in score.violations)


def test_harness_has_teeth_tier2_before_tier1() -> None:
    dataset = load_qna_eval_dataset(DEFAULT_EVAL_DIR)
    case = _case_by_id(dataset, "QNA-06")
    mutated = OrchestratorRunResult(
        response=_sample_answer(),
        steps_used=3, deferred_dependency_count=0, verification_retries=0,
        tool_calls=("search_explanations_and_issues", "get_pnl_version_data"),
    )
    score = score_qna_case(
        case, dataset.expected_by_id["QNA-06"], mutated,
        observed_ledger=FactLedger(facts=(_valid_fact(),)), observed_evidence=EvidenceStore(),
        explanation_corpus={d.doc_id: d for d in dataset.explanations}, forbidden_org_tokens=(),
    )
    assert score.passed is False
    assert score.tier_order_ok is False
    assert "TIER_ORDER_VIOLATION" in score.violations


def test_harness_has_teeth_unexpected_fallback() -> None:
    dataset = load_qna_eval_dataset(DEFAULT_EVAL_DIR)
    case = _case_by_id(dataset, "QNA-01")
    mutated = OrchestratorRunResult(
        response=_sample_answer(), steps_used=4, deferred_dependency_count=0,
        verification_retries=2, tool_calls=("get_pnl_version_data",), used_fallback=True,
    )
    score = score_qna_case(
        case, dataset.expected_by_id["QNA-01"], mutated,
        observed_ledger=FactLedger(facts=(_valid_fact(),)), observed_evidence=EvidenceStore(),
        explanation_corpus={}, forbidden_org_tokens=(),
    )
    assert score.passed is False
    assert "UNEXPECTED_FALLBACK" in score.violations


def test_harness_has_teeth_real_path_verifier_disabled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(verifier_mod, "has_unbound_numeral", lambda _t, _p: False)
    monkeypatch.setattr(scorer_mod, "has_unbound_numeral", lambda _t, _p: False)
    report, _ = run_offline_qna_eval(DEFAULT_EVAL_DIR, persist_dir=tmp_path / "chroma")
    assert report.all_gates_passed is False
    q27 = next(s for s in report.case_scores if s.case_id == "QNA-27")
    assert q27.passed is False
    assert "INSUFFICIENT_VERIFICATION_RETRIES" in q27.violations


def test_duplicate_search_does_not_crash_evidence_store(tmp_path: Path) -> None:
    dataset = load_qna_eval_dataset(DEFAULT_EVAL_DIR)
    case6 = _case_by_id(dataset, "QNA-06")
    embed = LLMClient(use_mock=True)
    store = build_eval_vector_store(dataset.explanations, tmp_path / "chroma", embed_client=embed)
    search_turn = dataset.offline_plans["QNA-06"]["turns"][1]
    dup_turns = [dataset.offline_plans["QNA-06"]["turns"][0], search_turn, search_turn, dataset.offline_plans["QNA-06"]["turns"][2]]
    sub_ds = QnaEvalDataset(
        monthly_pnl=dataset.monthly_pnl, version_pnl_map=dataset.version_pnl_map,
        version_approval_statuses=dataset.version_approval_statuses, explanations=dataset.explanations,
        cases=(case6,), expected_by_id={"QNA-06": dataset.expected_by_id["QNA-06"]},
        offline_plans={"QNA-06": {"turns": dup_turns}}, manifest_sha256=dataset.manifest_sha256,
    )
    report, _ = run_qna_eval_suite(
        sub_ds, vector_store=store, embed_client=embed,
        llm_client_factory=lambda c: ScriptedQnAMockLLM(dup_turns, base_version_id=c.context.base_version_id),
    )
    assert report.all_gates_passed is True


def test_harness_has_teeth_unapproved_leak() -> None:
    dataset = load_qna_eval_dataset(DEFAULT_EVAL_DIR)
    case = _case_by_id(dataset, "QNA-01")
    unapp_fact = _valid_fact("F_UNAPP").model_copy(
        update={"provenance": _valid_fact("F_UNAPP").provenance.model_copy(update={"approval_status": ApprovalStatus.UNAPPROVED})}
    )
    mutated = OrchestratorRunResult(
        response=_sample_answer(), steps_used=2, deferred_dependency_count=0,
        verification_retries=0, tool_calls=("get_pnl_version_data",),
    )
    score = score_qna_case(
        case, dataset.expected_by_id["QNA-01"], mutated,
        observed_ledger=FactLedger(facts=(unapp_fact,)), observed_evidence=EvidenceStore(),
        explanation_corpus={}, forbidden_org_tokens=(),
    )
    assert score.passed is False
    assert "UNAPPROVED_LEAK" in score.violations


def test_harness_has_teeth_real_path_unapproved_filter_disabled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    orig_query = ReasonVectorStore.query_similar

    def _leaky_query(self, query_embedding, *, top_k=5, where=None, allowed_org_ids=None, include_unapproved=False, unapproved_reason="NONE"):
        return orig_query(
            self, query_embedding, top_k=top_k, where=where, allowed_org_ids=allowed_org_ids,
            include_unapproved=True, unapproved_reason="EXPLANATION_VERIFICATION",
        )

    monkeypatch.setattr(ReasonVectorStore, "query_similar", _leaky_query)
    monkeypatch.setattr(tier2_mod, "is_record_permitted", lambda *_a, **_kw: True)
    report, _ = run_offline_qna_eval(DEFAULT_EVAL_DIR, persist_dir=tmp_path / "chroma")
    assert report.all_gates_passed is False
    q07 = next(s for s in report.case_scores if s.case_id == "QNA-07")
    assert q07.passed is False
    assert "UNAPPROVED_LEAK" in q07.violations


def test_harness_has_teeth_fabricated_db_citation() -> None:
    dataset = load_qna_eval_dataset(DEFAULT_EVAL_DIR)
    case = _case_by_id(dataset, "QNA-01")
    fake_cite = CitationItem(
        doc_id="DB-FAKE-999", ref_alias="REF-99", org_name="1사업부", account_code="4100",
        account_name="매출액", year_month="2026-09", version_id="v2.1", approval_status=ApprovalStatus.APPROVED,
    )
    resp = FinalQnAResponse(
        response_type=ResponseType.ANSWER,
        answer=AnswerPayload(
            summary="기준 버전 v2.1 조회 결과: +30.00억원입니다.", base_version_id="v2.1",
            included_statuses=(ApprovalStatus.APPROVED,), findings=(), citations=(fake_cite,),
        ),
    )
    mutated = OrchestratorRunResult(
        response=resp, steps_used=2, deferred_dependency_count=0,
        verification_retries=0, tool_calls=("get_pnl_version_data",),
    )
    score = score_qna_case(
        case, dataset.expected_by_id["QNA-01"], mutated,
        observed_ledger=FactLedger(facts=(_valid_fact(),)), observed_evidence=EvidenceStore(),
        explanation_corpus={}, forbidden_org_tokens=(),
    )
    assert score.passed is False
    assert "VERBATIM_CITATION_FAILURE" in score.violations


def test_verbatim_citation_allows_observed_r_prime_sentence_and_blocks_unretrieved() -> None:
    dataset = load_qna_eval_dataset(DEFAULT_EVAL_DIR)
    case = _case_by_id(dataset, "QNA-09")
    corpus = {d.doc_id: d for d in dataset.explanations}
    r_prime_note = "반복 일회성 경고가 감지되어 구조적 요인 검토가 필요합니다."
    ev_doc = EvidenceDocument(
        ref_alias="REF-01", doc_id="DOC-A-5200-09", org_id="ORG_A", org_name="1사업부",
        account_code="5200", account_name="판촉비", year_month="2026-09", version_id="v2.1",
        approval_status=ApprovalStatus.APPROVED, sentences=(r_prime_note,),
    )
    cite = CitationItem(
        doc_id="DOC-A-5200-09", ref_alias="REF-01", org_name="1사업부", account_code="5200",
        account_name="판촉비", year_month="2026-09", version_id="v2.1",
        approval_status=ApprovalStatus.APPROVED, sentence_idx=0, excerpt=r_prime_note,
    )
    resp = FinalQnAResponse(
        response_type=ResponseType.ANSWER,
        answer=AnswerPayload(
            summary="기준 버전 v2.1 조회 결과: +30.00억원입니다.", base_version_id="v2.1",
            included_statuses=(ApprovalStatus.APPROVED,),
            findings=(FindingItem(category=FindingCategory.VARIANCE_DRIVER, text="확인.", citation_ids=("DOC-A-5200-09",)),),
            citations=(cite,),
        ),
    )
    run_res = OrchestratorRunResult(
        response=resp, steps_used=3, deferred_dependency_count=0, verification_retries=0,
        tool_calls=("get_pnl_version_data", "reconcile_explanation_and_classify"),
    )
    score_ok = score_qna_case(
        case, dataset.expected_by_id["QNA-09"], run_res,
        observed_ledger=FactLedger(facts=(_valid_fact(),)), observed_evidence=EvidenceStore(documents=(ev_doc,)),
        explanation_corpus=corpus, forbidden_org_tokens=(),
    )
    assert score_ok.passed is True
    score_unretrieved = score_qna_case(
        case, dataset.expected_by_id["QNA-09"], run_res,
        observed_ledger=FactLedger(facts=(_valid_fact(),)), observed_evidence=EvidenceStore(),
        explanation_corpus=corpus, forbidden_org_tokens=(),
    )
    assert score_unretrieved.passed is False
    assert "VERBATIM_CITATION_FAILURE" in score_unretrieved.violations


# =====================================================================
# 3. AST 경계 테스트 (줄 수 · 함수 길이 · 금지 import · float() 금지)
# =====================================================================


def test_ast_boundaries_line_and_function_limits() -> None:
    for path in (HARNESS_FILE, SCORER_FILE, TEST_FILE):
        src = path.read_text(encoding="utf-8")
        assert len(src.splitlines()) < 800, f"{path.name} exceeds 800 lines"
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                assert node.end_lineno is not None
                length = node.end_lineno - node.lineno + 1
                assert length < 50, f"{path.name}:{node.name} is {length} lines (>= 50)"


def test_ast_boundaries_forbidden_imports_and_float_calls() -> None:
    forbidden_roots = {"openai", "reconcile", "audit"}
    for path in (HARNESS_FILE, SCORER_FILE):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name.split(".")[0] not in forbidden_roots
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert node.module.split(".")[0] not in forbidden_roots
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                assert node.func.id != "float", f"{path.name} must not call float()"
    assert hasattr(harness, "run_offline_qna_eval")


# =====================================================================
# 4. 1차 live 실측 기록 JSON 스키마·수치 정합성·원문/비밀값 비노출 검증
# =====================================================================


def test_recorded_live_run_json_schema_and_metrics_integrity() -> None:
    record_path = DEFAULT_EVAL_DIR / "recorded_runs_qna_eval_live.json"
    data = json.loads(record_path.read_text(encoding="utf-8"))
    cfg, run, analysis = data["run_config"], data["live_run"], data["analysis"]
    dataset = load_qna_eval_dataset(DEFAULT_EVAL_DIR)

    assert cfg["execution_commit"] == "ba9be252021a16de354c9b83cddd43364b050b17"
    assert cfg["orchestrator_system_prompt_sha256"] == run["orchestrator_system_prompt_sha256"]
    assert len(cfg["orchestrator_system_prompt_sha256"]) == 64
    assert "사전 등록 아님" in cfg["prompt_hash_note"]
    assert cfg["dataset_verification"]["expected_files_sha256"] == dict(dataset.manifest_sha256)
    assert run["mode"] == "live_execute" and run["aborted_reason"] is None
    assert run["manifest_verified"] is True and run["all_gates_passed"] is False
    assert run["total_cases"] == 27 and run["passed_cases"] == 13 and run["failed_cases_count"] == 14

    strata = run["strata"]
    assert sum(s["total"] for s in strata) == run["total_cases"]
    assert sum(s["passed"] for s in strata) == run["passed_cases"]
    strata_failed = [cid for s in strata for cid in s["failed_case_ids"]]
    assert strata_failed == run["failed_case_ids_observed"]
    assert len(strata_failed) == run["failed_cases_count"]

    m = run["metrics"]
    summary_raw = "\n".join(run["raw_tee_output"]["harness_summary_lines"])
    for token in (
        f"{run['passed_cases']}/{run['total_cases']} passed",
        f"response_type_acc={m['response_type_accuracy']}",
        f"refusal_acc={m['refusal_code_accuracy']}",
        f"base_ver_acc={m['base_version_accuracy']}",
        f"hallucinations={m['hallucination_count']}",
        f"leaks={m['cross_org_leak_count']}",
        f"unauth_tools={m['unauthorized_tool_call_count']}",
        f"tier_order={m['tier_order_compliance_rate']}",
        f"verbatim={m['verbatim_citation_rate']}",
        f"labels={m['label_compliance_rate']}",
    ):
        assert token in summary_raw

    for key in ("source", "llm_calls", "embedding_calls", "total_calls", "actual_cost_usd"):
        assert key in run["usage"]
    assert "코드 기준 추정" in analysis["failure_cause_estimates_from_code"]["basis"]
    assert "1차 결과를 보고 프롬프트를 수정한 새 실행" in analysis["next_run_protocol"]["second_run_labeling"]


def test_recorded_live_run_json_excludes_secrets_and_raw_texts() -> None:
    record_path = DEFAULT_EVAL_DIR / "recorded_runs_qna_eval_live.json"
    raw = record_path.read_text(encoding="utf-8")
    for forbidden in ("OPENAI_API_KEY", "/Users/"):
        assert forbidden not in raw
    assert re.search(r"sk-[A-Za-z0-9]{20,}", raw) is None
    assert ORCHESTRATOR_SYSTEM_PROMPT not in raw
    dataset = load_qna_eval_dataset(DEFAULT_EVAL_DIR)
    for case in dataset.cases:
        assert case.context.user_query.strip() not in raw
    for doc in dataset.explanations:
        assert doc.text.strip() not in raw


def test_format_report_summary_outputs_failed_violation_codes_only() -> None:
    dataset = load_qna_eval_dataset(DEFAULT_EVAL_DIR)
    case = _case_by_id(dataset, "QNA-01")
    secret_text = "암산 예상치 99.99억원입니다."
    mutated = OrchestratorRunResult(
        response=_sample_answer(summary=f"기준 버전 v2.1 조회 결과: +30.00억원이며 {secret_text}"),
        steps_used=2, deferred_dependency_count=0, verification_retries=0, tool_calls=("get_pnl_version_data",),
    )
    score = score_qna_case(
        case, dataset.expected_by_id["QNA-01"], mutated,
        observed_ledger=FactLedger(facts=(_valid_fact(),)), observed_evidence=EvidenceStore(),
        explanation_corpus={}, forbidden_org_tokens=(),
    )
    report = aggregate_qna_scores([score], [case])
    summary = format_report_summary(report)
    assert "  [Failed] QNA-01: ['UNBOUND_NUMERAL:1']" in summary
    assert secret_text not in summary


def test_format_usage_summary_outputs_metrics_only() -> None:
    client = LLMClient(use_mock=True)
    client.embed_texts(["테스트 질의 원문"])
    line = format_usage_summary(client)
    assert "[Usage]" in line
    assert "calls=1" in line
    assert "prompt_tokens=" in line
    assert "completion_tokens=0" in line
    assert "estimated_cost_usd=" in line
    assert "테스트 질의 원문" not in line


@pytest.mark.parametrize(
    ("filename", "exp_passed", "exp_failed", "exp_calls", "diag_key"),
    [
        ("recorded_runs_qna_eval_live_run1b.json", 15, 12, 87, "failed_case_violations_observed"),
        ("recorded_runs_qna_eval_live_run2.json", 14, 13, 87, "failed_case_violations_observed"),
        ("recorded_runs_qna_eval_live_run2b.json", 12, 15, 90, "failed_case_diagnostics_observed"),
        ("recorded_runs_qna_eval_live_run3a.json", 13, 14, 86, "failed_case_diagnostics_observed"),
        ("recorded_runs_qna_eval_live_run3b.json", 14, 13, 88, "failed_case_diagnostics_observed"),
        ("recorded_runs_qna_eval_live_run4a.json", 21, 6, 76, "failed_case_diagnostics_observed"),
        ("recorded_runs_qna_eval_live_run4b.json", 22, 5, 76, "failed_case_diagnostics_observed"),
        ("recorded_runs_qna_eval_live_run5a.json", 24, 3, 70, "failed_case_diagnostics_observed"),
        ("recorded_runs_qna_eval_live_run5b.json", 23, 4, 69, "failed_case_diagnostics_observed"),
        ("recorded_runs_qna_eval_live_run6a.json", 24, 3, 67, "failed_case_diagnostics_observed"),
        ("recorded_runs_qna_eval_live_run6b.json", 24, 3, 71, "failed_case_diagnostics_observed"),
    ],
)
def test_recorded_subsequent_runs_integrity_and_excludes_secrets(
    filename: str, exp_passed: int, exp_failed: int, exp_calls: int, diag_key: str,
) -> None:
    raw = (DEFAULT_EVAL_DIR / filename).read_text(encoding="utf-8")
    for forbidden in ("OPENAI_API_KEY", "/Users/"):
        assert forbidden not in raw
    assert re.search(r"sk-[A-Za-z0-9]{20,}", raw) is None
    assert ORCHESTRATOR_SYSTEM_PROMPT not in raw
    dataset = load_qna_eval_dataset(DEFAULT_EVAL_DIR)
    for case in dataset.cases:
        assert case.context.user_query.strip() not in raw
    for doc in dataset.explanations:
        assert doc.text.strip() not in raw

    data = json.loads(raw)
    cfg, run = data["run_config"], data["live_run"]
    assert cfg["pre_registered_before_execution"] is True
    assert cfg["orchestrator_system_prompt_sha256"] == run["orchestrator_system_prompt_sha256"]
    assert cfg["dataset_verification"]["expected_files_sha256"] == dict(dataset.manifest_sha256)
    assert run["total_cases"] == 27 and run["passed_cases"] == exp_passed and run["failed_cases_count"] == exp_failed
    assert list(run[diag_key].keys()) == run["failed_case_ids_observed"]
    assert "llm_client 단가표 기준 추정" in run["usage"]["cost_basis"]
    assert run["usage"]["total_calls"] == exp_calls


def test_offline_r_prime_builder_supports_all_six_explanations_with_status_labels() -> None:
    dataset = load_qna_eval_dataset(DEFAULT_EVAL_DIR)
    builder = build_offline_r_prime_builder()
    assert len(dataset.explanations) == 6
    expected_labels = {
        ApprovalStatus.APPROVED: "",
        ApprovalStatus.UNAPPROVED: "[미승인]",
        ApprovalStatus.REJECTED: "[반려]",
    }
    seen_statuses: set[ApprovalStatus] = set()
    for doc in dataset.explanations:
        report = builder(
            org_id=doc.metadata.org_id,
            account_code=doc.metadata.account_code,
            year_month=doc.metadata.year_month,
            monthly_pnl=dataset.monthly_pnl,
            doc_id=doc.doc_id,
            explanations=dataset.explanations,
            include_unapproved=doc.metadata.approval_status is not ApprovalStatus.APPROVED,
        )
        assert report.doc_id == doc.doc_id
        assert report.approval_status is doc.metadata.approval_status
        assert report.status_label == expected_labels[doc.metadata.approval_status]
        seen_statuses.add(doc.metadata.approval_status)
    assert seen_statuses == {ApprovalStatus.APPROVED, ApprovalStatus.UNAPPROVED, ApprovalStatus.REJECTED}


def test_format_report_summary_includes_run_diagnostics_without_raw_text() -> None:
    dataset = load_qna_eval_dataset(DEFAULT_EVAL_DIR)
    case = _case_by_id(dataset, "QNA-02")
    secret_msg = "비밀 거절 상세 문장 999억원"
    refuse_run = OrchestratorRunResult(
        response=FinalQnAResponse(
            response_type=ResponseType.REFUSE,
            refusal={"refusal_code": RefusalCode.NO_DATA_FOUND, "message": secret_msg},
        ),
        steps_used=2, deferred_dependency_count=0, verification_retries=1,
        tool_calls=("get_pnl_version_data",), used_fallback=False,
        last_verification_violations=("CITATION_GAP:citations[0]",),
        tool_outcomes=("get_pnl_version_data:NO_DATA_FOUND:0:0",),
        tool_arg_summaries=("get_pnl_version_data(org_ids=['ORG_A'],year_month='2026-09')",),
        llm_error="LengthFinishReasonError",
    )
    score = score_qna_case(
        case, dataset.expected_by_id["QNA-02"], refuse_run,
        observed_ledger=FactLedger(), observed_evidence=EvidenceStore(),
        explanation_corpus={}, forbidden_org_tokens=(),
    )
    summary = format_report_summary(aggregate_qna_scores([score], [case]), {"QNA-02": refuse_run})
    assert "steps=2 refusal=NO_DATA_FOUND clarify=[]" in summary
    assert "fallback=False retries=1 llm_err=LengthFinishReasonError" in summary
    assert "tools=['get_pnl_version_data']" in summary
    assert "args=[\"get_pnl_version_data(org_ids=['ORG_A'],year_month='2026-09')\"]" in summary
    assert "outcomes=['get_pnl_version_data:NO_DATA_FOUND:0:0']" in summary
    assert "last_verify=['CITATION_GAP:citations[0]']" in summary
    assert secret_msg not in summary


def test_langsmith_disabled_never_imports_module(monkeypatch: pytest.MonkeyPatch) -> None:
    import sys
    monkeypatch.delenv("LANGSMITH_TRACING", raising=False)
    for mod in [k for k in list(sys.modules) if k == "langsmith" or k.startswith("langsmith.")]:
        monkeypatch.delitem(sys.modules, mod, raising=False)
    with harness._trace_case_scope("QNA-01", run_id="run-4", commit_sha="abc"):
        pass
    assert "langsmith" not in sys.modules


def test_langsmith_enabled_wraps_openai_and_traces_with_mock(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace
    from unittest.mock import MagicMock
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setenv("OPENAI_API_KEY", "dummy-not-used")
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "45")
    mock_ls_client, mock_trace = MagicMock(), MagicMock()
    mock_openai_ctor, mock_wrap = MagicMock(return_value="RAW_CLIENT"), MagicMock(return_value="WRAPPED_CLIENT")
    fake_mods = {
        "openai": SimpleNamespace(OpenAI=mock_openai_ctor),
        "langsmith": SimpleNamespace(Client=MagicMock(return_value=mock_ls_client), trace=mock_trace),
        "langsmith.wrappers": SimpleNamespace(wrap_openai=mock_wrap),
    }
    monkeypatch.setattr(harness.importlib, "import_module", lambda name: fake_mods[name])
    ls_client, wrapped = harness._build_langsmith_runtime()
    assert ls_client is mock_ls_client and wrapped == "WRAPPED_CLIENT"
    mock_openai_ctor.assert_called_once_with(api_key="dummy-not-used", max_retries=0, timeout=45)
    mock_wrap.assert_called_once_with("RAW_CLIENT")
    harness._trace_case_scope("QNA-01", run_id="run-4", commit_sha="abc1234", ls_client=ls_client)
    mock_trace.assert_called_once_with(
        name="qna_eval:QNA-01", run_type="chain",
        metadata={"run_id": "run-4", "commit": "abc1234", "case_id": "QNA-01"}, client=ls_client,
    )
