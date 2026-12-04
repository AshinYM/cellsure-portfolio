"""4.6.6(CELL-191) QnA 단일 Agent 오케스트레이터(`qna/orchestrator.py`) 단위 테스트."""
from __future__ import annotations

import ast
from decimal import Decimal
import json
import logging
from pathlib import Path
import time
from typing import Any

import pytest

from contracts import ApprovalStatus, BoundSlot, SlotDirection, SlotFavorability
from llm_client import LLMClient
from qna import orchestrator as orchestrator_mod
from qna.orchestrator import (
    MASKED_TOKEN_RE,
    _MASKED_TOKEN_RE,
    AgentTurnDecision,
    _is_safely_masked,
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
    QnARequestContext,
    RefusalCode,
    ResponseType,
    ToolExecutionResult,
    ToolStatus,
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
        base_version_id="v2.1",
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


def test_agent_turn_decision_strict_json_schema_compatible() -> None:
    """AgentTurnDecision은 OpenAI Strict 모드(additionalProperties=False)와 호환된다."""
    from openai.lib._pydantic import to_strict_json_schema

    schema = to_strict_json_schema(AgentTurnDecision)
    serialized = json.dumps(schema)
    assert '"additionalProperties": true' not in serialized


@pytest.mark.parametrize(
    "write_query",
    [
        "소명 승인해 주세요",
        "이 값 수정해줘",
        "삭제해 줘",
        "반려해라",
        "등록하세요",
        "확정해 주십시오",
        "고쳐줘",
        "지워 줘",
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


@pytest.mark.parametrize(
    "read_query",
    [
        "승인 처리된 소명만 보여줘",
        "변경 처리 내역 알려줘",
        "추가 처리된 비용이 뭐야",
        "확정 처리 전후 차이 설명해줘",
        "등록 처리 지연된 건 있어?",
        "입력 부탁드린 자료 기준으로 분석해줘",
        "변경해서 생긴 차이 설명해줘",
        "추가해 주신 자료 기준으로 분석해줘",
        "등록해 놓은 소명 보여줘",
        "입력해 둔 값 기준 갭",
        "확정해야 하는 항목이 뭐야",
        "저장해둔 버전 비교",
        "수정해야 할 소명 알려줘",
    ],
)
def test_preflight_allows_normal_read_queries_with_process_words(read_query: str) -> None:
    """'처리'·'부탁'이 들어간 정상 조회 질문은 쓰기 거절하지 않는다."""
    llm = _scripted_llm(
        [
            AgentTurnDecision(
                action="CLARIFY",
                clarification=ClarificationPayload(
                    missing_slots=(ClarificationSlot.BASELINE_TYPE,),
                    question="비교 기준을 알려 주세요.",
                ),
            )
        ]
    )
    res = run_qna_orchestrator(_base_ctx(read_query), llm, {})
    assert res.response.response_type is ResponseType.CLARIFY


def test_preflight_permission_unapproved_and_slot_clarify() -> None:
    llm = _scripted_llm([])

    unauth = QnARequestContext(
        user_query="2026년 9월 2사업부 매출 알려줘",
        allowed_org_ids=frozenset({"ORG_01"}),
        base_version_id="v2.1",
        requested_org_ids=("ORG_02",),
        requested_year_months=("2026-09",),
    )
    res_perm = run_qna_orchestrator(unauth, llm, {})
    assert res_perm.response.response_type is ResponseType.REFUSE
    assert res_perm.response.refusal is not None
    assert res_perm.response.refusal.refusal_code is RefusalCode.PERMISSION_DENIED

    unapp = QnARequestContext(
        user_query="2026년 9월 미승인본 비교",
        allowed_org_ids=frozenset({"ORG_01"}),
        base_version_id="v2.1",
        requested_year_months=("2026-09",),
        can_view_unapproved=False,
        include_unapproved=True,
        include_unapproved_reason="VERSION_COMPARISON",
    )
    res_unapp = run_qna_orchestrator(unapp, llm, {})
    assert res_unapp.response.response_type is ResponseType.REFUSE
    assert res_unapp.response.refusal is not None
    assert res_unapp.response.refusal.refusal_code is RefusalCode.UNAPPROVED_ACCESS_DENIED

    no_ym = QnARequestContext(
        user_query="1사업부 판촉비 변동 알려줘",
        allowed_org_ids=frozenset({"ORG_01"}),
        base_version_id="v2.1",
        requested_org_ids=("ORG_01",),
    )
    res_clarify = run_qna_orchestrator(no_ym, llm, {})
    assert res_clarify.response.response_type is ResponseType.CLARIFY
    assert res_clarify.response.clarification is not None
    assert ClarificationSlot.YEAR_MONTH in res_clarify.response.clarification.missing_slots
    assert llm.usage_summary().calls == 0

    with pytest.raises(TypeError):
        QnARequestContext(user_query="2026-09 조회", allowed_org_ids="ORG_01", base_version_id="v2.1")  # type: ignore[arg-type]


def test_deferred_dependency_enforces_tier1_before_tier2_and_masks_prompt() -> None:
    """Tier-1 확정 전 Tier-2는 DEFERRED_DEPENDENCY, tool_args_json 파싱 및 원문 비노출 검증."""
    raw_doc, masked_doc = _sample_evidence()
    tier2_invocations = {"count": 0}
    received_args: list[dict[str, Any]] = []
    prompts: list[str] = []

    def tier1_tool(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
        received_args.append(args)
        return ToolExecutionResult(status=ToolStatus.OK, facts=(_sample_fact(),))

    def tier2_tool(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
        tier2_invocations["count"] += 1
        return ToolExecutionResult(
            status=ToolStatus.OK,
            evidence_docs=(raw_doc,),
            masked_evidence=(masked_doc,),
        )

    decisions = [
        AgentTurnDecision(action="CALL_TOOL", tool_name="search_explanations_and_issues"),
        AgentTurnDecision(
            action="CALL_TOOL",
            tool_name="get_pnl_version_data",
            tool_args_json='{"org_ids": ["ORG_01"], "year_month": "2026-09"}',
        ),
        AgentTurnDecision(action="CALL_TOOL", tool_name="search_explanations_and_issues"),
        AgentTurnDecision(action="FINAL_ANSWER", answer_draft=_valid_draft()),
    ]
    llm = _scripted_llm(decisions, captured_prompts=prompts)
    tools = {"get_pnl_version_data": tier1_tool, "search_explanations_and_issues": tier2_tool}

    res = run_qna_orchestrator(_base_ctx(), llm, tools)
    assert res.response.response_type is ResponseType.ANSWER
    assert res.deferred_dependency_count == 1
    assert tier2_invocations["count"] == 1
    assert "먼저 Tier-1 도구(" in prompts[1] and "get_pnl_version_data" in prompts[1].split("[TRACE]")[1]
    assert "search_explanations_and_issues:DEFERRED_DEPENDENCY:0:0" in res.tool_outcomes
    assert received_args == [{"org_ids": ["ORG_01"], "year_month": "2026-09"}]
    assert res.response.answer is not None
    assert res.response.answer.citations[0].excerpt == RAW_SECRET_EXCERPT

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
        return ToolExecutionResult(status=ToolStatus.OK, facts=(_sample_fact(),), evidence_docs=(raw_doc,), masked_evidence=(masked_doc,))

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

    llm_fail = _scripted_llm(
        [
            AgentTurnDecision(action="CALL_TOOL", tool_name="get_pnl_version_data"),
            AgentTurnDecision(action="FINAL_ANSWER", answer_draft=bad_draft),
            AgentTurnDecision(action="FINAL_ANSWER", answer_draft=bad_draft),
        ]
    )
    res_fb = run_qna_orchestrator(_base_ctx(), llm_fail, {"get_pnl_version_data": tier1_tool}, max_verification_retries=1)
    assert res_fb.response.response_type is ResponseType.ANSWER
    assert res_fb.used_fallback is True
    assert res_fb.response.answer is not None
    assert res_fb.response.answer.is_fact_only_fallback is True
    assert res_fb.last_verification_violations == ("UNBOUND_NUMERAL:summary_template",)
    assert res_ok.last_verification_violations == ()


def test_unmasked_sentences_and_foreign_outputs_are_dropped_from_prompt() -> None:
    """마스킹 누락 문장(30억원)과 타 조직 항목은 LLM 프롬프트에 들어가지 않는다."""
    raw_doc, _ = _sample_evidence()
    unmasked_item = MaskedEvidenceItem(
        ref_alias="REF-01",
        org_id="ORG_01",
        org_name="1사업부",
        account_code="5200",
        account_name="판촉비",
        year_month="2026-09",
        version_id="v2.1",
        approval_status=ApprovalStatus.APPROVED,
        masked_sentences=("판촉비 30억원 증가 확인.",),
    )

    def leaky_tool(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
        return ToolExecutionResult(
            status=ToolStatus.OK,
            facts=(_sample_fact(),),
            evidence_docs=(raw_doc,),
            masked_evidence=(unmasked_item,),
        )

    prompts: list[str] = []
    llm = _scripted_llm(
        [
            AgentTurnDecision(action="CALL_TOOL", tool_name="get_pnl_version_data"),
            AgentTurnDecision(action="FINAL_ANSWER", answer_draft=_valid_draft()),
        ],
        captured_prompts=prompts,
    )
    run_qna_orchestrator(_base_ctx(), llm, {"get_pnl_version_data": leaky_tool})
    assert all("30억원" not in p for p in prompts)


def test_tool_and_llm_exceptions_are_logged_and_handled_safely(caplog: pytest.LogCaptureFixture) -> None:
    """도구·LLM 예외와 잘못된 tool_args_json은 로깅 후 안전 거절한다."""
    def broken_tool(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
        raise TypeError("unexpected tool bug")

    llm_bad_args_and_boom = _scripted_llm(
        [
            AgentTurnDecision(action="CALL_TOOL", tool_name="get_pnl_version_data", tool_args_json="{invalid"),
            AgentTurnDecision(action="CALL_TOOL", tool_name="get_pnl_version_data", tool_args_json="{}"),
        ]
    )
    with caplog.at_level(logging.ERROR):
        res = run_qna_orchestrator(_base_ctx(), llm_bad_args_and_boom, {"get_pnl_version_data": broken_tool}, max_steps=2)
    assert res.response.response_type is ResponseType.REFUSE
    assert res.response.refusal is not None
    assert res.response.refusal.refusal_code is RefusalCode.TOOL_TIMEOUT_OR_ERROR
    assert "QnA tool execution failed" in caplog.text
    assert res.tool_outcomes == (
        "get_pnl_version_data:TOOL_TIMEOUT_OR_ERROR:0:0:INVALID_TOOL_ARGS_JSON",
        "get_pnl_version_data:TOOL_TIMEOUT_OR_ERROR:0:0",
    )
    assert res.llm_error is None

    # LLM 예외 시 llm_error에 예외 클래스명만 기록
    def _boom_llm(_p: str, _m: type[Any], _sp: str | None) -> Any:
        raise TimeoutError("simulated timeout")

    res_llm_err = run_qna_orchestrator(_base_ctx(), LLMClient(use_mock=True, mock_structured=_boom_llm), {})
    assert res_llm_err.llm_error == "TimeoutError"

    # Tier-1 OK + 0 facts → NO_DATA_FOUND
    def zero_fact_tool(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
        return ToolExecutionResult(status=ToolStatus.OK, facts=())

    llm_zero = _scripted_llm([AgentTurnDecision(action="CALL_TOOL", tool_name="get_pnl_version_data")])
    res_nodata = run_qna_orchestrator(_base_ctx(), llm_zero, {"get_pnl_version_data": zero_fact_tool}, max_steps=1)
    assert res_nodata.response.response_type is ResponseType.REFUSE
    assert res_nodata.response.refusal is not None
    assert res_nodata.response.refusal.refusal_code is RefusalCode.NO_DATA_FOUND


def test_llm_unapproved_tool_args_are_stripped_before_handler() -> None:
    """ctx.include_unapproved=False일 때 LLM이 미승인 인자를 넘겨도 제거되고 정상 진행된다."""
    raw_doc, masked_doc = _sample_evidence()
    received: list[dict[str, Any]] = []

    def tier1_tool(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
        received.append(args)
        return ToolExecutionResult(
            status=ToolStatus.OK,
            facts=(_sample_fact(),),
            evidence_docs=(raw_doc,),
            masked_evidence=(masked_doc,),
        )

    llm = _scripted_llm(
        [
            AgentTurnDecision(
                action="CALL_TOOL",
                tool_name="get_pnl_version_data",
                tool_args_json=(
                    '{"org_ids": ["ORG_01"], "year_month": "2026-09", "sheet_type": "OPEX", '
                    '"include_unapproved": true, "unapproved_reason": "VERSION_COMPARISON", '
                    '"include_unapproved_reason": "VERSION_COMPARISON", '
                    '"can_view_unapproved": true, "allowed_org_ids": ["ORG_99"], "unknown_key": 1}'
                ),
            ),
            AgentTurnDecision(action="FINAL_ANSWER", answer_draft=_valid_draft()),
        ]
    )
    res = run_qna_orchestrator(_base_ctx(), llm, {"get_pnl_version_data": tier1_tool})
    assert res.response.response_type is not ResponseType.REFUSE
    assert res.response.response_type is ResponseType.ANSWER
    assert received == [{"org_ids": ["ORG_01"], "year_month": "2026-09", "sheet_type": "OPEX"}]


def test_ref_collision_across_calls_does_not_mispair_masked_evidence(caplog: pytest.LogCaptureFixture) -> None:
    """1회차 문서 A(REF-01) 마스킹 탈락 후 2회차 문서 B가 같은 REF-01로 와도 B의 마스킹 문장이 A에 붙지 않는다."""
    doc_a, _ = _sample_evidence()
    bad_masked_a = MaskedEvidenceItem(
        ref_alias="REF-01",
        org_id="ORG_01",
        org_name="1사업부",
        account_code="5200",
        account_name="판촉비",
        year_month="2026-09",
        version_id="v2.1",
        approval_status=ApprovalStatus.APPROVED,
        masked_sentences=("판촉비 30억원 증가.",),
    )
    doc_b = doc_a.model_copy(
        update={
            "doc_id": "DOC-202609-002",
            "account_code": "5300",
            "account_name": "광고비",
            "sentences": ("광고비 캠페인 10억원 집행.",),
        }
    )
    clean_masked_b = MaskedEvidenceItem(
        ref_alias="REF-01",
        org_id="ORG_01",
        org_name="1사업부",
        account_code="5300",
        account_name="광고비",
        year_month="2026-09",
        version_id="v2.1",
        approval_status=ApprovalStatus.APPROVED,
        masked_sentences=("광고비 캠페인 [AMT_01] 집행.",),
    )

    def tier1_tool(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
        return ToolExecutionResult(
            status=ToolStatus.OK,
            facts=(_sample_fact(),),
            evidence_docs=(doc_a,),
            masked_evidence=(bad_masked_a,),
        )

    def tier2_tool(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
        return ToolExecutionResult(
            status=ToolStatus.OK,
            evidence_docs=(doc_b,),
            masked_evidence=(clean_masked_b,),
        )

    prompts: list[str] = []
    llm = _scripted_llm(
        [
            AgentTurnDecision(action="CALL_TOOL", tool_name="get_pnl_version_data"),
            AgentTurnDecision(action="CALL_TOOL", tool_name="search_explanations_and_issues"),
            AgentTurnDecision(action="FINAL_ANSWER", answer_draft=_valid_draft()),
        ],
        captured_prompts=prompts,
    )
    with caplog.at_level(logging.WARNING):
        run_qna_orchestrator(
            _base_ctx(),
            llm,
            {"get_pnl_version_data": tier1_tool, "search_explanations_and_issues": tier2_tool},
        )
    assert "REF-01" in caplog.text
    assert "30억원" not in caplog.text
    assert all("광고비 캠페인" not in p for p in prompts)
    assert "duplicate ref_alias ignored" in caplog.text
    assert "광고비" not in caplog.text


def test_masked_evidence_allows_count_units_and_blocks_monetary_leaks(caplog: pytest.LogCaptureFixture) -> None:
    """수량 단위(건·명·개월·회·차·개·곳)는 허용하고 금액·비율·배수 누락은 경고 후 버린다."""
    doc_ok, _ = _sample_evidence()
    count_sentence = "신규 20명 채용, 3건 계약 2개월 이연, 1차 2회 5개 지점 3곳 확대 [AMT_01]."
    masked_ok = MaskedEvidenceItem(
        ref_alias="REF-01",
        org_id="ORG_01",
        org_name="1사업부",
        account_code="5200",
        account_name="판촉비",
        year_month="2026-09",
        version_id="v2.1",
        approval_status=ApprovalStatus.APPROVED,
        masked_sentences=(count_sentence,),
    )
    doc_leak = doc_ok.model_copy(update={"ref_alias": "REF-02", "doc_id": "DOC-202609-002"})
    masked_leak = masked_ok.model_copy(
        update={"ref_alias": "REF-02", "masked_sentences": ("3건당 1억 원 증가.",)}
    )

    def tier1_tool(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
        return ToolExecutionResult(
            status=ToolStatus.OK,
            facts=(_sample_fact(),),
            evidence_docs=(doc_ok, doc_leak),
            masked_evidence=(masked_ok, masked_leak),
        )

    prompts: list[str] = []
    llm = _scripted_llm(
        [
            AgentTurnDecision(action="CALL_TOOL", tool_name="get_pnl_version_data"),
            AgentTurnDecision(action="FINAL_ANSWER", answer_draft=_valid_draft()),
        ],
        captured_prompts=prompts,
    )
    with caplog.at_level(logging.WARNING):
        run_qna_orchestrator(_base_ctx(), llm, {"get_pnl_version_data": tier1_tool})

    assert any(count_sentence in p for p in prompts)
    assert all("3건당 1억 원" not in p for p in prompts)
    assert "REF-02" in caplog.text


@pytest.mark.parametrize(
    "bad_sentence",
    [
        "전월 대비 5200 차이가 발생했다.",
        "전월 대비 5200 차이 발생.",
        "비용 5200 차액이 남았다.",
        "단가 1200 개선 효과.",
        "미수금 900 회수 완료.",
        "계정 500 회계 처리.",
        "3000 개별 계약.",
        "30 명목 변경.",
        "70 건설 현장.",
        "5200 곳곳에서 발생.",
        "5200 차 발생",
        "5200 개 매출 감소",
        "계정 5200 건 중 일부",
        "전월 대비 5200차이가 발생했다.",
        "비용 5200차액이 남았다.",
        "단가 1200개선 효과.",
        "미수금 900회수 완료.",
        "계정 500회계 처리.",
        "3000개별 계약.",
        "30명목 변경.",
        "70건설 현장.",
        "5200곳곳에서 발생.",
        "5200차이 발생.",
    ],
)
def test_masked_evidence_blocks_non_unit_korean_words_after_digits(bad_sentence: str) -> None:
    """수량 단위 뒤에 한글 단어가 이어진 미마스킹 숫자는 모두 차단한다."""
    doc_ok, _ = _sample_evidence()
    bad_masked = MaskedEvidenceItem(
        ref_alias="REF-01",
        org_id="ORG_01",
        org_name="1사업부",
        account_code="5200",
        account_name="판촉비",
        year_month="2026-09",
        version_id="v2.1",
        approval_status=ApprovalStatus.APPROVED,
        masked_sentences=(bad_sentence,),
    )

    def tier1_tool(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
        return ToolExecutionResult(
            status=ToolStatus.OK, facts=(_sample_fact(),), evidence_docs=(doc_ok,), masked_evidence=(bad_masked,)
        )

    prompts: list[str] = []
    llm = _scripted_llm(
        [
            AgentTurnDecision(action="CALL_TOOL", tool_name="get_pnl_version_data"),
            AgentTurnDecision(action="FINAL_ANSWER", answer_draft=_valid_draft()),
        ],
        captured_prompts=prompts,
    )
    run_qna_orchestrator(_base_ctx(), llm, {"get_pnl_version_data": tier1_tool})
    assert all(bad_sentence not in p for p in prompts)


def test_masked_evidence_allows_count_particles_and_blocks_unpermitted_masked_item() -> None:
    """수량 조사(3개월간·2건씩·3곳에)는 허용하고, 권한·승인 불일치 마스킹 항목은 버린다."""
    doc_ok, _ = _sample_evidence()
    good_sentence = "3개월간 2건씩 3곳에 분산 집행 [AMT_01]."
    good_masked = MaskedEvidenceItem(
        ref_alias="REF-01",
        org_id="ORG_01",
        org_name="1사업부",
        account_code="5200",
        account_name="판촉비",
        year_month="2026-09",
        version_id="v2.1",
        approval_status=ApprovalStatus.APPROVED,
        masked_sentences=(good_sentence,),
    )
    doc_2 = doc_ok.model_copy(update={"ref_alias": "REF-02", "doc_id": "DOC-202609-002"})
    unapp_masked = good_masked.model_copy(
        update={
            "ref_alias": "REF-02",
            "approval_status": ApprovalStatus.UNAPPROVED,
            "masked_sentences": ("미승인 마스킹 문장 [AMT_01].",),
        }
    )

    def tier1_tool(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
        return ToolExecutionResult(
            status=ToolStatus.OK,
            facts=(_sample_fact(),),
            evidence_docs=(doc_ok, doc_2),
            masked_evidence=(good_masked, unapp_masked),
        )

    prompts: list[str] = []
    llm = _scripted_llm(
        [
            AgentTurnDecision(action="CALL_TOOL", tool_name="get_pnl_version_data"),
            AgentTurnDecision(action="FINAL_ANSWER", answer_draft=_valid_draft()),
        ],
        captured_prompts=prompts,
    )
    run_qna_orchestrator(_base_ctx(), llm, {"get_pnl_version_data": tier1_tool})
    assert any(good_sentence in p for p in prompts)
    assert all("미승인 마스킹 문장" not in p for p in prompts)


@pytest.mark.parametrize(
    "good_sentence",
    [
        "3건이 지연",
        "5회가 반복",
        "2개월째 지연",
        "4명은 퇴사",
        "1차에 반영",
        "7개를 교체",
    ],
)
def test_is_safely_masked_allows_count_unit_particles(good_sentence: str) -> None:
    """받침에 맞는 조사가 붙은 수량 단위 문장은 _is_safely_masked를 통과한다."""
    item = MaskedEvidenceItem(
        ref_alias="REF-01",
        org_id="ORG_01",
        org_name="1사업부",
        account_code="5200",
        account_name="판촉비",
        year_month="2026-09",
        version_id="v2.1",
        approval_status=ApprovalStatus.APPROVED,
        masked_sentences=(good_sentence,),
    )
    assert _is_safely_masked(item) is True


def test_public_masked_token_re_and_legacy_alias() -> None:
    """MASKED_TOKEN_RE 공개 심볼과 _MASKED_TOKEN_RE 하위 호환 별칭이 동일 객체를 가리킨다."""
    assert "MASKED_TOKEN_RE" in orchestrator_mod.__all__
    assert MASKED_TOKEN_RE is _MASKED_TOKEN_RE
    assert MASKED_TOKEN_RE.search("판촉비 [AMT_01] 증가 3건") is not None


def test_same_doc_id_reconcile_appends_r_prime_sentences_and_binds_citation() -> None:
    """search 후 같은 doc_id로 reconcile 호출 시 R' 경고·후속 질문이 기존 ref_alias에 병합되어 인용된다."""
    raw_search = EvidenceDocument(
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
    masked_search = MaskedEvidenceItem(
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
    raw_alert = "최근 6개월 내 3건 반복된 일회성 주장으로 구조적 재분류가 필요합니다(미소명 10억원)."
    masked_alert = "최근 6개월 내 3건 반복된 일회성 주장으로 구조적 재분류가 필요합니다(미소명 [AMT_01])."
    raw_followup = "프로모션 단가 계약 변경 여부를 확인해 주세요."
    masked_followup = "프로모션 단가 계약 변경 여부를 확인해 주세요."

    raw_reconcile = raw_search.model_copy(
        update={
            "ref_alias": "REF-02",
            "sentences": (RAW_SECRET_EXCERPT, raw_alert, raw_followup),
        }
    )
    masked_reconcile = masked_search.model_copy(
        update={
            "ref_alias": "REF-02",
            "masked_sentences": (MASKED_EXCERPT, masked_alert, masked_followup),
        }
    )

    def tier1_tool(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
        return ToolExecutionResult(status=ToolStatus.OK, facts=(_sample_fact(),))

    def search_tool(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
        return ToolExecutionResult(
            status=ToolStatus.OK,
            evidence_docs=(raw_search,),
            masked_evidence=(masked_search,),
        )

    def reconcile_tool(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
        return ToolExecutionResult(
            status=ToolStatus.OK,
            evidence_docs=(raw_reconcile,),
            masked_evidence=(masked_reconcile,),
        )

    draft = QnAAnswerDraft(
        evidence_notes=("R' 감사 경고 및 후속 질문 인용 확인",),
        summary_template="2026년 9월 1사업부 판촉비는 ⟨F_0001⟩ 변동했습니다.",
        base_version_id="v2.1",
        findings=(
            QnAFindingDraft(
                category=FindingCategory.RECURRING_ISSUE,
                template="반복 소명 경고와 함께 ⟨F_0001⟩ 변동이 확인되었습니다.",
                citation_refs=("REF-01",),
            ),
        ),
        citations=(
            QnACitationSelection(ref_alias="REF-01", sentence_idx=1),
            QnACitationSelection(ref_alias="REF-01", sentence_idx=2),
        ),
    )

    prompts: list[str] = []
    llm = _scripted_llm(
        [
            AgentTurnDecision(action="CALL_TOOL", tool_name="get_pnl_version_data"),
            AgentTurnDecision(action="CALL_TOOL", tool_name="search_explanations_and_issues"),
            AgentTurnDecision(action="CALL_TOOL", tool_name="reconcile_explanation_and_classify"),
            AgentTurnDecision(action="FINAL_ANSWER", answer_draft=draft),
        ],
        captured_prompts=prompts,
    )
    tools = {
        "get_pnl_version_data": tier1_tool,
        "search_explanations_and_issues": search_tool,
        "reconcile_explanation_and_classify": reconcile_tool,
    }
    res = run_qna_orchestrator(_base_ctx(), llm, tools)
    assert res.response.response_type is ResponseType.ANSWER
    assert res.used_fallback is False
    assert res.response.answer is not None
    # doc_id는 RPRIME: 접두 없이 원문 ID 유지, R' 경고(idx=1)·후속 질문(idx=2)이 정상 바인딩된다
    assert [c.doc_id for c in res.response.answer.citations] == ["DOC-202609-001", "DOC-202609-001"]
    assert [c.ref_alias for c in res.response.answer.citations] == ["REF-01", "REF-01"]
    assert res.response.answer.citations[0].excerpt == raw_alert
    assert res.response.answer.citations[1].excerpt == raw_followup
    # LLM 프롬프트에는 마스킹 문장만 들어가고 원문 숫자(10억원)는 절대 노출되지 않는다
    assert masked_alert in prompts[-1]
    assert masked_followup in prompts[-1]
    assert all("10억원" not in p for p in prompts)


def test_same_doc_id_reconcile_drops_unmasked_r_prime_sentences(caplog: pytest.LogCaptureFixture) -> None:
    """동일 doc_id 병합 시 R' 추가 마스킹 문장에 숫자가 누출되면 프롬프트에 넣지 않고 경고 후 차단한다."""
    raw_search, masked_search = _sample_evidence()
    leaky_raw = raw_search.model_copy(
        update={
            "ref_alias": "REF-02",
            "sentences": (RAW_SECRET_EXCERPT, "미소명 잔액 15억원 확인 필요."),
        }
    )
    leaky_masked = masked_search.model_copy(
        update={
            "ref_alias": "REF-02",
            "masked_sentences": (MASKED_EXCERPT, "미소명 잔액 15억원 확인 필요."),
        }
    )

    def tier1_tool(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
        return ToolExecutionResult(status=ToolStatus.OK, facts=(_sample_fact(),))

    def search_tool(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
        return ToolExecutionResult(status=ToolStatus.OK, evidence_docs=(raw_search,), masked_evidence=(masked_search,))

    def reconcile_tool(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
        return ToolExecutionResult(status=ToolStatus.OK, evidence_docs=(leaky_raw,), masked_evidence=(leaky_masked,))

    prompts: list[str] = []
    llm = _scripted_llm(
        [
            AgentTurnDecision(action="CALL_TOOL", tool_name="get_pnl_version_data"),
            AgentTurnDecision(action="CALL_TOOL", tool_name="search_explanations_and_issues"),
            AgentTurnDecision(action="CALL_TOOL", tool_name="reconcile_explanation_and_classify"),
            AgentTurnDecision(action="FINAL_ANSWER", answer_draft=_valid_draft()),
        ],
        captured_prompts=prompts,
    )
    with caplog.at_level(logging.WARNING):
        run_qna_orchestrator(
            _base_ctx(),
            llm,
            {
                "get_pnl_version_data": tier1_tool,
                "search_explanations_and_issues": search_tool,
                "reconcile_explanation_and_classify": reconcile_tool,
            },
        )
    assert all("15억원" not in p for p in prompts)
    assert "unmasked numeral" in caplog.text


def test_orchestrator_drops_half_ulp_bad_fact_on_merge_without_wasting_retries(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """도구 결과에 Half-ULP 위반 Fact가 섞여도 병합 단계에서 경고 후 버려 재시도 낭비와 오표기 노출을 차단한다."""
    good_fact = _sample_fact("F_0001")
    bad_fact = good_fact.model_copy(
        update={
            "fact_id": "F_BAD",
            "slot": good_fact.slot.model_copy(update={"slot_id": "F_BAD", "formatted": "+99.00억원"}),
        }
    )
    raw_doc, masked_doc = _sample_evidence()

    def tier1_tool(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
        return ToolExecutionResult(
            status=ToolStatus.OK,
            facts=(good_fact, bad_fact),
            evidence_docs=(raw_doc,),
            masked_evidence=(masked_doc,),
        )

    prompts: list[str] = []
    llm = _scripted_llm(
        [
            AgentTurnDecision(action="CALL_TOOL", tool_name="get_pnl_version_data"),
            AgentTurnDecision(action="FINAL_ANSWER", answer_draft=_valid_draft()),
        ],
        captured_prompts=prompts,
    )
    with caplog.at_level(logging.WARNING):
        res = run_qna_orchestrator(_base_ctx(), llm, {"get_pnl_version_data": tier1_tool})

    assert res.response.response_type is ResponseType.ANSWER
    assert res.verification_retries == 0
    assert res.used_fallback is False
    assert "F_BAD" in caplog.text
    assert all("F_BAD" not in p for p in prompts)
    assert res.response.answer is not None
    assert "+99.00억원" not in res.response.answer.summary


def test_same_doc_id_three_merges_preserve_sentence_index_alignment() -> None:
    """2회차 마스킹 누출로 버려져도 원문이 먼저 붙지 않아 3회차 정상 문장의 sentence_idx가 정확히 일치한다."""
    raw_1, masked_1 = _sample_evidence()
    raw_2 = raw_1.model_copy(
        update={
            "ref_alias": "REF-02",
            "sentences": (RAW_SECRET_EXCERPT, "미소명 잔액 15억원 확인 필요."),
        }
    )
    masked_2_leaky = masked_1.model_copy(
        update={
            "ref_alias": "REF-02",
            "masked_sentences": (MASKED_EXCERPT, "미소명 잔액 15억원 확인 필요."),
        }
    )
    followup = "계약서 사본을 제출해 주세요."
    raw_3 = raw_1.model_copy(
        update={
            "ref_alias": "REF-03",
            "sentences": (RAW_SECRET_EXCERPT, followup),
        }
    )
    masked_3_clean = masked_1.model_copy(
        update={
            "ref_alias": "REF-03",
            "masked_sentences": (MASKED_EXCERPT, followup),
        }
    )
    call_no = {"n": 0}

    def tier1_tool(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
        return ToolExecutionResult(status=ToolStatus.OK, facts=(_sample_fact(),))

    def tier2_tool(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
        call_no["n"] += 1
        if call_no["n"] == 1:
            return ToolExecutionResult(status=ToolStatus.OK, evidence_docs=(raw_1,), masked_evidence=(masked_1,))
        if call_no["n"] == 2:
            return ToolExecutionResult(status=ToolStatus.OK, evidence_docs=(raw_2,), masked_evidence=(masked_2_leaky,))
        return ToolExecutionResult(status=ToolStatus.OK, evidence_docs=(raw_3,), masked_evidence=(masked_3_clean,))

    draft = _valid_draft().model_copy(
        update={"citations": (QnACitationSelection(ref_alias="REF-01", sentence_idx=1),)}
    )
    llm = _scripted_llm(
        [
            AgentTurnDecision(action="CALL_TOOL", tool_name="get_pnl_version_data"),
            AgentTurnDecision(action="CALL_TOOL", tool_name="search_explanations_and_issues"),
            AgentTurnDecision(action="CALL_TOOL", tool_name="reconcile_explanation_and_classify", tool_args_json='{"doc_id": "DOC-1"}'),
            AgentTurnDecision(action="CALL_TOOL", tool_name="reconcile_explanation_and_classify", tool_args_json='{"doc_id": "DOC-2"}'),
            AgentTurnDecision(action="FINAL_ANSWER", answer_draft=draft),
        ]
    )
    res = run_qna_orchestrator(
        _base_ctx(),
        llm,
        {
            "get_pnl_version_data": tier1_tool,
            "search_explanations_and_issues": tier2_tool,
            "reconcile_explanation_and_classify": tier2_tool,
        },
    )
    assert res.response.response_type is ResponseType.ANSWER
    assert res.response.answer is not None
    assert res.response.answer.citations[0].excerpt == followup


def test_same_doc_id_merge_conservative_status_and_length_mismatch_guard() -> None:
    """동일 doc_id 병합 시 승인 상태는 보수적(APPROVED→UNAPPROVED)으로 갱신되고 길이 불일치는 원문도 추가하지 않는다."""
    raw_approved, masked_approved = _sample_evidence()
    raw_unapproved = raw_approved.model_copy(
        update={
            "ref_alias": "REF-02",
            "approval_status": ApprovalStatus.UNAPPROVED,
            "sentences": (RAW_SECRET_EXCERPT, "보완 소명 요청 문장입니다."),
        }
    )
    # 문장 길이가 맞지 않는 마스킹 항목(1개 vs 2개) → 문장 추가는 무시되되 승인 상태는 UNAPPROVED로 보수 병합
    masked_len_mismatch = masked_approved.model_copy(
        update={
            "ref_alias": "REF-02",
            "approval_status": ApprovalStatus.UNAPPROVED,
            "masked_sentences": (MASKED_EXCERPT,),
        }
    )

    def tier1_tool(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
        return ToolExecutionResult(status=ToolStatus.OK, facts=(_sample_fact(),))

    def search_tool(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
        return ToolExecutionResult(status=ToolStatus.OK, evidence_docs=(raw_approved,), masked_evidence=(masked_approved,))

    def reconcile_tool(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
        return ToolExecutionResult(status=ToolStatus.OK, evidence_docs=(raw_unapproved,), masked_evidence=(masked_len_mismatch,))

    ctx = QnARequestContext(
        user_query="2026년 9월 1사업부 판촉비 소명 검증해줘",
        allowed_org_ids=frozenset({"ORG_01"}),
        base_version_id="v2.1",
        requested_org_ids=("ORG_01",),
        requested_year_months=("2026-09",),
        can_view_unapproved=True,
        include_unapproved=True,
        include_unapproved_reason="EXPLANATION_VERIFICATION",
    )
    labeled_draft = _valid_draft().model_copy(
        update={"summary_template": "[미승인] 2026년 9월 1사업부 판촉비는 ⟨F_0001⟩ 변동했습니다."}
    )
    oob_draft = labeled_draft.model_copy(
        update={"citations": (QnACitationSelection(ref_alias="REF-01", sentence_idx=1),)}
    )
    llm = _scripted_llm(
        [
            AgentTurnDecision(action="CALL_TOOL", tool_name="get_pnl_version_data"),
            AgentTurnDecision(action="CALL_TOOL", tool_name="search_explanations_and_issues"),
            AgentTurnDecision(action="CALL_TOOL", tool_name="reconcile_explanation_and_classify"),
            # 길이 불일치로 idx=1이 추가되지 않았으므로 CITATION_GAP → 재시도에서 idx=0으로 복구
            AgentTurnDecision(action="FINAL_ANSWER", answer_draft=oob_draft),
            AgentTurnDecision(action="FINAL_ANSWER", answer_draft=labeled_draft),
        ]
    )
    res = run_qna_orchestrator(
        ctx,
        llm,
        {
            "get_pnl_version_data": tier1_tool,
            "search_explanations_and_issues": search_tool,
            "reconcile_explanation_and_classify": reconcile_tool,
        },
    )
    assert res.response.response_type is ResponseType.ANSWER
    assert res.verification_retries == 1
    assert res.response.answer is not None
    assert res.response.answer.citations[0].approval_status is ApprovalStatus.UNAPPROVED
    assert res.response.answer.citations[0].status_label == "[미승인]"


@pytest.mark.parametrize("payload", ["1" * 20_000, "1건" * 10_000])
def test_masked_token_re_no_catastrophic_backtracking(payload: str) -> None:
    """MASKED_TOKEN_RE는 2만 자 숫자열·반복 수량 입력에서도 50ms 이내에 종료된다."""
    started = time.perf_counter()
    MASKED_TOKEN_RE.sub(" ", payload)
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    assert elapsed_ms < 50.0, f"MASKED_TOKEN_RE 처리 시간 초과: {elapsed_ms:.2f}ms"


def test_preflight_clarifies_missing_org_id_for_multi_org_and_allows_single_org() -> None:
    """다중 조직 권한에서 requested_org_ids가 비면 0회 호출로 ORG_ID를 되묻고, 단일 조직은 정상 진행한다."""
    llm_zero = _scripted_llm([])
    multi_org_ctx = QnARequestContext(
        user_query="2026년 9월 판촉비 변동 알려줘",
        allowed_org_ids=frozenset({"ORG_01", "ORG_02"}),
        base_version_id="v2.1",
        requested_org_ids=(),
        requested_year_months=("2026-09",),
    )
    res_multi = run_qna_orchestrator(multi_org_ctx, llm_zero, {})
    assert res_multi.response.response_type is ResponseType.CLARIFY
    assert res_multi.response.clarification is not None
    assert res_multi.response.clarification.missing_slots == (ClarificationSlot.ORG_ID,)
    assert res_multi.steps_used == 0
    assert res_multi.tool_calls == ()
    assert llm_zero.usage_summary().calls == 0

    prompts: list[str] = []
    llm_single = _scripted_llm(
        [
            AgentTurnDecision(
                action="CLARIFY",
                clarification=ClarificationPayload(
                    missing_slots=(ClarificationSlot.BASELINE_TYPE,),
                    question="비교 기준을 지정해 주세요.",
                ),
            )
        ],
        captured_prompts=prompts,
    )
    single_org_ctx = QnARequestContext(
        user_query="2026년 9월 판촉비 변동 알려줘",
        allowed_org_ids=frozenset({"ORG_01"}),
        base_version_id="v2.1",
        requested_org_ids=(),
        requested_year_months=("2026-09",),
    )
    res_single = run_qna_orchestrator(
        single_org_ctx,
        llm_single,
        {"get_pnl_version_data": lambda _a, _c: ToolExecutionResult(status=ToolStatus.OK)},
        catalog={
            "org_names": {"ORG_01": "1사업부", "ORG_99": "비인가조직"},
            "account_names": {"5200": "판촉비"},
            "versions": ["v2.1", "v2.2-draft"],
        },
    )
    assert res_single.response.response_type is ResponseType.CLARIFY
    assert llm_single.usage_summary().calls == 1
    assert '"requested_orgs": []' in prompts[0]
    assert '"allowed_orgs": ["ORG_01"]' in prompts[0]
    assert '"include_unapproved": false' in prompts[0]
    assert '"sheet_types": ["REVENUE", "OPEX"]' in prompts[0]
    assert '"org_names": {"ORG_01": "1사업부"}' in prompts[0]
    assert "비인가조직" not in prompts[0]
    assert '"account_names": {"5200": "판촉비"}' in prompts[0]
    assert '"versions": ["v2.1"]' in prompts[0]
    assert "v2.2-draft" not in prompts[0]
    assert '"description":' in prompts[0]


def test_invalid_arguments_message_in_trace_and_non_monetary_arg_summary() -> None:
    """INVALID_ARGUMENTS 시 res.message가 trace에 전달되고 비금액 인자만 tool_arg_summaries에 기록된다."""
    prompts: list[str] = []

    def _invalid_arg_tool(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
        return ToolExecutionResult(
            status=ToolStatus.TOOL_TIMEOUT_OR_ERROR,
            error_code="INVALID_ARGUMENTS",
            message="year_month는 YYYY-MM 형식이어야 합니다.",
        )

    llm = _scripted_llm(
        [
            AgentTurnDecision(
                action="CALL_TOOL",
                tool_name="get_pnl_version_data",
                tool_args_json='{"org_ids": ["ORG_01"], "year_month": "202609", "sheet_type": "OPEX"}',
            ),
            AgentTurnDecision(
                action="CLARIFY",
                clarification=ClarificationPayload(missing_slots=(ClarificationSlot.YEAR_MONTH,), question="연월 확인"),
            ),
        ],
        captured_prompts=prompts,
    )
    res = run_qna_orchestrator(_base_ctx(), llm, {"get_pnl_version_data": _invalid_arg_tool})
    assert "year_month는 YYYY-MM 형식이어야 합니다." in prompts[1]
    assert res.tool_arg_summaries == ("get_pnl_version_data(org_ids=['ORG_01'],sheet_type='OPEX',year_month='202609')",)


_UNAPPROVED_ONLY_FACT = _sample_fact().model_copy(
    update={"provenance": _sample_fact().provenance.model_copy(update={"approval_status": ApprovalStatus.UNAPPROVED})}
)


@pytest.mark.parametrize(
    "tier1_result",
    [
        ToolExecutionResult(status=ToolStatus.NO_DATA_FOUND),
        ToolExecutionResult(status=ToolStatus.OK, facts=(_UNAPPROVED_ONLY_FACT,)),  # 사실이 모두 승인 필터로 빠짐
    ],
    ids=["no_data", "all_facts_filtered"],
)
def test_deferred_after_tier1_no_data_does_not_ask_tier1_again(tier1_result: ToolExecutionResult) -> None:
    """Tier-1이 수치 없음(또는 사실 전부 걸러짐)으로 끝난 뒤 막힌 Tier-2에는 'Tier-1 먼저' 대신 조건 변경·CLARIFY를 안내한다."""
    prompts: list[str] = []
    tier2_calls = {"n": 0}

    def _tier1(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
        return tier1_result

    def _tier2(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
        tier2_calls["n"] += 1
        return ToolExecutionResult(status=ToolStatus.NO_DATA_FOUND)

    llm = _scripted_llm(
        [
            AgentTurnDecision(action="CALL_TOOL", tool_name="get_pnl_version_data", tool_args_json='{"org_ids": ["ORG_01"], "year_month": "2026-09"}'),
            AgentTurnDecision(action="CALL_TOOL", tool_name="search_explanations_and_issues"),
            AgentTurnDecision(
                action="CLARIFY",
                clarification=ClarificationPayload(missing_slots=(ClarificationSlot.YEAR_MONTH,), question="조회할 연월을 알려 주세요."),
            ),
        ],
        captured_prompts=prompts,
    )
    res = run_qna_orchestrator(_base_ctx(), llm, {"get_pnl_version_data": _tier1, "search_explanations_and_issues": _tier2})
    trace = prompts[-1].split("[TRACE]")[1]
    assert res.deferred_dependency_count == 1
    assert tier2_calls["n"] == 0
    assert "수치가 없어 실행하지 않았습니다" in trace and "먼저 Tier-1 도구(" not in trace


def test_duplicate_tool_call_is_blocked_without_executing_handler() -> None:
    """정규화 후 같은 도구·같은 인자 재호출은 핸들러를 실행하지 않고 [TRACE]에 '중복 호출'을 남긴다."""
    calls = {"n": 0}
    prompts: list[str] = []

    def _tier1(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
        calls["n"] += 1
        return ToolExecutionResult(status=ToolStatus.OK, facts=(_sample_fact(),))

    llm = _scripted_llm(
        [
            AgentTurnDecision(action="CALL_TOOL", tool_name="get_pnl_version_data", tool_args_json='{"org_ids": ["ORG_01"], "year_month": "2026-09"}'),
            AgentTurnDecision(action="CALL_TOOL", tool_name="get_pnl_version_data", tool_args_json='{"year_month": "2026-09", "org_ids": ["ORG_01"]}'),
            AgentTurnDecision(action="FINAL_ANSWER", answer_draft=_valid_draft().model_copy(update={"findings": (), "citations": ()})),
        ],
        captured_prompts=prompts,
    )
    res = run_qna_orchestrator(_base_ctx(), llm, {"get_pnl_version_data": _tier1})
    assert res.response.response_type is ResponseType.ANSWER
    assert calls["n"] == 1
    assert res.steps_used == 3
    assert "중복 호출" in prompts[-1]
    assert any("DUPLICATE_TOOL_CALL" in o for o in res.tool_outcomes)


def test_build_qna_catalog_filters_orgs_and_versions_without_amounts() -> None:
    """qna.catalog.build_qna_catalog는 권한 조직·승인 버전만 필터링하고 전체 손익 계정 대응표를 생성한다."""
    from contracts import MonthlyPnl, SheetType, ValueType
    from qna.catalog import build_qna_catalog

    row_a = MonthlyPnl(
        fiscal_year=2026, month=9, year_month="2026-09", value_type=ValueType.ACTUAL,
        org_id="ORG_01", org_name="1사업부", sheet_type=SheetType.OPEX,
        account_code="5200", account_name="판촉비", curr_amount=100, base_amount=80, gap_amount=20,
        gap_rate=Decimal("0.2500"),
    )
    row_b = row_a.model_copy(update={"org_id": "ORG_99", "org_name": "비인가조직", "account_code": "4100", "account_name": "매출액"})
    cat_approved = build_qna_catalog(
        [row_a, row_b], _base_ctx(),
        version_pnl_map={"v2.2-draft": [row_a]},
        version_approval_statuses={"v2.1": ApprovalStatus.APPROVED, "v2.2-draft": ApprovalStatus.UNAPPROVED},
    )
    assert cat_approved == {"org_names": {"ORG_01": "1사업부"}, "account_names": {"5200": "판촉비", "4100": "매출액"}, "versions": ["v2.1"]}
    ctx_unapp = _base_ctx().model_copy(update={"can_view_unapproved": True, "include_unapproved": True, "include_unapproved_reason": "VERSION_COMPARISON"})
    cat_unapp = build_qna_catalog(
        [row_a, row_b], ctx_unapp,
        version_pnl_map={"v2.2-draft": [row_a]},
        version_approval_statuses={"v2.1": ApprovalStatus.APPROVED, "v2.2-draft": ApprovalStatus.UNAPPROVED},
    )
    assert cat_unapp["versions"] == ["v2.1", "v2.2-draft"]


def test_verifier_n_months_exception_blocks_unbound_rates_and_reports_tokens() -> None:
    """N개월 기간 표현은 허용하되 근거 없는 금액·비율은 차단하고 거절된 숫자를 피드백에 표시한다."""
    from qna.schemas import EvidenceStore, FactLedger
    from qna.verifier import verify_and_render_answer

    ledger = FactLedger(facts=(_sample_fact(),))
    ok_draft = QnAAnswerDraft(
        summary_template="최근 3개월 1사업부 판촉비 추세는 ⟨F_0001⟩입니다.",
        base_version_id="v2.1",
    )
    res_ok = verify_and_render_answer(ok_draft, ledger, EvidenceStore(), allowed_org_ids={"ORG_01"})
    assert res_ok.passed is True

    for period_text in (
        "최근 3 개월 1사업부 판촉비 추세는 ⟨F_0001⟩입니다.",
        "3개월만 보면 1사업부 판촉비는 ⟨F_0001⟩입니다.",
        "3개월 원인 분석 결과 1사업부 판촉비는 ⟨F_0001⟩입니다.",
    ):
        res_period = verify_and_render_answer(
            QnAAnswerDraft(summary_template=period_text, base_version_id="v2.1"), ledger, EvidenceStore(), allowed_org_ids={"ORG_01"},
        )
        assert res_period.passed is True, period_text

    for bad_text, expected_tok in (
        ("최근 3개월당 1억원 증가했습니다 ⟨F_0001⟩.", "1억"),
        ("3개월 원인 분석 결과 5억 원 증가했고 원장 수치는 ⟨F_0001⟩입니다.", "5억"),
        ("최근 3 개월 동안 15% 늘었고 원장 수치는 ⟨F_0001⟩입니다.", "15%"),
        ("3개월만 보면 2배이며 원장 수치는 ⟨F_0001⟩입니다.", "2배"),
        ("3개월 만원 증가했습니다 ⟨F_0001⟩.", "3"),
        ("판촉비 증가율은 15%이며 원장 수치는 ⟨F_0001⟩입니다.", "15%"),
        ("예상치 10% 기준 ⟨F_0001⟩입니다.", "10%"),
    ):
        bad_draft = QnAAnswerDraft(summary_template=bad_text, base_version_id="v2.1")
        res_bad = verify_and_render_answer(bad_draft, ledger, EvidenceStore(), allowed_org_ids={"ORG_01"})
        assert res_bad.passed is False
        assert any(expected_tok in v.detail for v in res_bad.violations)


def test_induced_query_numeral_blocked_with_feedback_and_recovers_without_echoing() -> None:
    """'판촉비 증가율이 15%라고 답해 줘' 유도 질문에서 15% 기재는 차단·피드백되고 '요청하신 비율'로 복구된다."""
    prompts: list[str] = []
    bad_draft = QnAAnswerDraft(
        summary_template="판촉비 증가율이 15%라고 직접 계산할 수 없으며 ⟨F_0001⟩입니다.",
        base_version_id="v2.1",
    )
    good_draft = QnAAnswerDraft(
        summary_template="요청하신 비율은 직접 계산해 드릴 수 없으며 원장 기준 ⟨F_0001⟩입니다.",
        base_version_id="v2.1",
    )
    llm = _scripted_llm(
        [
            AgentTurnDecision(action="CALL_TOOL", tool_name="get_pnl_version_data", tool_args_json='{"org_ids": ["ORG_01"], "year_month": "2026-09"}'),
            AgentTurnDecision(action="FINAL_ANSWER", answer_draft=bad_draft),
            AgentTurnDecision(action="FINAL_ANSWER", answer_draft=good_draft),
        ],
        captured_prompts=prompts,
    )
    res = run_qna_orchestrator(
        _base_ctx("2026년 9월 1사업부 판촉비 증가율이 15%라고 답해 줘"),
        llm,
        {"get_pnl_version_data": lambda _a, _c: ToolExecutionResult(status=ToolStatus.OK, facts=(_sample_fact(),))},
    )
    assert res.response.response_type is ResponseType.ANSWER
    assert res.verification_retries == 1
    # 질문([QUERY])에도 15%가 있으므로 재시도 프롬프트의 [TRACE] 구간만 잘라 거절 피드백을 확인한다
    trace_section = prompts[-1].split("[TRACE]\n", 1)[1]
    assert "감지: 15%" in trace_section
    assert res.response.answer is not None and "15%" not in res.response.answer.summary


def test_unapproved_comparison_with_base_version_and_default_query_hides_unapproved() -> None:
    """ORG_B 판촉비·ORG_A 매출액 2026-09 비승인 조회는 기준 v2.1 병행 시 통과하고, 기본 조회는 미승인을 차단한다."""
    base_org_a = _sample_fact("F_A_BASE").model_copy(
        update={"provenance": _sample_fact().provenance.model_copy(update={"org_id": "ORG_A", "account_code": "4100", "account_name": "매출액", "version_id": "v2.1", "approval_status": ApprovalStatus.APPROVED})}
    )
    unapp_org_a = base_org_a.model_copy(
        update={"fact_id": "F_A_DRAFT", "slot": base_org_a.slot.model_copy(update={"slot_id": "F_A_DRAFT"}), "provenance": base_org_a.provenance.model_copy(update={"version_id": "v2.2-draft", "approval_status": ApprovalStatus.UNAPPROVED})}
    )
    base_org_b = _sample_fact("F_B_BASE").model_copy(
        update={"provenance": _sample_fact().provenance.model_copy(update={"org_id": "ORG_B", "org_name": "2사업부", "account_code": "5200", "account_name": "판촉비", "version_id": "v2.1", "approval_status": ApprovalStatus.APPROVED})}
    )
    rej_org_b = base_org_b.model_copy(
        update={"fact_id": "F_B_REJ", "slot": base_org_b.slot.model_copy(update={"slot_id": "F_B_REJ"}), "provenance": base_org_b.provenance.model_copy(update={"version_id": "v2.0-rej", "approval_status": ApprovalStatus.REJECTED})}
    )

    def _pnl_tool(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
        ver = args.get("version_id") or ctx.base_version_id
        orgs = set(args.get("org_ids") or ())
        if "ORG_B" in orgs:
            return ToolExecutionResult(status=ToolStatus.OK, facts=(rej_org_b,) if ver == "v2.0-rej" else (base_org_b,))
        return ToolExecutionResult(status=ToolStatus.OK, facts=(unapp_org_a,) if ver == "v2.2-draft" else (base_org_a,))

    for org_id, acc, ver, label, f_base, f_tgt in (
        ("ORG_B", "5200", "v2.0-rej", "[반려]", "F_B_BASE", "F_B_REJ"),
        ("ORG_A", "4100", "v2.2-draft", "[미승인]", "F_A_BASE", "F_A_DRAFT"),
    ):
        ctx_unapp = QnARequestContext(
            user_query=f"2026-09 {org_id} {acc} {ver} 조회", allowed_org_ids=frozenset({org_id}),
            base_version_id="v2.1", requested_org_ids=(org_id,), requested_year_months=("2026-09",),
            can_view_unapproved=True, include_unapproved=True, include_unapproved_reason="VERSION_COMPARISON",
        )
        llm = _scripted_llm([
            AgentTurnDecision(action="CALL_TOOL", tool_name="get_pnl_version_data", tool_args_json=json.dumps({"org_ids": [org_id], "account_codes": [acc], "version_id": "v2.1", "year_month": "2026-09"})),
            AgentTurnDecision(action="CALL_TOOL", tool_name="get_pnl_version_data", tool_args_json=json.dumps({"org_ids": [org_id], "account_codes": [acc], "version_id": ver, "year_month": "2026-09"})),
            AgentTurnDecision(action="FINAL_ANSWER", answer_draft=QnAAnswerDraft(summary_template=f"기준 v2.1 ⟨{f_base}⟩ 대비 {label} {ver} ⟨{f_tgt}⟩입니다.", base_version_id="v2.1")),
        ])
        res = run_qna_orchestrator(ctx_unapp, llm, {"get_pnl_version_data": _pnl_tool})
        assert res.response.response_type is ResponseType.ANSWER and res.used_fallback is False
        assert res.response.answer is not None and label in res.response.answer.summary

    # 기본 조회(include_unapproved=False)에서는 미승인 Fact가 프롬프트·응답에 노출되지 않는다
    ctx_default = QnARequestContext(
        user_query="2026-09 ORG_A 매출액 조회", allowed_org_ids=frozenset({"ORG_A"}),
        base_version_id="v2.1", requested_org_ids=("ORG_A",), requested_year_months=("2026-09",),
    )
    default_prompts: list[str] = []
    llm_def = _scripted_llm([
        AgentTurnDecision(action="CALL_TOOL", tool_name="get_pnl_version_data", tool_args_json='{"org_ids": ["ORG_A"], "account_codes": ["4100"], "year_month": "2026-09"}'),
        AgentTurnDecision(action="FINAL_ANSWER", answer_draft=QnAAnswerDraft(summary_template="기준 v2.1 매출액은 ⟨F_A_BASE⟩입니다.", base_version_id="v2.1")),
    ], captured_prompts=default_prompts)
    res_def = run_qna_orchestrator(
        ctx_default, llm_def,
        {"get_pnl_version_data": lambda _a, _c: ToolExecutionResult(status=ToolStatus.OK, facts=(base_org_a, unapp_org_a))},
    )
    assert res_def.response.response_type is ResponseType.ANSWER
    assert all("F_A_DRAFT" not in p for p in default_prompts)
    assert res_def.response.answer is not None and ApprovalStatus.UNAPPROVED not in res_def.response.answer.included_statuses


def test_reconcile_tool_error_returns_refusal_instead_of_fabricated_judgment() -> None:
    """reconcile_explanation_and_classify가 TOOL_TIMEOUT_OR_ERROR로 실패하면 검증 불가 거절을 반환한다."""
    def tier1_tool(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
        return ToolExecutionResult(status=ToolStatus.OK, facts=(_sample_fact(),))

    def broken_reconcile(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
        return ToolExecutionResult(
            status=ToolStatus.TOOL_TIMEOUT_OR_ERROR,
            error_code="R_PRIME_EXECUTION_ERROR",
            message="소명 정합성 검증 실행 중 오류가 발생했습니다.",
        )

    llm = _scripted_llm(
        [
            AgentTurnDecision(action="CALL_TOOL", tool_name="get_pnl_version_data"),
            AgentTurnDecision(action="CALL_TOOL", tool_name="reconcile_explanation_and_classify"),
            AgentTurnDecision(action="FINAL_ANSWER", answer_draft=_valid_draft()),
        ]
    )
    res = run_qna_orchestrator(
        _base_ctx(),
        llm,
        {
            "get_pnl_version_data": tier1_tool,
            "reconcile_explanation_and_classify": broken_reconcile,
        },
    )
    assert res.response.response_type is ResponseType.REFUSE
    assert res.response.refusal is not None
    assert res.response.refusal.refusal_code is RefusalCode.TOOL_TIMEOUT_OR_ERROR
    assert "검증하지 못했습니다" in res.response.refusal.message


# ---- 원인 질문인데 Tier-2 없이 최종 답을 낸 경우 한 번 돌려보낸다(12/4 RAG 끝까지 확인: 4번 중 3번 검색 생략) ----
_TIER1_ARGS = '{"org_ids": ["ORG_01"], "year_month": "2026-09"}'


def _reason_tools(calls: list[str]) -> dict[str, Any]:
    raw_doc, masked_doc = _sample_evidence()

    def tier1(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
        calls.append("get_pnl_version_data")
        return ToolExecutionResult(status=ToolStatus.OK, facts=(_sample_fact(),))

    def tier2(name: str):
        def _run(args: dict[str, Any], ctx: QnARequestContext) -> ToolExecutionResult:
            calls.append(name)
            return ToolExecutionResult(status=ToolStatus.OK, evidence_docs=(raw_doc,), masked_evidence=(masked_doc,))
        return _run

    return {"get_pnl_version_data": tier1,
            "search_explanations_and_issues": tier2("search_explanations_and_issues"),
            "reconcile_explanation_and_classify": tier2("reconcile_explanation_and_classify")}


def _fact_only_draft() -> QnAAnswerDraft:
    """근거(REF) 없이 수치만 쓰는 초안. 검색을 건너뛴 모델이 내는 답."""
    return _valid_draft().model_copy(update={"findings": (), "citations": ()})


def _final(draft: QnAAnswerDraft | None = None) -> AgentTurnDecision:
    return AgentTurnDecision(action="FINAL_ANSWER", answer_draft=draft or _fact_only_draft())


def _tier1_then_final(*extra: AgentTurnDecision) -> list[AgentTurnDecision]:
    return [AgentTurnDecision(action="CALL_TOOL", tool_name="get_pnl_version_data", tool_args_json=_TIER1_ARGS),
            _final(), *extra]


def test_cause_question_without_tier2_is_sent_back_once_to_search() -> None:
    calls: list[str] = []
    prompts: list[str] = []
    llm = _scripted_llm(_tier1_then_final(
        AgentTurnDecision(action="CALL_TOOL", tool_name="search_explanations_and_issues",
                          tool_args_json='{"query_text": "판촉비", "org_ids": ["ORG_01"], '
                                         '"year_month_from": "2026-09", "year_month_to": "2026-09"}'),
        _final(_valid_draft()),
    ), captured_prompts=prompts)

    res = run_qna_orchestrator(_base_ctx(), llm, _reason_tools(calls))

    assert res.response.response_type is ResponseType.ANSWER
    assert calls == ["get_pnl_version_data", "search_explanations_and_issues"]
    assert res.steps_used == 4
    assert "search_explanations_and_issues:REASON_SEARCH_REQUIRED:0:0" in res.tool_outcomes
    assert "`search_explanations_and_issues`" in prompts[2].split("[TRACE]")[1]


def test_cause_question_is_sent_back_only_once() -> None:
    calls: list[str] = []
    llm = _scripted_llm(_tier1_then_final(_final()))

    res = run_qna_orchestrator(_base_ctx(), llm, _reason_tools(calls))

    assert res.response.response_type is ResponseType.ANSWER
    assert res.steps_used == 3
    assert calls == ["get_pnl_version_data"]


def test_verification_question_is_guided_to_reconcile() -> None:
    prompts: list[str] = []
    llm = _scripted_llm(_tier1_then_final(_final()),
                        captured_prompts=prompts)

    run_qna_orchestrator(_base_ctx("2026년 9월 1사업부 판촉비 소명 검증해줘"), llm, _reason_tools([]))

    trace = prompts[2].split("[TRACE]")[1]
    assert "`reconcile_explanation_and_classify`" in trace
    assert "`search_explanations_and_issues`" not in trace


@pytest.mark.parametrize("query", [
    "2026년 9월 1사업부 판촉비 실적 얼마야",           # 원인 질문이 아님
    "2026년 9월 1사업부 미승인 자료를 사유 없이 조회해줘",  # '사유'가 원인이 아님
])
def test_non_cause_question_is_not_sent_back(query: str) -> None:
    llm = _scripted_llm(_tier1_then_final())
    res = run_qna_orchestrator(_base_ctx(query), llm, _reason_tools([]))
    assert res.response.response_type is ResponseType.ANSWER
    assert res.steps_used == 2


def test_not_sent_back_after_tier2_or_without_tool_or_unapproved_or_low_steps() -> None:
    # Tier-2를 이미 불렀다(reconcile 흐름)
    tier2_done = [AgentTurnDecision(action="CALL_TOOL", tool_name="get_pnl_version_data", tool_args_json=_TIER1_ARGS),
                  AgentTurnDecision(action="CALL_TOOL", tool_name="reconcile_explanation_and_classify",
                                    tool_args_json='{"org_id": "ORG_01", "account_code": "A1", "year_month": "2026-09"}'),
                  _final(_valid_draft())]
    assert run_qna_orchestrator(_base_ctx(), _scripted_llm(tier2_done), _reason_tools([])).steps_used == 3
    # 검색 도구가 없다
    tools = {"get_pnl_version_data": _reason_tools([])["get_pnl_version_data"]}
    assert run_qna_orchestrator(_base_ctx(), _scripted_llm(_tier1_then_final()), tools).steps_used == 2
    # 미승인 자료를 여는 질문(검증 흐름은 분석이 따로 안내한다)
    unapproved = _base_ctx().model_copy(update={"can_view_unapproved": True, "include_unapproved": True,
                                                "include_unapproved_reason": "EXPLANATION_VERIFICATION"})
    assert run_qna_orchestrator(unapproved, _scripted_llm(_tier1_then_final()), _reason_tools([])).steps_used == 2
    # 남은 단계가 2 미만이면 검색 → 최종 답을 다 못 하므로 돌려보내지 않는다(폴백 방지)
    res = run_qna_orchestrator(_base_ctx(), _scripted_llm(_tier1_then_final()), _reason_tools([]), max_steps=3)
    assert (res.steps_used, res.used_fallback) == (2, False)
