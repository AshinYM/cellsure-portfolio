"""공용 LLM 래퍼(llm_client.py) 단위 테스트 — OPENAI_API_KEY 없이 100% Mock 통과."""
from __future__ import annotations

import logging
from decimal import Decimal
from types import SimpleNamespace

import pytest
from pydantic import BaseModel, ConfigDict

from llm_client import (
    DEFAULT_MAX_LLM_CALLS,
    LLMBudgetExceeded,
    LLMClient,
    MODEL_PRICING_PER_1M_USD,
)


class _DummyOutput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    label: str


def test_pricing_table_contains_candidate_models() -> None:
    for model in ("gpt-4o-mini", "gpt-4o", "text-embedding-3-small", "text-embedding-3-large"):
        assert model in MODEL_PRICING_PER_1M_USD


def test_mock_embed_texts_batch_and_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    client = LLMClient(use_mock=True)

    assert client.embed_texts([]) == []
    assert client.usage_summary().calls == 0

    vectors = client.embed_texts(["추석 프로모션", "신규 요금제 광고"])
    assert len(vectors) == 2
    assert len(vectors[0]) == len(vectors[1]) == 16
    assert client.usage_summary().calls == 1


def test_mock_call_structured_and_usage(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    def _handler(prompt: str, response_model: type[BaseModel], system_prompt: str | None) -> BaseModel:
        assert "소명" in prompt
        return response_model.model_validate({"label": "OK"})

    client = LLMClient(use_mock=True, mock_structured=_handler)
    result = client.call_structured("소명 텍스트", _DummyOutput, system_prompt="시스템 지시")
    assert result == _DummyOutput(label="OK")
    summary = client.usage_summary()
    assert summary.calls == 1
    assert summary.prompt_tokens > 0
    assert summary.estimated_cost_usd >= Decimal("0")


def test_call_cap_raises_budget_exceeded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    client = LLMClient(use_mock=True, max_calls=2)
    client.embed_texts(["a"])
    client.embed_texts(["b"])
    with pytest.raises(LLMBudgetExceeded, match="호출 상한 초과"):
        client.embed_texts(["c"])


def test_cost_cap_raises_budget_exceeded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    client = LLMClient(
        use_mock=True,
        llm_model="gpt-4o",
        max_estimated_cost_usd=Decimal("0.000001"),
        mock_structured=lambda p, m, s: m.model_validate({"label": "OK"}),
    )
    with pytest.raises(LLMBudgetExceeded, match="추정 비용 상한 초과"):
        client.call_structured("긴 입력 " * 200, _DummyOutput)


def test_dry_run_guard_for_over_10_live_calls() -> None:
    live_client = LLMClient(use_mock=False, max_calls=DEFAULT_MAX_LLM_CALLS)
    with pytest.raises(LLMBudgetExceeded, match="사전 확인"):
        live_client.check_dry_run(input_count=15, expected_calls=12, confirm_over_threshold=False)

    info = live_client.check_dry_run(input_count=15, expected_calls=12, confirm_over_threshold=True)
    assert info["requires_confirmation"] is True

    with pytest.raises(LLMBudgetExceeded, match="상한"):
        live_client.check_dry_run(input_count=25, expected_calls=25, confirm_over_threshold=True)


def test_transient_retry_counts_against_call_budget() -> None:
    class _RateLimitError(RuntimeError):
        status_code = 429

    attempts = {"count": 0}

    def _create(**kwargs):
        attempts["count"] += 1
        if attempts["count"] < 3:
            raise _RateLimitError("rate limited")
        return SimpleNamespace(
            data=[SimpleNamespace(index=0, embedding=[0.5, 0.5])],
            usage=SimpleNamespace(prompt_tokens=10),
        )

    fake_openai = SimpleNamespace(embeddings=SimpleNamespace(create=_create))
    client = LLMClient(
        use_mock=False,
        max_calls=5,
        max_retries=2,
        openai_client=fake_openai,
        retry_backoff_seconds=0.0,
    )
    vectors = client.embed_texts(["재시도 테스트"])
    assert vectors == [[0.5, 0.5]]
    assert client.usage_summary().calls == 3


def test_log_summary_excludes_prompt_and_response_body(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    secret_prompt = "비밀_프롬프트_원문_절대_노출_금지"
    secret_output = "비밀_응답_본문_절대_노출_금지"

    client = LLMClient(
        use_mock=True,
        mock_structured=lambda p, m, s: m.model_validate({"label": secret_output}),
    )
    client.call_structured(secret_prompt, _DummyOutput)

    with caplog.at_level(logging.INFO, logger="llm_client"):
        client.log_summary()

    joined = "\n".join(rec.getMessage() for rec in caplog.records)
    assert "LLM usage summary:" in joined
    assert secret_prompt not in joined
    assert secret_output not in joined


def test_default_models_match_p1_confirmed_models(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENAI_LLM_MODEL", raising=False)
    monkeypatch.delenv("OPENAI_EMBEDDING_MODEL", raising=False)
    client = LLMClient(use_mock=True)
    assert client.llm_model == "gpt-4o"
    assert client.embedding_model == "text-embedding-3-large"
