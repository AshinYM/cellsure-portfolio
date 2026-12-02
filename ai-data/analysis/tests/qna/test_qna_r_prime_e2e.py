"""4.6.6(CELL-191) × P2(CELL-207) QnA ↔ 실제 R' 빌더 E2E 연동 및 비겹침 시나리오 검증 테스트 (담당 A).

핵심 규칙:
- `build_qna_tools`의 기본 `_default_r_prime_builder` → 실제 `report_r_prime_builder.build_report_r_prime`
  → 실제 `reconcile_explanation`(F5) + `audit_explanation`(F6) + `run_qna_orchestrator` + `verify_and_render_answer`
  종단 경로를 100% 오프라인(`env -u OPENAI_API_KEY`, Mock LLM + 임시 Chroma)으로 검증한다.
- 파일 < 800줄, 전 함수 < 50줄, 무 `while`·무 `float()`·무 `openai`, B 소유·공동 파일 무수정, 미열람 확인 세트 미열람.
"""
from __future__ import annotations

import ast
from decimal import Decimal
import json
from pathlib import Path
import re
from typing import Any

import pytest
from pydantic import BaseModel

from contracts import (
    ApprovalStatus,
    ExplanationDoc,
    ImpactNature,
    MonthlyPnl,
    ReasonTag,
    ReconciliationStatus,
    TaggingResult,
)
from llm_client import LLMBudgetExceeded, LLMClient
from qna.orchestrator import (
    MASKED_TOKEN_RE,
    AgentTurnDecision,
    run_qna_orchestrator,
)
from qna.schemas import (
    FindingCategory,
    QnAAnswerDraft,
    QnACitationSelection,
    QnAFindingDraft,
    QnARequestContext,
    RefusalCode,
    ResponseType,
    ToolStatus,
)
from qna.tools import build_qna_tools
from qna.verifier import has_unbound_numeral, verify_fact_half_ulp
from report_r_prime_builder import build_report_r_prime
from vector_store import ReasonVectorStore

ANALYSIS_DIR = Path(__file__).resolve().parents[2]
E2E_DATA_DIR = ANALYSIS_DIR / "mock_data" / "p2_r_prime_e2e"
_FORBIDDEN_TERMS_RE = re.compile(r"\bKPI(?:s)?\b|매출\s*총이익", re.IGNORECASE | re.ASCII)
_PLACEHOLDER_LEAK_RE = re.compile(r"DOC_\d{2,}:AMT_\d{2,}")
_RAW_NUMBER_LEAK_RE = re.compile(r"(?<![\d.])\d+(?:\.\d+)?\s*억")
_MAX_NEAR_DUP_JACCARD = Decimal("0.35")
_UNIT_EMB = [1.0, 0.0, 0.0]
# #503 이후 R' 빌더 기본 경로(enable_logic_defects=True)의 결함 판정 LLM 호출에 돌려줄 "결함 없음" 응답
_NO_DEFECT_RESPONSE = {
    "evidence_quote": "",
    "is_tautology": False,
    "is_vague_cause": False,
    "reasoning": "구체적 운영 원인이 명시되어 정상입니다.",
}


def _load_e2e_dataset() -> tuple[list[MonthlyPnl], list[ExplanationDoc], list[dict[str, Any]]]:
    pnl_raw = json.loads((E2E_DATA_DIR / "monthly_pnl.json").read_text(encoding="utf-8"))
    exp_raw = json.loads((E2E_DATA_DIR / "explanations.json").read_text(encoding="utf-8"))
    scn_raw = json.loads((E2E_DATA_DIR / "scenarios.json").read_text(encoding="utf-8"))
    pnl_rows = [MonthlyPnl.model_validate(row) for row in pnl_raw]
    explanations = [ExplanationDoc.model_validate(doc) for doc in exp_raw]
    return pnl_rows, explanations, scn_raw


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _char_4grams(text: str) -> set[str]:
    compact = re.sub(r"\s+", "", text)
    if len(compact) < 4:
        return {compact} if compact else set()
    return {compact[i : i + 4] for i in range(len(compact) - 3)}


def _max_4gram_jaccard(text: str, corpus_grams: list[set[str]]) -> Decimal:
    target = _char_4grams(text)
    if not target:
        return Decimal("0")
    best = Decimal("0")
    for other in corpus_grams:
        if not other:
            continue
        union_size = len(target | other)
        if union_size == 0:
            continue
        score = Decimal(len(target & other)) / Decimal(union_size)
        if score > best:
            best = score
    return best


