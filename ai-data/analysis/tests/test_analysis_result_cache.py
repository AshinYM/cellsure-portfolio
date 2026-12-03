"""분석 결과 인메모리 캐시(`analysis_result_cache`)와 서비스 연결 테스트 (100% Mock, API 키 불필요)."""
from __future__ import annotations

import ast
from collections.abc import Iterator
from contextlib import contextmanager
import copy
import dataclasses
import json
from pathlib import Path
import threading
from typing import Any

import pytest

from analysis_result_cache import (
    CACHE_SCHEMA_VERSION,
    ENV_CACHE_MAX_BYTES,
    ENV_CACHE_MAX_ENTRIES,
    ENV_CACHE_TTL_SECONDS,
    MemoryResultCache,
    NullResultCache,
    cache_from_env,
    fingerprint,
)
from explanation_audit_service import (
    MONTHLY_CAUSES_PATH,
    create_server,
    load_monthly_cause_inputs_with_stats,
)
from llm_client import LLMClient
from test_monthly_causes_service import (
    REQUEST,
    YM,
    _base_routes,
    _FakeBeApi,
    _mock_tagging_client,
    _post_json,
)

ANALYSIS_DIR = Path(__file__).resolve().parents[1]
OPTIONS = {"use_embeddings": False, "llm_model": "m", "defect_model": "d"}


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def _cache(clock: _Clock | None = None, *, ttl: float = 10, entries: int = 8, size: int = 1000) -> MemoryResultCache:
    return MemoryResultCache(ttl_seconds=ttl, max_entries=entries, max_bytes=size, clock=clock or _Clock())


def _inputs() -> Any:
    return load_monthly_cause_inputs_with_stats(_FakeBeApi(_base_routes()), cycle_id="10", year_month=YM)


# ---------- 1. 지문 ----------


def test_지문은_입력_순서가_달라도_같고_같은_입력이면_결정론적이다() -> None:
    inputs = _inputs()
    shuffled = dataclasses.replace(inputs, monthly_pnl=list(reversed(inputs.monthly_pnl)))

    assert fingerprint("/a", YM, inputs, OPTIONS) == fingerprint("/a", YM, shuffled, OPTIONS)
    assert len(fingerprint("/a", YM, inputs, OPTIONS)) == 64


def _change_amount(inputs: Any) -> Any:
    first = inputs.monthly_pnl[0].model_copy(update={"curr_amount": inputs.monthly_pnl[0].curr_amount + 1})
    return dataclasses.replace(inputs, monthly_pnl=[first, *inputs.monthly_pnl[1:]])


def _change_text(inputs: Any) -> Any:
    doc = inputs.explanations[0].model_copy(update={"text": "다른 소명 문장."})
    return dataclasses.replace(inputs, explanations=[doc, *inputs.explanations[1:]])


@pytest.mark.parametrize(
    "mutate",
    [
        _change_amount,
        _change_text,
        lambda i: dataclasses.replace(i, excluded_counts={"X": 1}),
        lambda i: dataclasses.replace(i, cell_sources={"approved_cells": 99}),
    ],
)
def test_입력이_바뀌면_지문이_바뀐다(mutate: Any) -> None:
    inputs = _inputs()

    assert fingerprint("/a", YM, mutate(copy.deepcopy(inputs)), OPTIONS) != fingerprint("/a", YM, inputs, OPTIONS)


def test_경로와_월과_옵션이_다르면_지문이_다르다() -> None:
    inputs = _inputs()
    base = fingerprint("/a", YM, inputs, OPTIONS)

    assert fingerprint("/b", YM, inputs, OPTIONS) != base
    assert fingerprint("/a", "2026-11", inputs, OPTIONS) != base
    assert fingerprint("/a", YM, inputs, {**OPTIONS, "use_embeddings": True}) != base
    assert fingerprint("/a", YM, inputs, {**OPTIONS, "defect_model": "e"}) != base


def test_빈_입력이어도_월이_다르면_지문이_다르다() -> None:
    empty = dataclasses.replace(_inputs(), monthly_pnl=[], explanations=[], excluded_counts={}, cell_sources={})

    assert fingerprint("/a", "2026-10", empty, OPTIONS) != fingerprint("/a", "2026-11", empty, OPTIONS)
    assert CACHE_SCHEMA_VERSION == "v1"


# ---------- 2. 저장소 ----------


def test_적중과_미스를_구분하고_Null_캐시는_저장하지_않는다() -> None:
    cache = _cache()
    cache.put("k", b"v")

    assert (cache.get("k"), cache.get("x")) == (b"v", None)
    null = NullResultCache()
    null.put("k", b"v")
    assert null.get("k") is None


