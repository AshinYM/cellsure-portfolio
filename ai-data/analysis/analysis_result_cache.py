"""월간 분석 응답(`POST /explanation-audits`, `POST /monthly-causes`)의 인메모리 결과 캐시.

- 키는 BE에서 로드한 입력의 지문이다(경로·월·손익표·소명·제외 건수·출처 건수·모델/옵션). 입력이 바뀌면 키가 바뀌어
  즉시 무효화되고, 요청자 권한으로 읽은 입력이 같을 때만 같은 결과를 돌려준다(사용자 ID는 키에 넣지 않는다).
- 저장은 프로세스 메모리(직렬화한 JSON 바이트)뿐이다. 소명 원문이 디스크에 남지 않고 재시작하면 비워진다.
  영속 저장이 필요하면 `ResultStore`를 구현하되, 암호화·보존기간 정책을 먼저 정한다.
- 값에는 소명 원문·금액이 들어 있으므로 이 모듈은 키·값을 로그에 남기지 않는다.
"""
from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable, Mapping
import hashlib
import json
import threading
import time
from typing import Any, Protocol

CACHE_SCHEMA_VERSION = "v1"
ENV_CACHE_TTL_SECONDS = "CELLSURE_ANALYSIS_CACHE_TTL_SECONDS"
ENV_CACHE_MAX_ENTRIES = "CELLSURE_ANALYSIS_CACHE_MAX_ENTRIES"
ENV_CACHE_MAX_BYTES = "CELLSURE_ANALYSIS_CACHE_MAX_BYTES"
DEFAULT_CACHE_TTL_SECONDS = 900
DEFAULT_CACHE_MAX_ENTRIES = 32
DEFAULT_CACHE_MAX_BYTES = 8 * 1024 * 1024


class ResultStore(Protocol):
    def get(self, key: str) -> bytes | None: ...

    def put(self, key: str, value: bytes) -> None: ...


class NullResultCache:
    """캐시를 끈 상태: 항상 미스하고 저장하지 않는다."""

    def get(self, key: str) -> bytes | None:
        return None

    def put(self, key: str, value: bytes) -> None:
        return None


class MemoryResultCache:
    """건수·바이트 상한을 가진 LRU + TTL 캐시(스레드 안전)."""

    def __init__(
        self, *, ttl_seconds: float, max_entries: int, max_bytes: int, clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if ttl_seconds <= 0 or max_entries < 1 or max_bytes < 1:
            raise ValueError("ttl_seconds, max_entries, max_bytes는 모두 1 이상(양수)이어야 합니다.")
        self._ttl, self._max_entries, self._max_bytes, self._clock = ttl_seconds, max_entries, max_bytes, clock
        self._entries: OrderedDict[str, tuple[float, bytes]] = OrderedDict()
        self._total_bytes = 0
        self._lock = threading.Lock()

    def get(self, key: str) -> bytes | None:
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            if entry[0] <= self._clock():
                self._drop(key)
                return None
            self._entries.move_to_end(key)
            return entry[1]

    def put(self, key: str, value: bytes) -> None:
        if len(value) > self._max_bytes:
            return
        with self._lock:
            if key in self._entries:
                self._drop(key)  # 덮어쓰기 전에 기존 바이트를 장부에서 뺀다
            self._entries[key] = (self._clock() + self._ttl, value)
            self._total_bytes += len(value)
            self._evict()

    def _drop(self, key: str) -> None:
        _, value = self._entries.pop(key)
        self._total_bytes -= len(value)

    def _evict(self) -> None:
        while self._entries and (len(self._entries) > self._max_entries or self._total_bytes > self._max_bytes):
            self._drop(next(iter(self._entries)))


def fingerprint(route: str, year_month: str, inputs: Any, options: Mapping[str, Any]) -> str:
    """경로·월·입력·옵션의 결정론적 SHA-256 지문. 입력 리스트의 순서가 달라도 같은 값이 나온다."""
    pnl = sorted(inputs.monthly_pnl, key=lambda r: (r.org_id, r.account_code, r.year_month, str(r.value_type)))
    docs = sorted(inputs.explanations, key=lambda d: d.doc_id)
    payload = {
        "version": CACHE_SCHEMA_VERSION, "route": route, "year_month": year_month,
        "monthly_pnl": [row.model_dump(mode="json") for row in pnl],
        "explanations": [doc.model_dump(mode="json") for doc in docs],
        "excluded_counts": dict(inputs.excluded_counts), "cell_sources": dict(inputs.cell_sources),
        "options": dict(options),
    }
    text = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _env_int(env: Mapping[str, str], name: str, default: int) -> int:
    raw = str(env.get(name, "")).strip()
    try:
        return int(raw) if raw else default
    except ValueError:
        raise ValueError(f"{name}는 정수여야 합니다.") from None


def cache_from_env(env: Mapping[str, str]) -> ResultStore:
    """환경변수로 캐시를 만든다. TTL이 0이면 끈다(`NullResultCache`)."""
    ttl = _env_int(env, ENV_CACHE_TTL_SECONDS, DEFAULT_CACHE_TTL_SECONDS)
    max_entries = _env_int(env, ENV_CACHE_MAX_ENTRIES, DEFAULT_CACHE_MAX_ENTRIES)
    max_bytes = _env_int(env, ENV_CACHE_MAX_BYTES, DEFAULT_CACHE_MAX_BYTES)
    if ttl < 0 or max_entries < 1 or max_bytes < 1:
        raise ValueError("캐시 TTL은 0 이상, 최대 건수·바이트는 1 이상이어야 합니다.")
    if ttl == 0:
        return NullResultCache()
    return MemoryResultCache(ttl_seconds=ttl, max_entries=max_entries, max_bytes=max_bytes)