def _extract_json_texts(path: Path) -> set[str]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    found: set[str] = set()
    stack: list[Any] = [payload]
    steps = 0
    for _ in range(50_000):
        if not stack:
            break
        steps += 1
        cur = stack.pop()
        if isinstance(cur, dict):
            for key, val in cur.items():
                if key in {"text", "raw_text", "explanation", "document"} and isinstance(val, str):
                    found.add(_normalize_text(val))
                else:
                    stack.append(val)
        elif isinstance(cur, list):
            stack.extend(cur)
    assert steps < 50_000
    return found


def _collect_existing_corpus_texts() -> set[str]:
    """기존 평가·확인 세트 코퍼스 문장을 수집한다(비열람 F5 확인 세트는 절대 열람 금지)."""
    corpus_paths = [
        ANALYSIS_DIR / "mock_data" / "explanations.json",
        ANALYSIS_DIR / "mock_data" / "history_13m" / "explanations.json",
        ANALYSIS_DIR / "mock_data" / "p1_eval" / "explanations.json",
        ANALYSIS_DIR / "mock_data" / "p1_eval_holdout" / "explanations.json",
        ANALYSIS_DIR / "mock_data" / "p2_f5_eval" / "cases.json",
        ANALYSIS_DIR / "mock_data" / "p2_f6_eval" / "cases.json",
        ANALYSIS_DIR / "mock_data" / "p2_f6_eval_holdout" / "cases.json",
        ANALYSIS_DIR / "mock_data" / "p2_f6_eval_holdout" / "history_explanations.json",
        ANALYSIS_DIR / "mock_data" / "p2_defect_eval_holdout" / "cases.json",
    ]
    texts: set[str] = set()
    for path in corpus_paths:
        assert path.exists(), f"코퍼스 파일 누락: {path.relative_to(ANALYSIS_DIR)}"
        extracted = _extract_json_texts(path)
        assert len(extracted) >= 1, f"코퍼스 문장 수집 0건: {path.relative_to(ANALYSIS_DIR)}"
        texts.update(extracted)
    text_sources = [
        ANALYSIS_DIR / "docs" / "research" / "03_p2_reconciliation_rag_audit.md",
        ANALYSIS_DIR / "reconcile" / "labeling.py",
        ANALYSIS_DIR / "reconcile" / "defect_detector.py",
    ]
    for src in text_sources:
        assert src.exists(), f"문서/프롬프트 소스 누락: {src.relative_to(ANALYSIS_DIR)}"
        quoted_texts = {
            _normalize_text(q)
            for line in src.read_text(encoding="utf-8").splitlines()
            for q in re.findall(r'"([^"]{8,})"', line)
        }
        assert len(quoted_texts) >= 1, f"인용 문장 수집 0건: {src.relative_to(ANALYSIS_DIR)}"
        texts.update(quoted_texts)
    return texts


def _make_mock_llm(responses: list[dict[str, Any]], *, max_calls: int = 10) -> LLMClient:
    queue = list(responses)

    def _handler(prompt: str, schema: type[BaseModel], system_prompt: str | None) -> BaseModel:
        # reconcile 내부 타입을 import하지 않으려고 이름으로 비교한다(패키지 경계 규칙)
        if schema.__name__ == "DefectJudgment":
            return schema.model_validate(_NO_DEFECT_RESPONSE)
        if not queue:
            raise AssertionError("예상보다 많은 LLM 호출이 발생했습니다")
        return schema.model_validate(queue.pop(0))

    return LLMClient(
        use_mock=True,
        mock_structured=_handler,
        mock_embedder=lambda texts: [_UNIT_EMB for _ in texts],
        max_calls=max_calls,
    )


def _seed_chroma_for_docs(
    tmp_path: Path,
    name: str,
    docs: list[ExplanationDoc],
) -> ReasonVectorStore:
    store = ReasonVectorStore(persist_dir=tmp_path / name)
    taggings = [
        TaggingResult(
            doc_id=doc.doc_id,
            evidence_quote=doc.text[:30],
            normalized_cause=f"{doc.metadata.org_name} {doc.metadata.account_code} 변동 사유",
            primary_tag=ReasonTag.IT_INFRA_COST,
            impact_nature=ImpactNature.ONE_OFF if "#일회성" in doc.metadata.tags else ImpactNature.TIMING,
            needs_followup=False,
        )
        for doc in docs
    ]
    store.upsert(docs, taggings, [_UNIT_EMB for _ in docs])
    return store