def test_TTL이_지나면_만료되어_미스가_되고_장부에서_빠진다() -> None:
    clock = _Clock()
    cache = _cache(clock, ttl=10)
    cache.put("k", b"abc")

    clock.now = 9.9
    assert cache.get("k") == b"abc"
    clock.now = 10.1
    assert cache.get("k") is None
    assert cache._total_bytes == 0  # noqa: SLF001 - 바이트 장부 검증


def test_건수_상한을_넘으면_가장_오래_쓰지_않은_항목부터_퇴출한다() -> None:
    cache = _cache(entries=2)
    cache.put("a", b"1")
    cache.put("b", b"2")
    cache.get("a")  # a를 최근 사용으로
    cache.put("c", b"3")

    assert (cache.get("a"), cache.get("b"), cache.get("c")) == (b"1", None, b"3")


def test_바이트_상한을_넘으면_퇴출하고_상한보다_큰_값은_저장하지_않는다() -> None:
    cache = _cache(size=10)
    cache.put("a", b"123456")
    cache.put("b", b"123456")
    cache.put("big", b"x" * 11)

    assert (cache.get("a"), cache.get("b"), cache.get("big")) == (None, b"123456", None)


def test_같은_키를_덮어써도_바이트_장부가_맞는다() -> None:
    cache = _cache(size=100)
    cache.put("k", b"aaaa")
    cache.put("k", b"bb")
    cache.put("j", b"cccccc")

    assert cache._total_bytes == 8  # noqa: SLF001
    assert cache.get("k") == b"bb"


def test_여러_스레드가_동시에_넣고_읽어도_상한과_장부가_유지된다() -> None:
    cache = _cache(entries=5, size=40)

    def work(worker: int) -> None:
        for i in range(200):
            cache.put(f"k{(worker + i) % 9}", b"x" * (1 + i % 7))
            cache.get(f"k{i % 9}")

    threads = [threading.Thread(target=work, args=(n,)) for n in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]

    assert len(cache._entries) <= 5  # noqa: SLF001
    assert cache._total_bytes == sum(len(v) for _, v in cache._entries.values()) <= 40  # noqa: SLF001


@pytest.mark.parametrize("kwargs", [{"ttl_seconds": 0}, {"max_entries": 0}, {"max_bytes": 0}])
def test_잘못된_캐시_설정은_거부한다(kwargs: dict[str, Any]) -> None:
    base = {"ttl_seconds": 1, "max_entries": 1, "max_bytes": 1}

    with pytest.raises(ValueError):
        MemoryResultCache(**{**base, **kwargs})


def test_환경변수로_캐시를_만들고_TTL_0이면_끈다() -> None:
    assert isinstance(cache_from_env({}), MemoryResultCache)
    assert isinstance(cache_from_env({ENV_CACHE_TTL_SECONDS: "0"}), NullResultCache)
    for env in ({ENV_CACHE_TTL_SECONDS: "-1"}, {ENV_CACHE_TTL_SECONDS: "abc"}, {ENV_CACHE_MAX_ENTRIES: "0"},
                {ENV_CACHE_MAX_BYTES: "0"}):
        with pytest.raises(ValueError):
            cache_from_env(env)


# ---------- 3. 서비스 연결 ----------


class _Counting:
    """LLM 팩토리 호출 수와 선택적 차단·실패를 기록한다."""

    def __init__(self, *, block: threading.Event | None = None, fail_first: bool = False) -> None:
        self.calls = 0
        self.entered = threading.Event()
        self.block, self.fail_first = block, fail_first

    def __call__(self, max_calls: int) -> LLMClient:
        self.calls += 1
        self.entered.set()
        if self.fail_first and self.calls == 1:
            raise RuntimeError("LLM 장애")
        if self.block is not None:
            self.block.wait(timeout=5)
        return _mock_tagging_client(max_calls)


