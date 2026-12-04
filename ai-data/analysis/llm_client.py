"""공용 LLM · 임베딩 API 래퍼 (공동 합의 파일 — AGENTS.md 2장 하네스 구현).

모든 OpenAI(LLM · 임베딩) 호출은 이 모듈의 `LLMClient` 단일 진입점으로만 나간다.
- OpenAI SDK 자동 재시도는 `max_retries=0`으로 차단하고, 래퍼에서만 일시 오류 재시도를 관리한다.
- 호출 상한(`max_calls`) 또는 추정 비용 상한(`max_estimated_cost_usd`) 초과 시 `LLMBudgetExceeded`를 발생시킨다.
- `use_mock=True` 또는 Mock 핸들러 주입(DI)으로 `OPENAI_API_KEY` 없이 테스트가 100% 통과한다.
- 요약 로깅에는 `model`, `calls`, `prompt_tokens`, `completion_tokens`, `estimated_cost_usd`만 남기며,
  프롬프트 원문·응답 본문·API 키는 절대 로깅하지 않는다.
"""
from __future__ import annotations

import hashlib
import logging
import math
import os
import time
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Callable, Sequence, TypeVar

from pydantic import BaseModel

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

# ---------- 기본 안전 상한 (AGENTS.md 2장 · .env.example 정렬) ----------
DEFAULT_LLM_MODEL = "gpt-4o"
DEFAULT_EMBEDDING_MODEL = "text-embedding-3-large"
DEFAULT_MAX_LLM_CALLS = 20
DEFAULT_MAX_LLM_RETRIES = 2
DEFAULT_TIMEOUT_SECONDS = 30
DEFAULT_MAX_TOKENS = 2000
DEFAULT_MAX_ESTIMATED_COST_USD = Decimal("1.00")
DRY_RUN_CONFIRM_THRESHOLD = 10

# ---------- 모델별 단가표 상수 (1M 토큰당 USD, 추정치 산출용) ----------
MODEL_PRICING_PER_1M_USD: dict[str, dict[str, Decimal]] = {
    "gpt-4o-mini": {"input": Decimal("0.15"), "output": Decimal("0.60")},
    "gpt-4o": {"input": Decimal("2.50"), "output": Decimal("10.00")},
    "text-embedding-3-small": {"input": Decimal("0.02"), "output": Decimal("0.00")},
    "text-embedding-3-large": {"input": Decimal("0.13"), "output": Decimal("0.00")},
}


class LLMBudgetExceeded(RuntimeError):
    """호출 상한, 추정 비용 상한, 또는 대량 실호출 사전 확인 가드 위반 시 발생."""


@dataclass(frozen=True)
class UsageSummary:
    """보안 준수 요약 로깅용 통계 (프롬프트·응답 원문 미포함)."""

    llm_model: str
    embedding_model: str
    calls: int
    prompt_tokens: int
    completion_tokens: int
    estimated_cost_usd: Decimal


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return int(raw)


def _env_decimal(name: str, default: Decimal) -> Decimal:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return Decimal(raw)


def _estimate_cost_usd(model: str, prompt_tokens: int, completion_tokens: int) -> Decimal:
    pricing = MODEL_PRICING_PER_1M_USD.get(model)
    if pricing is None:
        return Decimal("0")
    million = Decimal("1000000")
    input_cost = (Decimal(prompt_tokens) * pricing["input"]) / million
    output_cost = (Decimal(completion_tokens) * pricing["output"]) / million
    return (input_cost + output_cost).quantize(Decimal("0.000001"))


def _deterministic_mock_embedding(text: str, dim: int = 16) -> list[float]:
    """외부 API 없이 재현 가능한 단위 정규화(L2=1) Mock 임베딩 벡터."""
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    raw = [((digest[i % len(digest)] / 255.0) * 2.0 - 1.0) for i in range(dim)]
    norm = math.sqrt(sum(v * v for v in raw)) or 1.0
    return [v / norm for v in raw]


def _is_transient_error(exc: Exception) -> bool:
    """일시적 오류(429, 5xx, 타임아웃, 연결 오류) 여부 판별."""
    if isinstance(exc, (TimeoutError, ConnectionError)):
        return True
    status_code = getattr(exc, "status_code", None)
    if isinstance(status_code, int) and (status_code == 429 or 500 <= status_code < 600):
        return True
    name = type(exc).__name__
    return name in {"RateLimitError", "APITimeoutError", "InternalServerError", "APIConnectionError"}