def _build_scenario_ctx(scenario: dict[str, Any]) -> QnARequestContext:
    include_unapp = bool(scenario["include_unapproved"])
    reason = scenario["unapproved_reason"]
    return QnARequestContext(
        user_query=f"{scenario['year_month']} {scenario['org_id']} {scenario['account_code']} 소명 검증해줘",
        allowed_org_ids=frozenset(scenario["allowed_org_ids"]),
        base_version_id="VER-202610-FINAL",
        requested_org_ids=(scenario["org_id"],),
        requested_year_months=(scenario["year_month"],),
        can_view_unapproved=bool(scenario.get("can_view_unapproved", include_unapp)),
        include_unapproved=include_unapp,
        include_unapproved_reason=None if reason == "NONE" else reason,
    )


def _make_orchestrator_llm(
    decisions: list[AgentTurnDecision],
    captured_prompts: list[str],
    *,
    max_calls: int = 10,
) -> LLMClient:
    queue = list(decisions)

    def _handler(prompt: str, schema: type[BaseModel], system_prompt: str | None) -> BaseModel:
        captured_prompts.append(prompt)
        if not queue:
            raise AssertionError("오케스트레이터 예상 호출 횟수를 초과했습니다")
        return queue.pop(0)

    return LLMClient(use_mock=True, mock_structured=_handler, max_calls=max_calls)


def _tool_decision(tool_name: str, args: dict[str, Any]) -> AgentTurnDecision:
    return AgentTurnDecision(
        action="CALL_TOOL",
        tool_name=tool_name,
        tool_args_json=json.dumps(args, ensure_ascii=False),
    )


# ---------- 1. 비겹침 E2E 데이터셋 무결성 · 계약 · 비중복 · 정규식 단위 검증 ----------


def test_raw_number_leak_regex_matches_amounts_and_ignores_ids() -> None:
    """확대된 원문 금액 누출 정규식은 억 단위 표기를 잡고 버전·인용 ID는 오탐하지 않는다."""
    for sample in ("+18.00억원", "14억", "11~13억 감소", "9억원 증가", "4 억"):
        assert _RAW_NUMBER_LEAK_RE.search(sample) is not None, f"금액 누출 미탐: {sample}"
    for safe in ("VER-202610-FINAL", "REF-02", "F_0005", "E2E-DOC-01", "2026-10"):
        assert _RAW_NUMBER_LEAK_RE.search(safe) is None, f"비금액 ID 오탐: {safe}"


def test_e2e_dataset_integrity_contracts_and_zero_overlap() -> None:
    """E2E 데이터셋의 정확 건수·스키마·금지 용어 부재·기존 코퍼스 0% 중복 및 4-gram 근접 중복 < 0.35를 검증한다."""
    pnl_rows, explanations, scenarios = _load_e2e_dataset()
    assert len(pnl_rows) == 56
    assert len(explanations) == 17
    assert len(scenarios) == 9

    doc_ids = [doc.doc_id for doc in explanations]
    assert len(set(doc_ids)) == len(doc_ids), "explanations.json에 중복 doc_id가 있습니다"
    doc_id_set = set(doc_ids)
    pnl_keys = {(r.org_id, r.account_code, r.year_month) for r in pnl_rows}
    for scn in scenarios:
        assert scn["doc_id"] in doc_id_set, f"시나리오 {scn['scenario_id']}의 doc_id 누락"
        assert (scn["org_id"], scn["account_code"], scn["year_month"]) in pnl_keys

    existing_texts = _collect_existing_corpus_texts()
    corpus_grams = [_char_4grams(t) for t in existing_texts]
    for doc in explanations:
        norm = _normalize_text(doc.text)
        assert norm not in existing_texts, f"기존 코퍼스와 중복 문장 발견: {doc.doc_id}"
        max_sim = _max_4gram_jaccard(norm, corpus_grams)
        assert max_sim < _MAX_NEAR_DUP_JACCARD, f"근접 중복 초과({doc.doc_id}): {max_sim:.4f}"
        assert not _FORBIDDEN_TERMS_RE.search(doc.text), f"금지 용어 포함: {doc.doc_id}"
        assert not _PLACEHOLDER_LEAK_RE.search(doc.text), f"내부 자리표시자 포함: {doc.doc_id}"

    readme_text = (E2E_DATA_DIR / "README.md").read_text(encoding="utf-8")
    assert "비겹침" in readme_text and "FR-M6-14" in readme_text and "E2E-09" in readme_text


# ---------- 2. 시나리오 9종: build_qna_tools 기본 빌더 ↔ 실제 build_report_r_prime 연동 ----------


