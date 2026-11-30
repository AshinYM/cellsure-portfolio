"""공용 LLM 래퍼의 실제 OpenAI 호출 경로 시험 (AGENTS.md 2장 안전장치) — API 키·네트워크 없이 통과.

`LLMClient(openai_client=가짜)`로 SDK 자리에 가짜 객체를 넣어, Mock 모드가 건너뛰는 실호출 경로의
재시도·호출 상한·비용 상한·안전 거부·구조화 출력 검증을 확인한다. 실제 API는 한 번도 부르지 않는다.
"""
from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

import pytest
from pydantic import BaseModel, ConfigDict, ValidationError

import llm_client as llm_module
from llm_client import (
    DEFAULT_MAX_ESTIMATED_COST_USD,
    DEFAULT_MAX_LLM_CALLS,
    LLMBudgetExceeded,
    LLMClient,
    _is_transient_error,
)


class _Out(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    label: str


class _StatusError(RuntimeError):
    """SDK 오류처럼 status_code만 가진 가짜 오류."""

    def __init__(self, status_code: int) -> None:
        super().__init__(f"status {status_code}")
        self.status_code = status_code


class _Scripted:
    """호출할 때마다 미리 정한 결과를 차례로 돌려주거나 오류를 던지는 가짜 API 함수."""

    def __init__(self, outcomes: list) -> None:
        self.outcomes = list(outcomes)
        self.calls: list[dict] = []

    def __call__(self, **kwargs):
        self.calls.append(kwargs)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def _completion(parsed=None, *, refusal=None, prompt_tokens=100, completion_tokens=20):
    message = SimpleNamespace(parsed=_Out(label="OK") if parsed is None else parsed, refusal=refusal)
    return SimpleNamespace(
        choices=[SimpleNamespace(message=message)],
        usage=SimpleNamespace(prompt_tokens=prompt_tokens, completion_tokens=completion_tokens),
    )


def _embedding(vectors_by_index: dict[int, list[float]], prompt_tokens=1000):
    data = [SimpleNamespace(index=i, embedding=v) for i, v in vectors_by_index.items()]
    return SimpleNamespace(data=data, usage=SimpleNamespace(prompt_tokens=prompt_tokens))


def _structured_client(parse: _Scripted, **kwargs) -> LLMClient:
    fake = SimpleNamespace(beta=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(parse=parse))))
    kwargs.setdefault("retry_backoff_seconds", 0.0)
    return LLMClient(use_mock=False, openai_client=fake, **kwargs)


def _embedding_client(create: _Scripted, **kwargs) -> LLMClient:
    kwargs.setdefault("retry_backoff_seconds", 0.0)
    return LLMClient(use_mock=False, openai_client=SimpleNamespace(embeddings=SimpleNamespace(create=create)), **kwargs)


# ---------- call_structured: 정상 경로 ----------
def test_구조화_호출은_모델_메시지_상한_인자를_API에_넘기고_사용량을_기록한다():
    parse = _Scripted([_completion()])
    client = _structured_client(parse, llm_model="gpt-4o", max_tokens=777, timeout_seconds=12)

    result = client.call_structured("소명 본문", _Out, system_prompt="시스템 지시")

    call = parse.calls[0]
    assert result == _Out(label="OK")
    assert call["model"] == "gpt-4o" and call["response_format"] is _Out
    assert call["temperature"] == 0.0 and call["max_tokens"] == 777 and call["timeout"] == 12
    assert call["messages"] == [{"role": "system", "content": "시스템 지시"}, {"role": "user", "content": "소명 본문"}]
    summary = client.usage_summary()
    assert (summary.calls, summary.prompt_tokens, summary.completion_tokens) == (1, 100, 20)
    assert summary.estimated_cost_usd == Decimal("0.000450")      # 100×$2.50/1M + 20×$10/1M


def test_시스템_지시가_없으면_사용자_메시지만_보내고_모델_인자가_기본을_이긴다():
    parse = _Scripted([_completion()])
    client = _structured_client(parse, llm_model="gpt-4o")

    client.call_structured("본문", _Out, model="gpt-4o-mini")

    assert parse.calls[0]["messages"] == [{"role": "user", "content": "본문"}]
    assert parse.calls[0]["model"] == "gpt-4o-mini"


# ---------- call_structured: 재시도와 호출 상한 ----------
def test_일시_오류는_재시도하고_재시도도_호출_수에_센다(monkeypatch):
    sleeps: list[float] = []
    monkeypatch.setattr(llm_module.time, "sleep", sleeps.append)
    parse = _Scripted([_StatusError(429), _StatusError(503), _completion()])
    client = _structured_client(parse, max_retries=2, retry_backoff_seconds=0.2)

    result = client.call_structured("본문", _Out)

    assert result == _Out(label="OK")
    assert len(parse.calls) == 3 and client.usage_summary().calls == 3
    assert sleeps == [0.2, 0.4]                                    # 재시도마다 대기 시간이 늘어난다


