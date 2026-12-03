"""소명 검증 건별 병렬화(`build_explanation_audits(max_workers=...)`)와 경로별 동시성 슬롯 테스트 (100% Mock)."""
from __future__ import annotations

import ast
from collections.abc import Iterator
from contextlib import contextmanager
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel

import explanation_audit_service as service
from contracts import ExplanationDoc, ExplanationMeta, MonthlyPnl, SheetType, ValueType, gap_rate_of
from explanation_audits import build_explanation_audits
from llm_client import LLMBudgetExceeded, LLMClient
from test_explanation_audit_service import (
    REQUEST,
    _base_be_routes,
    _defect_response,
    _FakeBeApi,
    _mock_defect,
    _mock_primary,
    _post_json,
    _slot_response,
)

ANALYSIS_DIR = Path(__file__).resolve().parents[1]
YM = "2026-10"


def _pnl(index: int) -> MonthlyPnl:
    return MonthlyPnl(
        fiscal_year=2026, month=10, year_month=YM, value_type=ValueType.ACTUAL, org_id="ORG_A", org_name="조직A",
        sheet_type=SheetType.OPEX, account_code=f"OPEX_{index:02d}", account_name=f"계정{index}",
        base_amount=100_000, curr_amount=130_000, gap_amount=30_000, gap_rate=gap_rate_of(100_000, 30_000),
    )


def _doc(index: int) -> ExplanationDoc:
    return ExplanationDoc(
        doc_id=f"DOC_{index:02d}", text=f"설비 보수로 3천만원이 증가했습니다({index}).",
        metadata=ExplanationMeta(
            org_id="ORG_A", org_name="조직A", account_code=f"OPEX_{index:02d}", sheet_type=SheetType.OPEX,
            year_month=YM, gap_amount=30_000, tags=[],
        ),
    )


def _inputs(count: int) -> tuple[list[MonthlyPnl], list[ExplanationDoc]]:
    return [_pnl(i) for i in range(count)], [_doc(i) for i in range(count)]


class _Probe:
    """건별 클라이언트를 만들고 동시 진입 수·생성 수·시작 수를 기록한다."""

    def __init__(self, *, delay: float = 0.0, fail_first: bool = False) -> None:
        self.delay, self.fail_first = delay, fail_first
        self.lock = threading.Lock()
        self.created: list[LLMClient] = []
        self.active = self.peak = self.started = 0

    def _structured(self, prompt: str, schema: type[BaseModel], system_prompt: str | None) -> BaseModel:
        with self.lock:
            self.active += 1
            self.peak = max(self.peak, self.active)
        time.sleep(self.delay)
        with self.lock:
            self.active -= 1
        return schema.model_validate(_defect_response() if "is_tautology" in schema.model_fields else _slot_response())

    def shared(self) -> LLMClient:
        """루프 전 호출 수 선점검용(메인 스레드) 공유 클라이언트: 건수만큼의 상한을 가진다."""
        return LLMClient(use_mock=True, mock_structured=self._structured, max_calls=200)

    def factory(self) -> LLMClient:
        with self.lock:
            self.started += 1
            first = self.started == 1
        if self.fail_first and first:
            raise LLMBudgetExceeded("건별 호출 상한 초과")
        client = LLMClient(use_mock=True, mock_structured=self._structured, max_calls=4)
        with self.lock:
            self.created.append(client)
        return client


def _run(count: int, probe: _Probe | None = None, *, workers: int = 1, shared: Probe | None = None, **kwargs: Any) -> Any:
    pnl, docs = _inputs(count)
    base = shared or _Probe()
    parallel = {} if probe is None else {
        "max_workers": workers, "worker_llm_factory": probe.factory, "worker_defect_llm_factory": probe.factory,
    }
    return build_explanation_audits(
        pnl, docs, base.shared(), year_month=YM, use_embeddings=False, defect_llm_client=base.shared(),
        **parallel, **kwargs,
    )


# ---------- 1. 병렬화 ----------