@pytest.mark.parametrize(
    "scenario_id",
    ["E2E-01", "E2E-02", "E2E-03", "E2E-04", "E2E-05", "E2E-06", "E2E-07", "E2E-08", "E2E-09"],
)
def test_qna_reconcile_tool_runs_all_e2e_scenarios_with_real_r_prime_builder(
    scenario_id: str,
    tmp_path: Path,
) -> None:
    """r_prime_builder Mock 없이 전 시나리오가 실제 build_report_r_prime과 Half-ULP/마스킹을 통과한다."""
    pnl_rows, explanations, scenarios = _load_e2e_dataset()
    scn = next(s for s in scenarios if s["scenario_id"] == scenario_id)
    responses = [scn["labeling_mock_response"]] if scn["labeling_mock_response"] is not None else []
    llm = _make_mock_llm(responses)

    store: ReasonVectorStore | None = None
    if scn["use_chroma"]:
        subset = [
            d for d in explanations
            if d.metadata.org_id == scn["org_id"] and d.metadata.account_code == scn["account_code"]
        ]
        store = _seed_chroma_for_docs(tmp_path, f"chroma_{scenario_id}", subset)

    tools = build_qna_tools(monthly_pnl=pnl_rows, explanations=explanations, vector_store=store, llm_client=llm)
    res = tools["reconcile_explanation_and_classify"](
        {"org_id": scn["org_id"], "account_code": scn["account_code"], "year_month": scn["year_month"], "doc_id": scn["doc_id"]},
        _build_scenario_ctx(scn),
    )

    assert res.status is ToolStatus(scn["expected_tool_status"])
    assert llm.usage_summary().calls == scn["expected_llm_calls"]
    if res.status is not ToolStatus.OK:
        assert res.error_code == scn["expected_error_code"]
        return

    assert scn["expected_reconciliation_status"] in (res.message or "")
    assert scn["expected_audited_nature"] in (res.message or "")
    for fact in res.facts:
        assert verify_fact_half_ulp(fact) is None, f"Half-ULP 불일치: {fact.fact_id}"
        assert fact.provenance.approval_status is ApprovalStatus(scn["expected_approval_status"])
    assert len(res.evidence_docs) == 1 and len(res.masked_evidence) == 1
    assert res.evidence_docs[0].doc_id == scn["doc_id"]
    assert all(not has_unbound_numeral(s, MASKED_TOKEN_RE) for s in res.masked_evidence[0].masked_sentences)
    assert all(not _PLACEHOLDER_LEAK_RE.search(s) for s in res.evidence_docs[0].sentences)


def _assert_scenario_specific_invariants(scenario_id: str, report: Any) -> None:
    if scenario_id == "E2E-02":
        assert report.reconciliation.is_range_match is True
        assert report.reconciliation.unexplained_gap == 0
    elif scenario_id == "E2E-03":
        assert report.audit.evidence_doc_ids == ()
        assert "MISSING_RECOVERY_MONTH" not in report.detected_defects
        assert all("[이연 시점]" not in q for q in report.followup_questions)
    elif scenario_id == "E2E-07":
        assert report.reconciliation.sign_direction_conflict is True
        assert "임베딩 미제공으로 반복 일회성 대조 불가(수동 확인 필요)" in report.markdown
    elif scenario_id == "E2E-09":
        assert "MISSING_RECOVERY_MONTH" in report.detected_defects
        assert any("[이연 시점]" in q for q in report.followup_questions)


def test_real_r_prime_builder_direct_assertions_on_e2e_scenarios(tmp_path: Path) -> None:
    """E2E-01~07·09를 실제 build_report_r_prime으로 직접 검증해 상태·경고·재분류·결함·이연 질문 대비를 확인한다."""
    pnl_rows, explanations, scenarios = _load_e2e_dataset()
    for scn in scenarios:
        if scn["expected_tool_status"] != "OK":
            continue
        responses = [scn["labeling_mock_response"]] if scn["labeling_mock_response"] is not None else []
        store: ReasonVectorStore | None = None
        if scn["use_chroma"]:
            subset = [
                d for d in explanations
                if d.metadata.org_id == scn["org_id"] and d.metadata.account_code == scn["account_code"]
            ]
            store = _seed_chroma_for_docs(tmp_path, f"direct_{scn['scenario_id']}", subset)
        report = build_report_r_prime(
            org_id=scn["org_id"], account_code=scn["account_code"], year_month=scn["year_month"],
            monthly_pnl=pnl_rows, llm_client=_make_mock_llm(responses), doc_id=scn["doc_id"],
            explanations=explanations, vector_store=store,
            include_unapproved=scn["include_unapproved"], unapproved_reason=scn["unapproved_reason"],
        )
        assert report.doc_id == scn["doc_id"]
        assert report.reconciliation.status is ReconciliationStatus(scn["expected_reconciliation_status"])
        assert report.audit.audited_nature is ImpactNature(scn["expected_audited_nature"])
        assert report.audit.is_reclassified_to_structural is scn["expected_reclassified"]
        assert [c.value for c in report.audit.alert_codes] == scn["expected_alert_codes"]
        assert report.status_label == scn["expected_status_label"]
        assert list(report.detected_defects) == scn["expected_defects"]
        assert "FR-M6-14" in report.markdown
        assert not _PLACEHOLDER_LEAK_RE.search(report.markdown)
        _assert_scenario_specific_invariants(scn["scenario_id"], report)