@contextmanager
def _serving(routes_by_user: dict[str, dict[str, Any]], llm: Any, *, cache: Any = None, slots: int = 2) -> Iterator[str]:
    apis: list[_FakeBeApi] = []

    def factory(uid: str) -> _FakeBeApi:
        apis.append(_FakeBeApi(routes_by_user[uid]))
        return apis[-1]

    server = create_server(
        ("127.0.0.1", 0), api_factory=factory, llm_client_factory=llm, use_embeddings=False,
        max_concurrent=slots, **({} if cache is None else {"cache": cache}),
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def _post(base: str, **override: str) -> tuple[int, dict[str, Any]]:
    return _post_json(f"{base}{MONTHLY_CAUSES_PATH}", {**REQUEST, **override})[:2]


def test_같은_입력의_두_번째_요청은_LLM을_부르지_않고_같은_응답을_준다() -> None:
    llm = _Counting()
    with _serving({"1": _base_routes()}, llm, cache=_cache(size=10**6)) as base:
        first, second = _post(base), _post(base)

    assert first == second and first[0] == 200
    assert llm.calls == 1
    assert "causes" in first[1] and "input_coverage" in first[1]  # 응답 스키마 그대로


def test_BE_입력이_바뀌면_캐시가_무효화되어_다시_계산한다() -> None:
    routes = _base_routes()
    changed = copy.deepcopy(routes)
    changed[f"/gap-analysis/reasons?collection_cycle_id=10&period_month={YM}"][0]["revisions"][0][
        "reason_revision_content"
    ] = "다른 소명 문장."
    llm = _Counting()
    with _serving({"1": routes, "2": changed}, llm, cache=_cache(size=10**6)) as base:
        assert _post(base)[0] == 200
        assert _post(base, user_id="2")[0] == 200

    assert llm.calls == 2


def test_캐시_적중은_슬롯을_쓰지_않아_슬롯이_가득_차도_즉시_응답한다() -> None:
    routes = _base_routes()
    other = copy.deepcopy(routes)
    other[f"/gap-analysis/reasons?collection_cycle_id=10&period_month={YM}"][0]["revisions"][0][
        "reason_revision_content"
    ] = "다른 입력의 소명."
    release = threading.Event()
    llm = _Counting()
    with _serving({"1": routes, "2": other}, llm, cache=_cache(size=10**6), slots=1) as base:
        assert _post(base)[0] == 200  # 캐시를 채운다
        llm.block = release
        llm.entered.clear()
        worker = threading.Thread(target=lambda: _post(base, user_id="2"))
        worker.start()
        assert llm.entered.wait(timeout=3)  # 유일한 슬롯 점유
        hit = _post(base)
        release.set()
        worker.join(timeout=5)

    assert hit[0] == 200


def test_캐시가_있어도_PLANNER가_아니면_403이다() -> None:
    routes = _base_routes()
    denied = copy.deepcopy(routes)
    denied["/me"]["user"]["app_user_role"] = "VIEWER"
    llm = _Counting()
    with _serving({"1": routes, "2": denied}, llm, cache=_cache(size=10**6)) as base:
        assert _post(base)[0] == 200
        status, data = _post(base, user_id="2")

    assert (status, data) == (403, {"error": "FORBIDDEN"})


def test_실패_응답은_저장하지_않아_재시도에서_다시_계산한다() -> None:
    llm = _Counting(fail_first=True)
    with _serving({"1": _base_routes()}, llm, cache=_cache(size=10**6)) as base:
        first, second = _post(base), _post(base)

    assert first == (503, {"error": "MONTHLY_CAUSES_UNAVAILABLE"})
    assert second[0] == 200 and llm.calls == 2


def test_슬롯이_가득_차도_없는_회차는_404이고_미스는_BUSY다() -> None:
    routes = _base_routes()
    other = copy.deepcopy(routes)
    other[f"/gap-analysis/reasons?collection_cycle_id=10&period_month={YM}"][0]["revisions"][0][
        "reason_revision_content"
    ] = "다른 입력의 소명."
    release = threading.Event()
    llm = _Counting(block=release)
    with _serving({"1": routes, "2": other}, llm, cache=_cache(size=10**6), slots=1) as base:
        worker = threading.Thread(target=lambda: _post(base, user_id="2"))
        worker.start()
        assert llm.entered.wait(timeout=3)
        missing = _post(base, cycle_id="99")
        busy = _post(base)
        release.set()
        worker.join(timeout=5)

    assert missing == (404, {"error": "NOT_FOUND"})
    assert busy == (503, {"error": "MONTHLY_CAUSES_BUSY"})


def test_캐시를_주지_않으면_기존처럼_매번_계산한다() -> None:
    llm = _Counting()
    with _serving({"1": _base_routes()}, llm) as base:
        _post(base)
        _post(base)

    assert llm.calls == 2


@pytest.mark.parametrize("module_file", ["analysis_result_cache.py", "explanation_audit_service.py"])
def test_금지_import가_없고_함수가_50줄_미만이다(module_file: str) -> None:
    tree = ast.parse((ANALYSIS_DIR / module_file).read_text(encoding="utf-8"))
    imported = {
        (alias.name if isinstance(node, ast.Import) else node.module or "").split(".")[0]
        for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom))
        for alias in (node.names if isinstance(node, ast.Import) else [node])
    }
    assert not (imported & {"reconcile", "audit", "openai", "chromadb"})
    assert [
        node.name for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and (node.end_lineno or 0) - node.lineno + 1 >= 50
    ] == []


def test_저장_값은_직렬화된_응답_바이트이고_JSON으로_복원된다() -> None:
    cache = _cache(size=10**6)
    llm = _Counting()
    with _serving({"1": _base_routes()}, llm, cache=cache) as base:
        status, data = _post(base)

    stored = next(iter(cache._entries.values()))[1]  # noqa: SLF001
    assert status == 200 and json.loads(stored) == data
