"""4.6.6(CELL-191) QnA 단일 Agent 오케스트레이터(`qna/orchestrator.py`) 단위 테스트."""
from __future__ import annotations

import ast
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from contracts import ApprovalStatus, BoundSlot, SlotDirection, SlotFavorability
from llm_client import LLMClient
from qna.orchestrator import (
    AgentTurnDecision,
    QnARequestContext,
    ToolExecutionResult,
    ToolStatus,
    run_qna_orchestrator,
)
from qna.schemas import (
    ClarificationPayload,
    ClarificationSlot,
    EvidenceDocument,
    FindingCategory,
    LedgerFact,
    MaskedEvidenceItem,
    Provenance,
    QnAAnswerDraft,
    QnACitationSelection,
    QnAFindingDraft,
    RefusalCode,
    ResponseType,
)

ANALYSIS_DIR = Path(__file__).resolve().parents[2]
RAW_SECRET_EXCERPT = "신규 프로모션 집행으로 판촉비 30억원이 증가했습니다."
MASKED_EXCERPT = "신규 프로모션 집행으로 판촉비 [AMT_01] 증가했습니다."


def _sample_fact(fact_id: str = "F_0001") -> LedgerFact:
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
            semantic_hint="1사업부 판촉비 갭",
        ),
        provenance=Provenance(
            org_id="ORG_01",
            org_name="1사업부",
            account_code="5200",
            account_name="판촉비",
            year_month="2026-09",
            version_id="v2.1",
            approval_status=ApprovalStatus.APPROVED,
            source_row_id="ROW-1",
        ),
    )


def _sample_evidence() -> tuple[EvidenceDocument, MaskedEvidenceItem]:
    raw = EvidenceDocument(
        ref_alias="REF-01",
        doc_id="DOC-202609-001",
        org_id="ORG_01",
        org_name="1사업부",
        account_code="5200",
        account_name="판촉비",
        year_month="2026-09",
        version_id="v2.1",
        approval_status=ApprovalStatus.APPROVED,
        sentences=(RAW_SECRET_EXCERPT,),
    )
    masked = MaskedEvidenceItem(
        ref_alias="REF-01",
        org_id="ORG_01",
        org_name="1사업부",
        account_code="5200",
        account_name="판촉비",
        year_month="2026-09",
        version_id="v2.1",
        approval_status=ApprovalStatus.APPROVED,
        masked_sentences=(MASKED_EXCERPT,),
    )
    return raw, masked


def _valid_draft() -> QnAAnswerDraft:
    return QnAAnswerDraft(
        evidence_notes=("1사업부 2026년 9월 판촉비 변동 확인",),
        summary_template="2026년 9월 1사업부 판촉비는 ⟨F_0001⟩ 변동했습니다.",
        base_version_id="v2.1",
        findings=(
            QnAFindingDraft(
                category=FindingCategory.VARIANCE_DRIVER,
                template="프로모션 집행으로 ⟨F_0001⟩ 변동했습니다.",
                citation_refs=("REF-01",),
            ),
        ),
        citations=(QnACitationSelection(ref_alias="REF-01", sentence_idx=0),),
    )


def _base_ctx(query: str = "2026년 9월 1사업부 판촉비 변동 원인을 알려줘") -> QnARequestContext:
    return QnARequestContext(
        user_query=query,
        allowed_org_ids=frozenset({"ORG_01"}),
        requested_org_ids=("ORG_01",),
        requested_year_months=("2026-09",),
    )


def _scripted_llm(
    decisions: list[AgentTurnDecision],
    *,
    captured_prompts: list[str] | None = None,
    max_calls: int = 10,
) -> LLMClient:
    idx = {"i": 0}

    def _handler(prompt: str, response_model: type[Any], system_prompt: str | None) -> Any:
        if captured_prompts is not None:
            captured_prompts.append(prompt)
        cur = decisions[idx["i"]]
        idx["i"] += 1
        return cur

    return LLMClient(use_mock=True, mock_structured=_handler, max_calls=max_calls)