def test_재시도가_모두_실패하면_원래_오류를_다시_던지고_호출은_최대_횟수로_끝난다():
    parse = _Scripted([_StatusError(500), _StatusError(500), _StatusError(500), _completion()])
    client = _structured_client(parse, max_retries=2)

    with pytest.raises(_StatusError):
        client.call_structured("본문", _Out)

    assert len(parse.calls) == 3 and client.usage_summary().calls == 3


def test_재시도가_호출_상한을_우회하지_못한다():
    parse = _Scripted([_StatusError(429)] * 10)
    client = _structured_client(parse, max_calls=2, max_retries=5)

    with pytest.raises(LLMBudgetExceeded, match="호출 상한 초과"):
        client.call_structured("본문", _Out)

    assert len(parse.calls) == 2 and client.usage_summary().calls == 2


def test_일시_오류가_아니면_재시도하지_않고_바로_던진다(monkeypatch):
    monkeypatch.setattr(llm_module.time, "sleep", lambda s: pytest.fail("대기하면 안 됩니다"))
    parse = _Scripted([_StatusError(400), _completion()])
    client = _structured_client(parse, max_retries=2, retry_backoff_seconds=0.2)

    with pytest.raises(_StatusError):
        client.call_structured("본문", _Out)

    assert len(parse.calls) == 1


# ---------- call_structured: 응답 검증 ----------
def test_안전_거부_응답은_재시도하지_않고_오류로_알린다():
    parse = _Scripted([_completion(refusal="정책상 답할 수 없음"), _completion()])
    client = _structured_client(parse)

    with pytest.raises(RuntimeError, match="안전 거부"):
        client.call_structured("본문", _Out)

    assert len(parse.calls) == 1


def test_파싱_결과가_비어_있으면_오류로_알린다():
    response = _completion()
    response.choices[0].message.parsed = None
    client = _structured_client(_Scripted([response]))

    with pytest.raises(ValueError, match="비어 있습니다"):
        client.call_structured("본문", _Out)


def test_구조가_틀린_응답은_검증_오류이고_호출자가_다시_불러도_상한에_센다():
    wrong = _completion(parsed={"unknown": "x"})
    parse = _Scripted([wrong, wrong, wrong])
    client = _structured_client(parse, max_calls=2)

    with pytest.raises(ValidationError):
        client.call_structured("본문", _Out)
    with pytest.raises(ValidationError):
        client.call_structured("본문", _Out)
    with pytest.raises(LLMBudgetExceeded, match="호출 상한 초과"):
        client.call_structured("본문", _Out)

    assert len(parse.calls) == 2


# ---------- 비용 상한 ----------
def test_실호출_사용량이_비용_상한을_넘으면_예외를_던진다():
    parse = _Scripted([_completion(prompt_tokens=1_000_000, completion_tokens=0)])
    client = _structured_client(parse, llm_model="gpt-4o", max_estimated_cost_usd=Decimal("1.00"))

    with pytest.raises(LLMBudgetExceeded, match="추정 비용 상한 초과"):
        client.call_structured("본문", _Out)


def test_비용_상한을_낮추면_다음_호출은_API를_부르기_전에_막힌다():
    parse = _Scripted([_completion(), _completion()])
    client = _structured_client(parse, llm_model="gpt-4o")
    client.call_structured("본문", _Out)

    client.max_estimated_cost_usd = Decimal("0")

    with pytest.raises(LLMBudgetExceeded, match="추정 비용 상한 초과"):
        client.call_structured("본문", _Out)
    assert len(parse.calls) == 1 and client.usage_summary().calls == 1


def test_단가표에_없는_모델의_추정_비용은_0이다():
    client = _structured_client(_Scripted([_completion()]), llm_model="unknown-model")

    client.call_structured("본문", _Out)

    assert client.usage_summary().estimated_cost_usd == Decimal("0")


# ---------- embed_texts: 실호출 경로 ----------
def test_임베딩은_한_번의_배치_호출로_보내고_인덱스_순서로_돌려준다():
    create = _Scripted([_embedding({1: [0.2, 0.2], 0: [0.1, 0.1]})])
    client = _embedding_client(create, embedding_model="text-embedding-3-large", timeout_seconds=9)

    vectors = client.embed_texts(["첫째", "둘째"])

    assert vectors == [[0.1, 0.1], [0.2, 0.2]]
    assert create.calls == [{"model": "text-embedding-3-large", "input": ["첫째", "둘째"], "timeout": 9}]
    summary = client.usage_summary()
    assert (summary.calls, summary.prompt_tokens) == (1, 1000)
    assert summary.estimated_cost_usd == Decimal("0.000130")        # 1000×$0.13/1M