def test_기본_max_workers_1은_공유_클라이언트로_직렬_실행하고_워커_팩토리를_부르지_않는다() -> None:
    shared, worker = _Probe(), _Probe()
    pnl, docs = _inputs(4)

    result = build_explanation_audits(
        pnl, docs, shared.shared(), year_month=YM, use_embeddings=False, defect_llm_client=shared.shared(),
        max_workers=1, worker_llm_factory=worker.factory, worker_defect_llm_factory=worker.factory,
    )

    assert result.total_count == 4 and worker.started == 0 and shared.peak == 1


def test_병렬_결과는_직렬_결과와_같다() -> None:
    serial = _run(8, shared=_Probe())
    parallel = _run(8, _Probe(delay=0.01), workers=4, shared=_Probe())

    assert parallel.model_dump(mode="json") == serial.model_dump(mode="json")
    assert [item.report.doc_id for item in parallel.items] == [item.report.doc_id for item in serial.items]


def test_병렬이면_동시에_진입하고_직렬보다_빠르다() -> None:
    probe = _Probe(delay=0.05)

    started = time.monotonic()
    result = _run(8, probe, workers=4)
    elapsed = time.monotonic() - started

    assert result.total_count == 8
    assert probe.peak >= 2
    assert elapsed < 0.6  # 직렬이면 8건 x 2회 x 0.05초 = 0.8초 이상


def test_소명마다_독립_클라이언트를_만든다() -> None:
    probe = _Probe()

    _run(6, probe, workers=3)

    assert probe.started == 12  # 건마다 주 클라이언트 1개 + 결함 판정 클라이언트 1개
    assert len({id(client) for client in probe.created}) == 12


def test_한_건이_예외를_내면_전파하고_시작하지_않은_건은_취소한다() -> None:
    probe = _Probe(delay=0.1, fail_first=True)

    with pytest.raises(LLMBudgetExceeded):
        _run(24, probe, workers=2)

    assert probe.started < 24 * 2


def test_임베딩은_병렬_진입_전에_메인_스레드에서_한_번만_부른다() -> None:
    pnl = [_pnl(0), _pnl(1)]
    docs = [
        _doc(0).model_copy(update={"metadata": _doc(0).metadata.model_copy(update={"tags": ["#일회성"]})}),
        _doc(1),
    ]
    history = [
        ExplanationDoc(doc_id=f"H{n}", text="설비 보수로 증가했습니다.", metadata=ExplanationMeta(
            org_id="ORG_A", org_name="조직A", account_code="OPEX_00", sheet_type=SheetType.OPEX,
            year_month=month, gap_amount=20_000, tags=["#일회성"],
        ))
        for n, month in enumerate(("2026-08", "2026-06"))
    ]
    threads: list[threading.Thread] = []

    def embed(texts: list[str]) -> list[list[float]]:
        threads.append(threading.current_thread())
        return [[1.0, 0.0] for _ in texts]

    probe = _Probe()
    primary = LLMClient(use_mock=True, mock_structured=probe._structured, mock_embedder=embed, max_calls=20)  # noqa: SLF001

    build_explanation_audits(
        pnl, [*docs, *history], primary, year_month=YM, use_embeddings=True, max_workers=2,
        worker_llm_factory=probe.factory,
    )

    assert threads == [threading.main_thread()]


# ---------- 2. 옵션 검증 ----------


@pytest.mark.parametrize("workers", [0, -1, True])
def test_max_workers는_1_이상의_정수여야_한다(workers: Any) -> None:
    with pytest.raises(ValueError):
        _run(2, _Probe(), workers=workers)


def test_병렬인데_워커_팩토리가_없으면_거부한다() -> None:
    pnl, docs = _inputs(2)

    with pytest.raises(ValueError, match="worker_llm_factory"):
        build_explanation_audits(pnl, docs, _Probe().shared(), year_month=YM, use_embeddings=False, max_workers=2)


def test_결함_판정_클라이언트가_있는데_워커용_결함_팩토리가_없으면_거부한다() -> None:
    pnl, docs = _inputs(2)
    probe = _Probe()

    with pytest.raises(ValueError, match="worker_defect_llm_factory"):
        build_explanation_audits(
            pnl, docs, probe.shared(), year_month=YM, use_embeddings=False, defect_llm_client=probe.shared(),
            max_workers=2, worker_llm_factory=probe.factory,
        )


# ---------- 3. 경로별 슬롯·env ----------


