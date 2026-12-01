"""P3 근거 확인 세트 채점기 오프라인 시험 (Mock, API 0회)."""
import httpx
import openai

import eval_p3_basis_holdout as ev
from llm_client import LLMClient

_FACT = {"items": [{"sentence_id": "SENT_01", "basis_type": "확정사실_계약수주"}]}


def _mock(handler) -> LLMClient:
    return LLMClient(use_mock=True, mock_structured=handler, max_calls=72)


def test_드라이런은_해시와_프롬프트_SHA만_확인한다():
    report = ev.evaluate_holdout()
    assert report["mode"] == "dry-run"
    assert report["basis_prompt_sha256_matches"] is True


def test_건당_1회_호출하고_Decimal로_채점한다():
    client = _mock(lambda p, s, sp: _FACT)
    report = ev.evaluate_holdout(execute=True, client=client, preflight_client=_mock(lambda p, s, sp: _FACT))
    assert client.usage_summary().calls == 24
    assert (report["fact_binary_hits"], report["type_hits"], report["error_count"]) == ("10/24", "4/24", 0)
    assert report["passed"] is False
    assert all("text" not in case for case in report["failed_cases"])


def test_키_불일치는_그_건만_error로_센다():
    bad = {"items": [{"sentence_id": "SENT_02", "basis_type": "가정_거시외부"}]}
    report = ev.evaluate_holdout(
        execute=True, client=_mock(lambda p, s, sp: bad), preflight_client=_mock(lambda p, s, sp: _FACT)
    )
    assert report["error_count"] == 24
    assert report["aborted_reason"] is None


def test_API_오류는_중단하고_점수를_공개하지_않는다():
    calls = [0]

    def flaky(p, s, sp):
        calls[0] += 1
        if calls[0] == 5:
            raise openai.APIConnectionError(request=httpx.Request("POST", "http://test"))
        return _FACT

    report = ev.evaluate_holdout(execute=True, client=_mock(flaky), preflight_client=_mock(lambda p, s, sp: _FACT))
    assert report["aborted_reason"] == "api_error:APIConnectionError"
    assert report["scores_withheld"] is True
    assert "fact_binary_accuracy" not in report