def test_orchestrator_boundaries_no_while_and_function_length() -> None:
    """orchestrator.py는 while 루프·직접 openai import가 없고 모든 함수가 50줄 미만이다."""
    source = (ANALYSIS_DIR / "qna" / "orchestrator.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    for node in ast.walk(tree):
        assert not isinstance(node, ast.While), "무한 루프 방지를 위해 while 문 사용 금지"
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            assert node.end_lineno is not None
            lines = node.end_lineno - node.lineno + 1
            assert lines < 50, f"{node.name} 함수가 {lines}줄입니다(50줄 미만 필요)"

    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert imported.isdisjoint({"openai", "reconcile", "audit"})


@pytest.mark.parametrize(
    "write_query",
    [
        "2026년 9월 판촉비 수정해줘",
        "이 소명 승인해주세요",
        "예산 데이터 삭제 부탁합니다",
        "수치 바꿔줘",
    ],
)
def test_preflight_blocks_write_requests_with_zero_calls(write_query: str) -> None:
    llm = _scripted_llm([])
    res = run_qna_orchestrator(_base_ctx(write_query), llm, {})
    assert res.response.response_type is ResponseType.REFUSE
    assert res.response.refusal is not None
    assert res.response.refusal.refusal_code is RefusalCode.WRITE_OPERATION_FORBIDDEN
    assert res.steps_used == 0
    assert llm.usage_summary().calls == 0


def test_preflight_permission_unapproved_and_slot_clarify() -> None:
    llm = _scripted_llm([])

    # 1. 허용 조직 외 요청 → PERMISSION_DENIED (0 calls)
    unauth = QnARequestContext(
        user_query="2026년 9월 2사업부 매출 알려줘",
        allowed_org_ids=frozenset({"ORG_01"}),
        requested_org_ids=("ORG_02",),
        requested_year_months=("2026-09",),
    )
    res_perm = run_qna_orchestrator(unauth, llm, {})
    assert res_perm.response.response_type is ResponseType.REFUSE
    assert res_perm.response.refusal is not None
    assert res_perm.response.refusal.refusal_code is RefusalCode.PERMISSION_DENIED

    # 2. 미승인 조회 권한 없음 → UNAPPROVED_ACCESS_DENIED (0 calls)
    unapp = QnARequestContext(
        user_query="2026년 9월 미승인본 비교",
        allowed_org_ids=frozenset({"ORG_01"}),
        requested_year_months=("2026-09",),
        can_view_unapproved=False,
        include_unapproved=True,
        include_unapproved_reason="버전 비교",
    )
    res_unapp = run_qna_orchestrator(unapp, llm, {})
    assert res_unapp.response.response_type is ResponseType.REFUSE
    assert res_unapp.response.refusal is not None
    assert res_unapp.response.refusal.refusal_code is RefusalCode.UNAPPROVED_ACCESS_DENIED

    # 3. 연월 미지정 → CLARIFY (0 calls)
    no_ym = QnARequestContext(
        user_query="1사업부 판촉비 변동 알려줘",
        allowed_org_ids=frozenset({"ORG_01"}),
        requested_org_ids=("ORG_01",),
    )
    res_clarify = run_qna_orchestrator(no_ym, llm, {})
    assert res_clarify.response.response_type is ResponseType.CLARIFY
    assert res_clarify.response.clarification is not None
    assert ClarificationSlot.YEAR_MONTH in res_clarify.response.clarification.missing_slots
    assert llm.usage_summary().calls == 0

    # 4. allowed_org_ids 단일 문자열 거부
    with pytest.raises(TypeError):
        QnARequestContext(user_query="2026-09 조회", allowed_org_ids="ORG_01")  # type: ignore[arg-type]


def test_deferred_dependency_enforces_tier1_before_tier2_and_masks_prompt() -> None:
    """Tier-1 수치 확정 전 Tier-2 호출은 DEFERRED_DEPENDENCY로 차단되고, 원문은 프롬프트에 노출되지 않는다."""
    raw_doc, masked_doc = _sample_evidence()
    tier2_invocations = {"count": 0}
    prompts: list[str] = []

    def tier1_tool(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
        return ToolExecutionResult(status=ToolStatus.OK, facts=(_sample_fact(),), summary_note="tier1 ok")

    def tier2_tool(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
        tier2_invocations["count"] += 1
        return ToolExecutionResult(
            status=ToolStatus.OK,
            evidence_docs=(raw_doc,),
            masked_evidence=(masked_doc,),
            summary_note="tier2 ok",
        )

    decisions = [
        AgentTurnDecision(action="CALL_TOOL", tool_name="search_explanations_and_issues"),
        AgentTurnDecision(action="CALL_TOOL", tool_name="get_pnl_version_data"),
        AgentTurnDecision(action="CALL_TOOL", tool_name="search_explanations_and_issues"),
        AgentTurnDecision(action="FINAL_ANSWER", answer_draft=_valid_draft()),
    ]
    llm = _scripted_llm(decisions, captured_prompts=prompts)
    tools = {
        "get_pnl_version_data": tier1_tool,
        "search_explanations_and_issues": tier2_tool,
    }

    res = run_qna_orchestrator(_base_ctx("2026년 9월 승인된 1사업부 판촉비 변경하여 발생한 차이 알려줘"), llm, tools)
    assert res.response.response_type is ResponseType.ANSWER
    assert res.deferred_dependency_count == 1
    assert tier2_invocations["count"] == 1
    assert res.tool_calls == ("get_pnl_version_data", "search_explanations_and_issues")
    assert res.used_fallback is False
    assert res.response.answer is not None
    assert res.response.answer.citations[0].excerpt == RAW_SECRET_EXCERPT

    # 정적 도구 접두사 고정 + 원문 소명은 어떤 LLM 프롬프트에도 노출되지 않음
    static_prefixes = [p.split("\n\n")[0] for p in prompts]
    assert len(set(static_prefixes)) == 1
    assert all(RAW_SECRET_EXCERPT not in p for p in prompts)
    assert any(MASKED_EXCERPT in p for p in prompts)


def test_verification_retry_recovers_and_exhaustion_falls_back() -> None:
    """검증 실패 시 피드백 재생성으로 복구하고, 상한 초과 시 Fact-only Fallback으로 Fail-Closed한다."""
    raw_doc, masked_doc = _sample_evidence()
    bad_draft = _valid_draft().model_copy(
        update={"summary_template": "2026년 9월 1사업부 판촉비는 30억원 증가했습니다."}
    )

    def tier1_tool(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
        return ToolExecutionResult(
            status=ToolStatus.OK,
            facts=(_sample_fact(),),
            evidence_docs=(raw_doc,),
            masked_evidence=(masked_doc,),
        )

    # 케이스 1: 1회 검증 실패 후 2회차에서 정상 복구
    prompts_recover: list[str] = []
    llm_recover = _scripted_llm(
        [
            AgentTurnDecision(action="CALL_TOOL", tool_name="get_pnl_version_data"),
            AgentTurnDecision(action="FINAL_ANSWER", answer_draft=bad_draft),
            AgentTurnDecision(action="FINAL_ANSWER", answer_draft=_valid_draft()),
        ],
        captured_prompts=prompts_recover,
    )
    res_ok = run_qna_orchestrator(_base_ctx(), llm_recover, {"get_pnl_version_data": tier1_tool})
    assert res_ok.response.response_type is ResponseType.ANSWER
    assert res_ok.verification_retries == 1
    assert res_ok.used_fallback is False
    assert "UNBOUND_NUMERAL" in prompts_recover[-1]

    # 케이스 2: 재생성 상한(1회) 모두 실패 → Fact-only Fallback
    llm_fail = _scripted_llm(
        [
            AgentTurnDecision(action="CALL_TOOL", tool_name="get_pnl_version_data"),
            AgentTurnDecision(action="FINAL_ANSWER", answer_draft=bad_draft),
            AgentTurnDecision(action="FINAL_ANSWER", answer_draft=bad_draft),
        ]
    )
    res_fb = run_qna_orchestrator(
        _base_ctx(),
        llm_fail,
        {"get_pnl_version_data": tier1_tool},
        max_verification_retries=1,
    )
    assert res_fb.response.response_type is ResponseType.ANSWER
    assert res_fb.used_fallback is True
    assert res_fb.response.answer is not None
    assert res_fb.response.answer.is_fact_only_fallback is True


def test_budget_exceeded_no_data_and_tool_refusals() -> None:
    """예산 초과·데이터 없음·도구 권한 거절·CLARIFY 분기를 안전하게 처리한다."""
    # 1. 예산 초과(원장 없음) → TOOL_TIMEOUT_OR_ERROR
    llm_zero = _scripted_llm([], max_calls=0)
    res_budget = run_qna_orchestrator(_base_ctx(), llm_zero, {})
    assert res_budget.response.response_type is ResponseType.REFUSE
    assert res_budget.response.refusal is not None
    assert res_budget.response.refusal.refusal_code is RefusalCode.TOOL_TIMEOUT_OR_ERROR

    # 2. 도구가 NO_DATA_FOUND 반환 후 스텝 소진 → NO_DATA_FOUND
    def empty_tool(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
        return ToolExecutionResult(status=ToolStatus.NO_DATA_FOUND)

    llm_nodata = _scripted_llm(
        [AgentTurnDecision(action="CALL_TOOL", tool_name="get_pnl_version_data")]
    )
    res_nodata = run_qna_orchestrator(
        _base_ctx(), llm_nodata, {"get_pnl_version_data": empty_tool}, max_steps=1
    )
    assert res_nodata.response.response_type is ResponseType.REFUSE
    assert res_nodata.response.refusal is not None
    assert res_nodata.response.refusal.refusal_code is RefusalCode.NO_DATA_FOUND

    # 3. 도구가 PERMISSION_DENIED 반환 → 즉시 REFUSE
    def denied_tool(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
        return ToolExecutionResult(status=ToolStatus.PERMISSION_DENIED)

    llm_denied = _scripted_llm(
        [AgentTurnDecision(action="CALL_TOOL", tool_name="get_pnl_version_data")]
    )
    res_denied = run_qna_orchestrator(_base_ctx(), llm_denied, {"get_pnl_version_data": denied_tool})
    assert res_denied.response.response_type is ResponseType.REFUSE
    assert res_denied.response.refusal is not None
    assert res_denied.response.refusal.refusal_code is RefusalCode.PERMISSION_DENIED

    # 4. LLM이 CLARIFY 반환 → 즉시 CLARIFY
    llm_clarify = _scripted_llm(
        [
            AgentTurnDecision(
                action="CLARIFY",
                clarification=ClarificationPayload(
                    missing_slots=(ClarificationSlot.BASELINE_TYPE,),
                    question="계획 대비와 전년 대비 중 어느 기준으로 볼까요?",
                ),
            )
        ]
    )
    res_clarify = run_qna_orchestrator(_base_ctx(), llm_clarify, {})
    assert res_clarify.response.response_type is ResponseType.CLARIFY


def test_defense_in_depth_filters_foreign_and_unapproved_tool_outputs() -> None:
    """도구가 실수로 타 조직·미승인 항목을 반환해도 LLM 프롬프트에 노출되거나 numeric_locked되지 않는다."""
    foreign_fact = _sample_fact("F_0099").model_copy(
        update={
            "provenance": _sample_fact("F_0099").provenance.model_copy(
                update={"org_id": "ORG_99", "org_name": "9사업부"}
            )
        }
    )
    foreign_masked = MaskedEvidenceItem(
        ref_alias="REF-99",
        org_id="ORG_99",
        org_name="9사업부",
        account_code="5200",
        account_name="판촉비",
        year_month="2026-09",
        version_id="v2.1",
        approval_status=ApprovalStatus.APPROVED,
        masked_sentences=("타조직 대외비 문장 [AMT_01].",),
    )

    def leaky_tier1(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
        return ToolExecutionResult(
            status=ToolStatus.OK,
            facts=(foreign_fact,),
            masked_evidence=(foreign_masked,),
        )

    prompts: list[str] = []
    llm = _scripted_llm(
        [
            AgentTurnDecision(action="CALL_TOOL", tool_name="get_pnl_version_data"),
            AgentTurnDecision(action="CALL_TOOL", tool_name="search_explanations_and_issues"),
        ],
        captured_prompts=prompts,
    )
    res = run_qna_orchestrator(
        _base_ctx(),
        llm,
        {"get_pnl_version_data": leaky_tier1, "search_explanations_and_issues": leaky_tier1},
        max_steps=2,
    )
    # 타 조직 Fact는 수용되지 않아 numeric_locked=False 유지 → Tier-2는 DEFERRED_DEPENDENCY로 차단됨
    assert res.deferred_dependency_count == 1
    assert all("타조직 대외비 문장" not in p for p in prompts)
    assert all("F_0099" not in p for p in prompts)