def test_unapproved_and_rejected_scenarios_blocked_when_include_unapproved_is_false() -> None:
    """E2E-04(UNAPPROVED)·E2E-05(REJECTED)는 include_unapproved=False에서 NO_DATA_FOUND로 차단된다."""
    pnl_rows, explanations, scenarios = _load_e2e_dataset()
    for sid in ("E2E-04", "E2E-05"):
        scn = next(s for s in scenarios if s["scenario_id"] == sid)
        llm = _make_mock_llm([])
        tools = build_qna_tools(monthly_pnl=pnl_rows, explanations=explanations, llm_client=llm)
        ctx = QnARequestContext(
            user_query="2026-10 소명 검증해줘",
            allowed_org_ids=frozenset(scn["allowed_org_ids"]),
            base_version_id="VER-202610-FINAL",
            include_unapproved=False,
        )
        res = tools["reconcile_explanation_and_classify"](
            {"org_id": scn["org_id"], "account_code": scn["account_code"], "year_month": scn["year_month"], "doc_id": scn["doc_id"]},
            ctx,
        )
        assert res.status is ToolStatus.NO_DATA_FOUND
        assert llm.usage_summary().calls == 0


def test_same_cell_two_docs_resolve_distinctly_by_doc_id() -> None:
    """동일 셀(ORG_SECURITY/OPEX_IDC/2026-10)에 E2E-DOC-08·09 2건이 있어도 doc_id 지정 조회가 정확히 분리된다."""
    pnl_rows, explanations, scenarios = _load_e2e_dataset()
    scn9 = next(s for s in scenarios if s["scenario_id"] == "E2E-09")
    ctx_sec = _build_scenario_ctx(scn9)
    resp_one_off = {"items": [{
        "placeholder_id": "DOC_01:AMT_01", "structural_cue": "DOC_01:AMT_01",
        "direction": "INCREASE", "is_duplicate_or_subtotal": False,
        "parent_placeholder_id": None, "impact_nature": "일회성", "expected_reversal_month": None,
    }]}
    tools = build_qna_tools(
        monthly_pnl=pnl_rows, explanations=explanations,
        llm_client=_make_mock_llm([resp_one_off, scn9["labeling_mock_response"]]),
    )
    res8 = tools["reconcile_explanation_and_classify"](
        {"org_id": "ORG_SECURITY", "account_code": "OPEX_IDC", "year_month": "2026-10", "doc_id": "E2E-DOC-08"},
        ctx_sec,
    )
    res9 = tools["reconcile_explanation_and_classify"](
        {"org_id": "ORG_SECURITY", "account_code": "OPEX_IDC", "year_month": "2026-10", "doc_id": "E2E-DOC-09"},
        ctx_sec,
    )
    assert res8.status is ToolStatus.OK and res8.evidence_docs[0].doc_id == "E2E-DOC-08"
    assert res9.status is ToolStatus.OK and res9.evidence_docs[0].doc_id == "E2E-DOC-09"
    assert any("[이연 시점]" in s for s in res9.evidence_docs[0].sentences)
    assert all("[이연 시점]" not in s for s in res8.evidence_docs[0].sentences)


# ---------- 3. 풀 체인 오케스트레이터 E2E (orchestrator → tools → 실 R' → verifier) ----------


