"""4.6.6(CELL-191) QnA 운영 진입 헬퍼(`qna/service.py`) 단위 테스트."""
from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

import llm_client as llm_client_mod
from contracts import MonthlyPnl, SheetType, ValueType
from llm_client import DEFAULT_MAX_TOKENS, LLMBudgetExceeded, LLMClient
from qna import service as qna_service_mod
from qna.orchestrator import AgentTurnDecision, OrchestratorRunResult
from qna.schemas import (
    ClarificationPayload,
    ClarificationSlot,
    QnARequestContext,
    ResponseType,
)
from qna.service import QNA_DEFAULT_MAX_TOKENS, run_qna_request


def _base_ctx(query: str = "2026년 9월 1사업부 판촉비 변동 원인을 알려줘") -> QnARequestContext:
    return QnARequestContext(
        user_query=query,
        allowed_org_ids=frozenset({"ORG_01"}),
        base_version_id="v2.1",
        requested_org_ids=("ORG_01",),
        requested_year_months=("2026-09",),
    )


def _pnl_row(org_id: str, org_name: str, account_code: str = "5200", account_name: str = "판촉비") -> MonthlyPnl:
    return MonthlyPnl(
        fiscal_year=2026,
        month=9,
        year_month="2026-09",
        value_type=ValueType.ACTUAL,
        org_id=org_id,
        org_name=org_name,
        sheet_type=SheetType.OPEX,
        account_code=account_code,
        account_name=account_name,
        curr_amount=100,
        base_amount=80,
        gap_amount=20,
        gap_rate=Decimal("0.2500"),
    )


def _clarify_decision() -> AgentTurnDecision:
    return AgentTurnDecision(
        action="CLARIFY",
        clarification=ClarificationPayload(
            missing_slots=(ClarificationSlot.ACCOUNT_CODE,),
            question="조회할 계정을 지정해 주세요.",
        ),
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


def test_run_qna_request_injects_catalog_with_only_allowed_orgs() -> None:
    """run_qna_request는 비금액 대응표(catalog)를 주입해 권한 조직 이름만 프롬프트에 포함한다."""
    prompts: list[str] = []
    client = _scripted_llm([_clarify_decision()], captured_prompts=prompts)
    rows = [
        _pnl_row("ORG_01", "1사업부"),
        _pnl_row("ORG_99", "비인가조직", account_code="4100", account_name="매출액"),
    ]

    res = run_qna_request(
        _base_ctx(),
        monthly_pnl=rows,
        explanations=(),
        llm_client=client,
    )

    assert isinstance(res, OrchestratorRunResult)
    assert res.response.response_type is ResponseType.CLARIFY
    assert len(prompts) == 1
    assert '"org_names"' in prompts[0]
    assert '"ORG_01": "1사업부"' in prompts[0]
    assert "비인가조직" not in prompts[0]


def test_run_qna_request_applies_default_max_tokens_4000_when_client_omitted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """llm_client를 생략하면 max_tokens=4000으로 LLMClient를 생성한다."""
    created_kwargs: list[dict[str, Any]] = []

    class _FakeLLMClient:
        def __init__(self, **kwargs: Any) -> None:
            created_kwargs.append(kwargs)
            self._inner = _scripted_llm([_clarify_decision()])

        def call_structured(self, prompt: str, response_model: type[Any], *, system_prompt: str | None = None) -> Any:
            return self._inner.call_structured(prompt, response_model, system_prompt=system_prompt)

    monkeypatch.setattr(qna_service_mod, "LLMClient", _FakeLLMClient)

    res = run_qna_request(
        _base_ctx(),
        monthly_pnl=[_pnl_row("ORG_01", "1사업부")],
        explanations=(),
    )

    assert res.response.response_type is ResponseType.CLARIFY
    assert created_kwargs == [{"max_tokens": 4000}]


def test_run_qna_request_uses_injected_llm_client_without_recreating(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """llm_client를 넘기면 새 클라이언트를 만들지 않고 주입한 클라이언트로 호출한다."""
    def _fail_if_called(**kwargs: Any) -> Any:
        raise AssertionError("주입된 llm_client가 있을 때 LLMClient를 새로 생성하면 안 됩니다")

    monkeypatch.setattr(qna_service_mod, "LLMClient", _fail_if_called)
    client = _scripted_llm([_clarify_decision()])

    res = run_qna_request(
        _base_ctx(),
        monthly_pnl=[_pnl_row("ORG_01", "1사업부")],
        explanations=(),
        llm_client=client,
    )

    assert res.response.response_type is ResponseType.CLARIFY
    assert client.usage_summary().calls >= 1


def test_qna_default_max_tokens_constant_and_llm_client_default_preserved() -> None:
    """QNA_DEFAULT_MAX_TOKENS는 4000이고 llm_client.DEFAULT_MAX_TOKENS(2000)는 유지된다."""
    assert QNA_DEFAULT_MAX_TOKENS == 4000
    assert DEFAULT_MAX_TOKENS == 2000
    assert llm_client_mod.DEFAULT_MAX_TOKENS == 2000


def test_run_qna_request_propagates_llm_budget_exceeded() -> None:
    """Mock LLM이 LLMBudgetExceeded를 던지면 run_qna_request도 그대로 전파한다."""
    def _raise_budget(prompt: str, response_model: type[Any], system_prompt: str | None) -> Any:
        raise LLMBudgetExceeded("budget exceeded")

    client = LLMClient(use_mock=True, mock_structured=_raise_budget)

    with pytest.raises(LLMBudgetExceeded, match="budget exceeded"):
        run_qna_request(
            _base_ctx(),
            monthly_pnl=[_pnl_row("ORG_01", "1사업부")],
            explanations=(),
            llm_client=client,
        )