def test_임베딩_모델_인자가_기본을_이기고_사용량이_없는_응답은_0토큰이다():
    response = SimpleNamespace(data=[SimpleNamespace(index=0, embedding=[1.0])], usage=None)
    create = _Scripted([response])
    client = _embedding_client(create)

    client.embed_texts(["본문"], model="text-embedding-3-small")

    assert create.calls[0]["model"] == "text-embedding-3-small"
    assert client.usage_summary().prompt_tokens == 0


def test_임베딩_재시도도_대기_시간이_늘어난다(monkeypatch):
    sleeps: list[float] = []
    monkeypatch.setattr(llm_module.time, "sleep", sleeps.append)
    create = _Scripted([_StatusError(429), _StatusError(503), _embedding({0: [1.0]})])
    client = _embedding_client(create, max_retries=2, retry_backoff_seconds=0.2)

    assert client.embed_texts(["본문"]) == [[1.0]]

    assert sleeps == [0.2, 0.4]


def test_임베딩_재시도가_모두_실패하면_원래_오류를_던진다():
    create = _Scripted([_StatusError(429)] * 3)
    client = _embedding_client(create, max_retries=2)

    with pytest.raises(_StatusError):
        client.embed_texts(["본문"])

    assert len(create.calls) == 3 and client.usage_summary().calls == 3


def test_임베딩_재시도도_호출_상한을_넘지_못한다():
    create = _Scripted([_StatusError(503)] * 10)
    client = _embedding_client(create, max_calls=1, max_retries=5)

    with pytest.raises(LLMBudgetExceeded, match="호출 상한 초과"):
        client.embed_texts(["본문"])

    assert len(create.calls) == 1


def test_임베딩의_일시_오류가_아니면_바로_던진다():
    create = _Scripted([_StatusError(401), _embedding({0: [1.0]})])
    client = _embedding_client(create, max_retries=2)

    with pytest.raises(_StatusError):
        client.embed_texts(["본문"])

    assert len(create.calls) == 1


# ---------- OpenAI 클라이언트 생성 ----------
def test_키가_없으면_실호출_전에_명확한_오류로_멈춘다(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    client = LLMClient(use_mock=False)

    with pytest.raises(RuntimeError, match="OPENAI_API_KEY"):
        client.call_structured("본문", _Out)
    with pytest.raises(RuntimeError, match="OPENAI_API_KEY"):
        client.embed_texts(["본문"])


def test_SDK_클라이언트는_자동_재시도_0과_제한_시간으로_한_번만_만든다(monkeypatch):
    created: list[dict] = []

    class _FakeOpenAI:
        def __init__(self, **kwargs) -> None:
            created.append(kwargs)

    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-real")
    monkeypatch.setattr("openai.OpenAI", _FakeOpenAI)
    client = LLMClient(use_mock=False, timeout_seconds=15)

    first, second = client._get_openai_client(), client._get_openai_client()

    assert first is second and len(created) == 1
    assert created[0] == {"api_key": "sk-test-not-real", "max_retries": 0, "timeout": 15}


# ---------- 환경변수 기본값 ----------
def test_상한은_환경변수에서_읽고_빈_값은_기본값을_쓴다(monkeypatch):
    for name, value in {
        "DEFAULT_MAX_LLM_CALLS": "7", "MAX_LLM_RETRIES": "1", "LLM_TIMEOUT_SECONDS": "5",
        "LLM_MAX_TOKENS": "321", "MAX_ESTIMATED_COST_USD": "0.25",
    }.items():
        monkeypatch.setenv(name, value)

    client = LLMClient(use_mock=True)

    assert (client.max_calls, client.max_retries, client.timeout_seconds, client.max_tokens) == (7, 1, 5, 321)
    assert client.max_estimated_cost_usd == Decimal("0.25")

    monkeypatch.setenv("DEFAULT_MAX_LLM_CALLS", "  ")
    monkeypatch.setenv("MAX_ESTIMATED_COST_USD", "")
    blank = LLMClient(use_mock=True)
    assert blank.max_calls == DEFAULT_MAX_LLM_CALLS
    assert blank.max_estimated_cost_usd == DEFAULT_MAX_ESTIMATED_COST_USD


def test_Mock_구조화_호출에_핸들러가_없으면_안내_오류를_낸다():
    client = LLMClient(use_mock=True)

    with pytest.raises(RuntimeError, match="mock_structured"):
        client.call_structured("본문", _Out)


# ---------- 일시 오류 판별 ----------
class RateLimitError(Exception):
    pass


class APITimeoutError(Exception):
    pass


@pytest.mark.parametrize("error,expected", [
    (TimeoutError(), True), (ConnectionError(), True),
    (_StatusError(429), True), (_StatusError(500), True), (_StatusError(503), True), (_StatusError(599), True),
    (_StatusError(400), False), (_StatusError(404), False), (_StatusError(600), False),
    (RateLimitError(), True), (APITimeoutError(), True),
    (ValueError("x"), False), (RuntimeError("x"), False),
])
def test_일시_오류_판별(error, expected):
    assert _is_transient_error(error) is expected