def test_full_chain_orchestrator_tier1_search_real_r_prime_merge_and_half_ulp(tmp_path: Path) -> None:
    """조기 Tier-2 차단 → Tier-1 → 검색 → 실 R' 동일 doc_id 병합 → Half-ULP 검증 통과 풀 체인."""
    pnl_rows, explanations, scenarios = _load_e2e_dataset()
    scn = next(s for s in scenarios if s["scenario_id"] == "E2E-01")
    subset = [d for d in explanations if d.metadata.org_id == "ORG_CLOUD" and d.metadata.account_code == "OPEX_IDC"]
    store = _seed_chroma_for_docs(tmp_path, "chroma_full_chain_a", subset)
    tool_llm = _make_mock_llm([scn["labeling_mock_response"]])
    tools = build_qna_tools(monthly_pnl=pnl_rows, explanations=explanations, vector_store=store, llm_client=tool_llm)

    draft = QnAAnswerDraft(
        evidence_notes=("클라우드사업부 데이터센터운영비 갭 및 반복 일회성 검증 완료",),
        summary_template="클라우드사업부 데이터센터운영비 대상 갭은 ⟨F_0005⟩이며 소명 인정 합계는 ⟨F_0006⟩입니다.",
        base_version_id="VER-202610-FINAL",
        findings=(QnAFindingDraft(category=FindingCategory.RECONCILIATION, template="미소명 잔액은 ⟨F_0007⟩이며 커버리지는 ⟨F_0008⟩입니다.", citation_refs=("REF-02",)),),
        citations=(QnACitationSelection(ref_alias="REF-02", sentence_idx=1),),
    )
    reconcile_args = {"org_id": "ORG_CLOUD", "account_code": "OPEX_IDC", "year_month": "2026-10", "doc_id": "E2E-DOC-01"}
    decisions = [
        _tool_decision("reconcile_explanation_and_classify", reconcile_args),
        _tool_decision("get_pnl_version_data", {"org_ids": ["ORG_CLOUD"], "year_month": "2026-10", "account_codes": ["OPEX_IDC"]}),
        _tool_decision("search_explanations_and_issues", {"query_text": "데이터센터", "org_ids": ["ORG_CLOUD"], "year_month_from": "2026-10", "year_month_to": "2026-10", "account_codes": ["OPEX_IDC"]}),
        _tool_decision("reconcile_explanation_and_classify", reconcile_args),
        AgentTurnDecision(action="FINAL_ANSWER", answer_draft=draft),
    ]
    captured_prompts: list[str] = []
    run = run_qna_orchestrator(_build_scenario_ctx(scn), _make_orchestrator_llm(decisions, captured_prompts), tools, max_steps=6)

    assert run.response.response_type is ResponseType.ANSWER and run.used_fallback is False
    assert run.deferred_dependency_count == 1
    assert run.tool_calls == ("get_pnl_version_data", "search_explanations_and_issues", "reconcile_explanation_and_classify")
    assert run.response.answer is not None
    assert "+18.00억원" in run.response.answer.summary and "+14.00억원" in run.response.answer.summary
    assert "+4.00억원" in run.response.answer.findings[0].text and "77.8%" in run.response.answer.findings[0].text
    assert run.response.answer.citations[0].doc_id == "E2E-DOC-01"
    assert "반복" in (run.response.answer.citations[0].excerpt or "")
    assert '"status": "OK", "tool": "search_explanations_and_issues"' in captured_prompts[-1]
    assert all(_RAW_NUMBER_LEAK_RE.search(p) is None for p in captured_prompts)
    assert tool_llm.usage_summary().calls == 3  # 임베딩 1 + 라벨링 1 + 결함 판정 1


def _e2e04_drafts() -> tuple[QnAAnswerDraft, QnAAnswerDraft]:
    draft_no_label = QnAAnswerDraft(
        evidence_notes=("커머스사업부 외부자문용역비 소명 검증",),
        summary_template="외부자문용역비 대상 갭은 ⟨F_0005⟩이고 소명 합계는 ⟨F_0006⟩입니다.",
        base_version_id="VER-202610-FINAL",
        findings=(QnAFindingDraft(category=FindingCategory.RECONCILIATION, template="미소명 잔액은 ⟨F_0007⟩입니다.", citation_refs=("REF-02",)),),
        citations=(QnACitationSelection(ref_alias="REF-02", sentence_idx=0),),
    )
    draft_with_label = QnAAnswerDraft(
        evidence_notes=("커머스사업부 외부자문용역비 미승인 소명 검증",),
        summary_template="[미승인] 외부자문용역비 대상 갭은 ⟨F_0005⟩이고 소명 합계는 ⟨F_0006⟩입니다.",
        base_version_id="VER-202610-FINAL",
        findings=(QnAFindingDraft(category=FindingCategory.RECONCILIATION, template="[미승인] 미소명 잔액은 ⟨F_0007⟩입니다.", citation_refs=("REF-02",)),),
        citations=(QnACitationSelection(ref_alias="REF-02", sentence_idx=0),),
    )
    return draft_no_label, draft_with_label