class LLMClient:
    """OpenAI LLM(Structured Output) 및 임베딩 공용 래퍼."""

    def __init__(
        self,
        *,
        llm_model: str | None = None,
        embedding_model: str | None = None,
        max_calls: int | None = None,
        max_retries: int | None = None,
        timeout_seconds: int | None = None,
        max_tokens: int | None = None,
        max_estimated_cost_usd: Decimal | None = None,
        use_mock: bool = False,
        mock_embedder: Callable[[Sequence[str]], list[list[float]]] | None = None,
        mock_structured: Callable[[str, type[BaseModel], str | None], BaseModel] | None = None,
        openai_client: Any = None,
        retry_backoff_seconds: float = 0.2,
    ) -> None:
        self.llm_model = llm_model or os.getenv("OPENAI_LLM_MODEL", DEFAULT_LLM_MODEL)
        self.embedding_model = embedding_model or os.getenv("OPENAI_EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL)
        self.max_calls = max_calls if max_calls is not None else _env_int("DEFAULT_MAX_LLM_CALLS", DEFAULT_MAX_LLM_CALLS)
        self.max_retries = (
            max_retries if max_retries is not None else _env_int("MAX_LLM_RETRIES", DEFAULT_MAX_LLM_RETRIES)
        )
        self.timeout_seconds = (
            timeout_seconds
            if timeout_seconds is not None
            else _env_int("LLM_TIMEOUT_SECONDS", DEFAULT_TIMEOUT_SECONDS)
        )
        self.max_tokens = max_tokens if max_tokens is not None else _env_int("LLM_MAX_TOKENS", DEFAULT_MAX_TOKENS)
        self.max_estimated_cost_usd = (
            max_estimated_cost_usd
            if max_estimated_cost_usd is not None
            else _env_decimal("MAX_ESTIMATED_COST_USD", DEFAULT_MAX_ESTIMATED_COST_USD)
        )
        self.use_mock = use_mock
        self._mock_embedder = mock_embedder
        self._mock_structured = mock_structured
        self._openai_client = openai_client
        self._retry_backoff_seconds = retry_backoff_seconds

        self._calls = 0
        self._prompt_tokens = 0
        self._completion_tokens = 0
        self._estimated_cost_usd = Decimal("0")

    def _get_openai_client(self) -> Any:
        if self._openai_client is not None:
            return self._openai_client
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY 환경변수가 설정되지 않았습니다 (테스트는 use_mock=True 사용)")
        from openai import OpenAI

        # AGENTS.md 2장: SDK 자동 재시도가 상한을 우회하지 않도록 max_retries=0 고정
        self._openai_client = OpenAI(api_key=api_key, max_retries=0, timeout=self.timeout_seconds)
        return self._openai_client

    def _consume_call_budget(self) -> None:
        if self._calls >= self.max_calls:
            raise LLMBudgetExceeded(f"호출 상한 초과: calls={self._calls}, max_calls={self.max_calls}")
        if self._estimated_cost_usd > self.max_estimated_cost_usd:
            raise LLMBudgetExceeded(
                f"추정 비용 상한 초과: cost=${self._estimated_cost_usd}, max=${self.max_estimated_cost_usd}"
            )
        self._calls += 1

    def _record_usage(self, model: str, prompt_tokens: int, completion_tokens: int) -> None:
        self._prompt_tokens += prompt_tokens
        self._completion_tokens += completion_tokens
        self._estimated_cost_usd += _estimate_cost_usd(model, prompt_tokens, completion_tokens)
        if self._estimated_cost_usd > self.max_estimated_cost_usd:
            raise LLMBudgetExceeded(
                f"추정 비용 상한 초과: cost=${self._estimated_cost_usd}, max=${self.max_estimated_cost_usd}"
            )

    def check_dry_run(
        self,
        input_count: int,
        expected_calls: int,
        *,
        confirm_over_threshold: bool = False,
    ) -> dict[str, int | bool]:
        """대량 실호출 전 입력 건수·예상 호출 수를 기록하고 상한/사전확인 가드를 검사한다."""
        logger.info(
            "LLM dry-run check: input_count=%d expected_calls=%d max_calls=%d use_mock=%s",
            input_count,
            expected_calls,
            self.max_calls,
            self.use_mock,
        )
        if expected_calls > self.max_calls:
            raise LLMBudgetExceeded(
                f"예상 호출 수({expected_calls})가 상한({self.max_calls})을 초과합니다"
            )
        if not self.use_mock and expected_calls > DRY_RUN_CONFIRM_THRESHOLD and not confirm_over_threshold:
            raise LLMBudgetExceeded(
                f"실호출 {expected_calls}회(>{DRY_RUN_CONFIRM_THRESHOLD}회)는 사전 확인(confirm_over_threshold=True)이 필요합니다"
            )
        return {
            "input_count": input_count,
            "expected_calls": expected_calls,
            "requires_confirmation": expected_calls > DRY_RUN_CONFIRM_THRESHOLD,
        }

    def embed_texts(self, texts: Sequence[str], *, model: str | None = None) -> list[list[float]]:
        """텍스트 목록을 단일 배치 API 호출로 임베딩한다."""
        if not texts:
            return []
        target_model = model or self.embedding_model

        if self.use_mock:
            self._consume_call_budget()
            if self._mock_embedder is not None:
                vectors = self._mock_embedder(texts)
            else:
                vectors = [_deterministic_mock_embedding(t) for t in texts]
            approx_tokens = sum(max(1, len(t) // 2) for t in texts)
            self._record_usage(target_model, approx_tokens, 0)
            return vectors

        client = self._get_openai_client()
        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            self._consume_call_budget()
            try:
                response = client.embeddings.create(
                    model=target_model,
                    input=list(texts),
                    timeout=self.timeout_seconds,
                )
                usage = getattr(response, "usage", None)
                prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
                self._record_usage(target_model, prompt_tokens, 0)
                ordered = sorted(response.data, key=lambda item: item.index)
                return [list(item.embedding) for item in ordered]
            except Exception as exc:
                last_exc = exc
                if self._retry_after_transient(exc, attempt):
                    continue
                raise
        assert last_exc is not None
        raise last_exc

    def _retry_after_transient(self, exc: Exception, attempt: int) -> bool:
        """일시적 오류이고 재시도 여력이 있으면 백오프 대기 후 True를 돌려준다."""
        if attempt >= self.max_retries or not _is_transient_error(exc):
            return False
        if self._retry_backoff_seconds > 0:
            time.sleep(self._retry_backoff_seconds * (attempt + 1))
        return True

    def _call_structured_mock(
        self,
        prompt: str,
        response_model: type[T],
        system_prompt: str | None,
        target_model: str,
    ) -> T:
        self._consume_call_budget()
        if self._mock_structured is None:
            raise RuntimeError("use_mock=True에서 call_structured를 쓰려면 mock_structured 핸들러를 주입해야 합니다")
        raw_result = self._mock_structured(prompt, response_model, system_prompt)
        validated = (
            raw_result
            if isinstance(raw_result, response_model)
            else response_model.model_validate(raw_result)
        )
        approx_in = max(1, (len(prompt) + len(system_prompt or "")) // 2)
        self._record_usage(target_model, approx_in, 50)
        return validated

    def call_structured(
        self,
        prompt: str,
        response_model: type[T],
        *,
        system_prompt: str | None = None,
        model: str | None = None,
        temperature: float = 0.0,
    ) -> T:
        """Pydantic `response_model`로 강제 구조화 출력을 생성한다."""
        target_model = model or self.llm_model

        if self.use_mock:
            return self._call_structured_mock(prompt, response_model, system_prompt, target_model)

        client = self._get_openai_client()
        messages: list[dict[str, str]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            self._consume_call_budget()
            try:
                response = client.beta.chat.completions.parse(
                    model=target_model,
                    messages=messages,
                    response_format=response_model,
                    temperature=temperature,
                    max_tokens=self.max_tokens,
                    timeout=self.timeout_seconds,
                )
                usage = getattr(response, "usage", None)
                prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
                completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
                self._record_usage(target_model, prompt_tokens, completion_tokens)

                message = response.choices[0].message
                if getattr(message, "refusal", None):
                    raise RuntimeError(f"LLM 안전 거부 발생: {message.refusal}")
                parsed = getattr(message, "parsed", None)
                if parsed is None:
                    raise ValueError("Structured Output 파싱 결과가 비어 있습니다")
                return response_model.model_validate(parsed)
            except Exception as exc:
                last_exc = exc
                if self._retry_after_transient(exc, attempt):
                    continue
                raise
        assert last_exc is not None
        raise last_exc

    def usage_summary(self) -> UsageSummary:
        return UsageSummary(
            llm_model=self.llm_model,
            embedding_model=self.embedding_model,
            calls=self._calls,
            prompt_tokens=self._prompt_tokens,
            completion_tokens=self._completion_tokens,
            estimated_cost_usd=self._estimated_cost_usd,
        )

    def log_summary(self) -> UsageSummary:
        """보안 준수 요약 로그만 남긴다 (프롬프트·응답 원문 제외)."""
        summary = self.usage_summary()
        logger.info(
            "LLM usage summary: llm_model=%s embedding_model=%s calls=%d prompt_tokens=%d completion_tokens=%d estimated_cost_usd=%s",
            summary.llm_model,
            summary.embedding_model,
            summary.calls,
            summary.prompt_tokens,
            summary.completion_tokens,
            summary.estimated_cost_usd,
        )
        return summary