def test_슬롯_env는_전용값_레거시값_기본값_순으로_정한다() -> None:
    assert (service.audit_slot_count({}), service.monthly_slot_count({})) == (1, 2)
    assert (service.audit_slot_count({service.ENV_MAX_CONCURRENT: "3"}), service.monthly_slot_count(
        {service.ENV_MAX_CONCURRENT: "3"})) == (3, 3)
    env = {service.ENV_MAX_CONCURRENT: "3", service.ENV_AUDIT_SLOTS: "1", service.ENV_MONTHLY_SLOTS: "5"}
    assert (service.audit_slot_count(env), service.monthly_slot_count(env)) == (1, 5)
    assert service.max_concurrent_audits({}) == service.DEFAULT_MAX_CONCURRENT == 2


def test_작업자_수_env_기본값과_잘못된_값() -> None:
    assert service.audit_workers({}) == 4
    assert service.audit_workers({service.ENV_AUDIT_WORKERS: "1"}) == 1
    cases = [(service.audit_workers, {service.ENV_AUDIT_WORKERS: "0"}), (service.audit_slot_count, {service.ENV_AUDIT_SLOTS: "0"}),
             (service.monthly_slot_count, {service.ENV_MONTHLY_SLOTS: "x"})]
    for parse, env in cases:
        with pytest.raises(ValueError):
            parse(env)


@contextmanager
def _serve(llm_factory: Any, **kwargs: Any) -> Iterator[str]:
    server = service.create_server(
        ("127.0.0.1", 0), api_factory=lambda uid: _FakeBeApi(_base_be_routes()), llm_client_factory=llm_factory,
        defect_llm_client_factory=_mock_defect, use_embeddings=False, **kwargs,
    )
    thread = threading.Thread(target=lambda: server.serve_forever(poll_interval=0.02), daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


@pytest.mark.parametrize(
    ("first", "second", "busy_code"),
    [("/explanation-audits", "/monthly-causes", "MONTHLY_CAUSES_BUSY"),
     ("/monthly-causes", "/explanation-audits", "EXPLANATION_AUDIT_BUSY")],
)
def test_한_경로의_슬롯이_차도_다른_경로는_BUSY가_아니다(first: str, second: str, busy_code: str) -> None:
    entered, release = threading.Event(), threading.Event()
    calls: list[int] = []

    def blocking(max_calls: int) -> LLMClient:
        calls.append(max_calls)
        if len(calls) == 1:  # 처음 들어온 요청만 붙잡는다
            entered.set()
            release.wait(5)
        return _mock_primary(max_calls)

    with _serve(blocking, max_concurrent=1) as base:
        holder = threading.Thread(target=lambda: _post_json(f"{base}{first}", REQUEST))
        holder.start()
        assert entered.wait(5)
        status, data = _post_json(f"{base}{second}", REQUEST)
        same_status, same_data = _post_json(f"{base}{first}", REQUEST)
        release.set()
        holder.join(5)

    assert data != {"error": busy_code}
    assert same_status == 503 and same_data["error"].endswith("BUSY")  # 같은 경로는 여전히 BUSY


def test_서비스는_작업자_수를_넘기면_소명마다_독립_클라이언트로_병렬_검증한다() -> None:
    created: list[int] = []

    def primary(max_calls: int) -> LLMClient:
        created.append(max_calls)
        return _mock_primary(max_calls)

    with _serve(primary, audit_workers=2) as base:
        status, data = _post_json(f"{base}/explanation-audits", REQUEST)

    assert status == 200 and data["total_count"] >= 1
    assert service.PER_DOC_PRIMARY_CALLS in created  # 건별 클라이언트는 건별 상한으로 만든다


@pytest.mark.parametrize("module_file", ["explanation_audits.py", "explanation_audit_service.py"])
def test_금지_import가_없고_함수가_50줄_미만이다(module_file: str) -> None:
    tree = ast.parse((ANALYSIS_DIR / module_file).read_text(encoding="utf-8"))
    imported = {
        (alias.name if isinstance(node, ast.Import) else node.module or "").split(".")[0]
        for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom))
        for alias in (node.names if isinstance(node, ast.Import) else [node])
    }
    assert not (imported & {"openai", "chromadb"})
    assert [
        node.name for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and (node.end_lineno or 0) - node.lineno + 1 >= 50
    ] == []