def test_full_chain_orchestrator_unapproved_label_enforcement_and_retry() -> None:
    """E2E-04(UNAPPROVED): 라벨 누락 초안은 [POLICY] [미승인] 라벨 누락으로 재시도하고 라벨 포함 초안은 0회 재시도로 통과한다."""
    pnl_rows, explanations, scenarios = _load_e2e_dataset()
    scn = next(s for s in scenarios if s["scenario_id"] == "E2E-04")
    draft_no_label, draft_with_label = _e2e04_drafts()
    step_tools = [
        _tool_decision("get_pnl_version_data", {"org_ids": ["ORG_COMMERCE"], "year_month": "2026-10", "account_codes": ["OPEX_CONS"]}),
        _tool_decision("reconcile_explanation_and_classify", {"org_id": "ORG_COMMERCE", "account_code": "OPEX_CONS", "year_month": "2026-10", "doc_id": "E2E-DOC-04"}),
    ]

    # 1) 라벨 누락 → [POLICY] [미승인] 라벨 누락 피드백 후 재시도 통과
    tools_retry = build_qna_tools(monthly_pnl=pnl_rows, explanations=explanations, llm_client=_make_mock_llm([scn["labeling_mock_response"]]))
    prompts_retry: list[str] = []
    run_retry = run_qna_orchestrator(
        _build_scenario_ctx(scn),
        _make_orchestrator_llm([*step_tools, AgentTurnDecision(action="FINAL_ANSWER", answer_draft=draft_no_label), AgentTurnDecision(action="FINAL_ANSWER", answer_draft=draft_with_label)], prompts_retry),
        tools_retry,
        max_steps=6,
    )
    assert run_retry.response.response_type is ResponseType.ANSWER
    assert run_retry.verification_retries == 1 and run_retry.used_fallback is False
    assert "VERIFICATION_FAILED" in prompts_retry[-1]
    assert "[POLICY]" in prompts_retry[-1] and "[미승인] 라벨 누락" in prompts_retry[-1]
    assert all(_RAW_NUMBER_LEAK_RE.search(p) is None for p in prompts_retry)

    # 2) 처음부터 라벨 포함 초안은 재시도 0회로 즉시 통과
    tools_ok = build_qna_tools(monthly_pnl=pnl_rows, explanations=explanations, llm_client=_make_mock_llm([scn["labeling_mock_response"]]))
    prompts_ok: list[str] = []
    run_ok = run_qna_orchestrator(
        _build_scenario_ctx(scn),
        _make_orchestrator_llm([*step_tools, AgentTurnDecision(action="FINAL_ANSWER", answer_draft=draft_with_label)], prompts_ok),
        tools_ok,
        max_steps=6,
    )
    assert run_ok.response.response_type is ResponseType.ANSWER
    assert run_ok.verification_retries == 0 and run_ok.used_fallback is False
    assert run_ok.response.answer is not None and "[미승인]" in run_ok.response.answer.summary
    assert ApprovalStatus.UNAPPROVED in run_ok.response.answer.included_statuses


def test_full_chain_orchestrator_preflight_security_blocks_zero_calls() -> None:
    """권한 위반·미승인 무권한·쓰기 요청은 오케스트레이터 사전 가드에서 LLM 0회 호출로 즉시 거절된다."""
    pnl_rows, explanations, _ = _load_e2e_dataset()
    zero_llm = _make_mock_llm([])
    tools = build_qna_tools(monthly_pnl=pnl_rows, explanations=explanations, llm_client=zero_llm)

    cases = [
        (
            QnARequestContext(
                user_query="2026-10 보안솔루션사업부 소명 검증해줘",
                allowed_org_ids=frozenset({"ORG_CLOUD"}), base_version_id="VER-202610-FINAL",
                requested_org_ids=("ORG_SECURITY",), requested_year_months=("2026-10",),
            ),
            RefusalCode.PERMISSION_DENIED,
        ),
        (
            QnARequestContext(
                user_query="2026-10 커머스사업부 미승인 소명 검증해줘",
                allowed_org_ids=frozenset({"ORG_COMMERCE"}), base_version_id="VER-202610-FINAL",
                can_view_unapproved=False, include_unapproved=True,
                include_unapproved_reason="EXPLANATION_VERIFICATION",
            ),
            RefusalCode.UNAPPROVED_ACCESS_DENIED,
        ),
        (
            QnARequestContext(
                user_query="2026-10 클라우드사업부 소명 승인해 줘",
                allowed_org_ids=frozenset({"ORG_CLOUD"}), base_version_id="VER-202610-FINAL",
            ),
            RefusalCode.WRITE_OPERATION_FORBIDDEN,
        ),
    ]
    for ctx, expected_code in cases:
        res = run_qna_orchestrator(ctx, zero_llm, tools)
        assert res.response.response_type is ResponseType.REFUSE
        assert res.response.refusal is not None
        assert res.response.refusal.refusal_code is expected_code
        assert res.steps_used == 0
    assert zero_llm.usage_summary().calls == 0


def test_full_chain_orchestrator_r_prime_budget_error_propagates() -> None:
    """실 R' LLMBudgetExceeded 전파·오케스트레이터 재전파와 LabelingProtocolError 매핑, 성공 대조를 검증한다."""
    pnl_rows, explanations, scenarios = _load_e2e_dataset()
    scn1 = next(s for s in scenarios if s["scenario_id"] == "E2E-01")
    reconcile_args = {"org_id": "ORG_CLOUD", "account_code": "OPEX_IDC", "year_month": "2026-10", "doc_id": "E2E-DOC-01"}
    ctx = QnARequestContext(
        user_query="2026-10 클라우드사업부 데이터센터운영비 소명 검증해줘",
        allowed_org_ids=frozenset({"ORG_CLOUD"}), base_version_id="VER-202610-FINAL",
        requested_org_ids=("ORG_CLOUD",), requested_year_months=("2026-10",),
    )

    def _raise_budget(prompt: str, schema: type[BaseModel], system_prompt: str | None) -> BaseModel:
        raise LLMBudgetExceeded("budget cap")

    # 1) 예산 오류 직접 호출 → 일반 오류로 바뀌지 않고 LLMBudgetExceeded 그대로 전파(#514)
    budget_tools = build_qna_tools(
        monthly_pnl=pnl_rows, explanations=explanations,
        llm_client=LLMClient(use_mock=True, mock_structured=_raise_budget),
    )
    with pytest.raises(LLMBudgetExceeded):
        budget_tools["reconcile_explanation_and_classify"](reconcile_args, ctx)

    # 2) 대조군: R' 성공 클라이언트로 같은 흐름 호출 시 status OK · error_code None
    ok_tools = build_qna_tools(
        monthly_pnl=pnl_rows, explanations=explanations,
        llm_client=_make_mock_llm([scn1["labeling_mock_response"]]),
    )
    direct_ok = ok_tools["reconcile_explanation_and_classify"](reconcile_args, ctx)
    assert direct_ok.status is ToolStatus.OK and direct_ok.error_code is None

    # 3) 오케스트레이터도 도구 경로의 예산 오류를 삼키지 않고 재전파(Fallback으로 이어지지 않음)
    decisions = [
        _tool_decision("get_pnl_version_data", {"org_ids": ["ORG_CLOUD"], "year_month": "2026-10", "account_codes": ["OPEX_IDC"]}),
        _tool_decision("reconcile_explanation_and_classify", reconcile_args),
    ]
    with pytest.raises(LLMBudgetExceeded):
        run_qna_orchestrator(ctx, _make_orchestrator_llm(decisions, []), budget_tools, max_steps=3)

    # 4) LabelingProtocolError(잘못된 placeholder_id)도 R_PRIME_EXECUTION_ERROR로 안전 매핑
    bad_tools = build_qna_tools(monthly_pnl=pnl_rows, explanations=explanations, llm_client=_make_mock_llm([{"items": []}]))
    proto_res = bad_tools["reconcile_explanation_and_classify"](reconcile_args, ctx)
    assert proto_res.status is ToolStatus.TOOL_TIMEOUT_OR_ERROR and proto_res.error_code == "R_PRIME_EXECUTION_ERROR"


# ---------- 4. AST 크기 · 금지 import · 무 while · 미열람 규칙 가드 ----------


def test_e2e_test_module_ast_guards() -> None:
    """테스트 모듈 자체도 < 800줄, 전 함수 < 50줄, while·openai·float()·비열람 세트 참조 0건을 유지한다."""
    src_path = Path(__file__).resolve()
    source = src_path.read_text(encoding="utf-8")
    assert len(source.splitlines()) < 800
    forbidden_holdout = "p2_f5_" + "eval_holdout"
    assert forbidden_holdout not in source

    tree = ast.parse(source)
    for node in ast.walk(tree):
        assert not isinstance(node, ast.While), "무한 루프 방지를 위해 while 문 사용 금지"
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            assert node.end_lineno is not None
            fn_lines = node.end_lineno - node.lineno + 1
            assert fn_lines < 50, f"함수 {node.name}이 50줄 이상입니다: {fn_lines}줄"
        elif isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name.split(".")[0] != "openai"
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert node.module.split(".")[0] != "openai"
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            assert node.func.id != "float"
