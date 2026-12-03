"""CELL-227 B안 `POST /monthly-causes` HTTP 입구·당월 전용 로더 테스트 (TDD, 100% Mock)."""
from __future__ import annotations

import ast
from collections.abc import Iterator
from contextlib import contextmanager
import hashlib
import json
import logging
from pathlib import Path
import threading
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from contracts import ImpactNature, ReasonTag
from explanation_audit_service import (
    MONTHLY_CAUSES_PATH,
    CycleNotFound,
    MonthMismatch,
    create_server,
    load_audit_inputs,
    load_audit_inputs_with_stats,
    load_monthly_cause_inputs_with_stats,
)
from llm_client import LLMClient

ANALYSIS_DIR = Path(__file__).resolve().parents[1]
YM = "2026-10"
REQUEST = {"user_id": "1", "cycle_id": "10", "year_month": YM}
OPEX_SHEET = "OpEx_세부_IFRS15後"
REVENUE_SHEET = "매출_세부_IFRS15後"


class _FakeBeApi:
    def __init__(self, routes: dict[str, Any]) -> None:
        self.routes = routes
        self.calls: list[str] = []

    def get(self, path: str) -> Any:
        self.calls.append(path)
        if path not in self.routes:
            raise AssertionError(f"예상하지 못한 BE API 호출: {path}")
        val = self.routes[path]
        if isinstance(val, Exception):
            raise val
        return val


class _FakeApiError(Exception):
    def __init__(self, status: int) -> None:
        super().__init__(f"{status} FAKE")
        self.status = status


def _base_routes(*, include_unexplained: bool = True) -> dict[str, Any]:
    """당월 승인 집계(매출+비용) + 최신 갭(마케팅비 소명 1건) + 과거 회차(호출 금지 검증용)."""
    org_values = [
        {"ledger_id": 1, "period_month": f"{YM}-01", "account_key": "무선매출", "value_type": "PLAN", "approved_amount": "500000"},
        {"ledger_id": 1, "period_month": f"{YM}-01", "account_key": "무선매출", "value_type": "ACTUAL", "approved_amount": "520000"},
    ]
    if include_unexplained:
        org_values.extend([
            {"ledger_id": 1, "period_month": f"{YM}-01", "account_key": "전력비", "value_type": "PLAN", "approved_amount": "100000"},
            {"ledger_id": 1, "period_month": f"{YM}-01", "account_key": "전력비", "value_type": "ACTUAL", "approved_amount": "110000"},
        ])
    return {
        "/me": {"user": {"app_user_id": 1, "app_user_role": "PLANNER", "app_user_active": True}},
        "/cycles": [
            {"collection_cycle_id": 10, "collection_cycle_planning_year": 2026, "collection_cycle_collection_month": f"{YM}-01"},
            {"collection_cycle_id": 9, "collection_cycle_planning_year": 2026, "collection_cycle_collection_month": "2026-09-01"},
            {"collection_cycle_id": 2, "collection_cycle_planning_year": 2025, "collection_cycle_collection_month": "2025-12-01"},
        ],
        "/organizations": [{"organization_id": 100, "organization_name": "사업부A"}],
        "/aggregates?collection_cycle_id=10": {
            "used_versions": [{"review_event": {"parse_run_id": 300}, "ledger": {"ledger_id": 1, "organization_id": 100}}],
            "organization_values": org_values,
        },
        "/parse-runs/300/grid": {
            "sheets": [
                {"version_sheet_id": 1, "version_sheet_sheet_name": REVENUE_SHEET},
                {"version_sheet_id": 2, "version_sheet_sheet_name": OPEX_SHEET},
            ],
            "rows": [
                {"data_row_id": 1, "version_sheet_id": 1, "data_row_account_key": "무선매출", "data_row_account_path": "무선매출"},
                {"data_row_id": 2, "version_sheet_id": 2, "data_row_account_key": "전력비", "data_row_account_path": "전력비"},
            ],
        },
        f"/gap-analysis?collection_cycle_id=10&period_month={YM}&comparison_basis=PLAN": {
            "rows": [{
                "data_row_id": 11, "organization_id": 100, "data_row_account_key": "마케팅비",
                "data_row_account_path": "마케팅비", "parse_run_id": 310, "version_sheet_id": 2,
            }],
            "cells": [
                {
                    "cell_value_id": 600, "data_row_id": 11, "cell_value_period_kind": "MONTH",
                    "cell_value_value_kind": "AMOUNT", "cell_value_period_start": f"{YM}-01",
                    "cell_value_value_type": "PLAN", "cell_value_normalized_value": "200000",
                },
                {
                    "cell_value_id": 601, "data_row_id": 11, "cell_value_period_kind": "MONTH",
                    "cell_value_value_kind": "AMOUNT", "cell_value_period_start": f"{YM}-01",
                    "cell_value_value_type": "ACTUAL", "cell_value_normalized_value": "250000",
                },
            ],
            "gaps": [{
                "gap_cell_id": 701, "baseline_cell_value_id": 600, "current_cell_value_id": 601,
                "gap_cell_delta_value": "50000",
            }],
        },
        "/parse-runs/310/grid": {
            "sheets": [{"version_sheet_id": 2, "version_sheet_sheet_name": OPEX_SHEET}],
            "rows": [{"data_row_id": 11, "version_sheet_id": 2, "data_row_account_key": "마케팅비", "data_row_account_path": "마케팅비"}],
        },
        "/submissions?collection_cycle_id=10": [{
            "ledger": {"ledger_id": 1, "organization_id": 100},
            "versions": [{"document_version_id": 501, "document_version_workflow_status": "SUBMITTED"}],
        }],
        f"/gap-analysis/reasons?collection_cycle_id=10&period_month={YM}": [{
            "reason": {"gap_reason_id": 101, "document_version_id": 501},
            "revisions": [{
                "reason_revision_id": 901,
                "reason_revision_reason_kind": "ORIGINAL",
                "reason_revision_revision_no": 1,
                "reason_revision_submitted_at": "2026-10-15T10:00:00Z",
                "reason_revision_content": "신규 단말 출시에 따른 마케팅 프로모션 확대.",
            }],
            "links": [{"gap_cell_id": 701, "reason_revision_id": 901}],
        }],
    }


def _mock_tagging_client(max_calls: int) -> LLMClient:
    def tag_batch(prompt: str, model: Any, system_prompt: str | None) -> dict[str, Any]:
        items = [
            {
                "doc_id": row["doc_id"],
                "evidence_quote": "마케팅 프로모션 확대",
                "normalized_cause": "신규 단말 출시에 따른 마케팅 프로모션 비용 확대.",
                "short_title": "신규 단말 프로모션",
                "primary_tag": ReasonTag.PROMOTION_MKT.value,
                "impact_nature": ImpactNature.ONE_OFF.value,
                "needs_followup": False,
            }
            for row in json.loads(prompt)
        ]
        return {"items": items}

    return LLMClient(use_mock=True, mock_structured=tag_batch, max_calls=max_calls)


@contextmanager
def _serving(
    *,
    routes: dict[str, Any] | None = None,
    api_factory: Any = None,
    llm_factory: Any = None,
    max_concurrent: int | None = None,
    max_docs: int | None = None,
    use_embeddings: bool = False,
) -> Iterator[str]:
    resolved_routes = _base_routes() if routes is None else routes
    server = create_server(
        ("127.0.0.1", 0),
        api_factory=api_factory or (lambda uid: _FakeBeApi(resolved_routes)),
        llm_client_factory=llm_factory or _mock_tagging_client,
        use_embeddings=use_embeddings,
        max_concurrent=max_concurrent,
        max_docs=max_docs,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def _post_json(url: str, payload: dict[str, Any]) -> tuple[int, dict[str, Any], dict[str, str]]:
    req = Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8")), dict(resp.headers.items())
    except HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8")), dict(err.headers.items())


# ---------- 1. 당월 전용 입력 로더 ----------


def test_monthly_cause_loader_skips_history_cycles_and_keeps_unexplained_cells() -> None:
    api = _FakeBeApi(_base_routes())
    loaded = load_monthly_cause_inputs_with_stats(api, cycle_id="10", year_month=YM)

    # 과거 회차(9, 2)의 집계·버전·갭·소명은 단 한 번도 호출하지 않는다
    assert not any("collection_cycle_id=9" in call or "collection_cycle_id=2" in call for call in api.calls)
    assert all(row.year_month == YM for row in loaded.monthly_pnl)
    assert {row.account_code for row in loaded.monthly_pnl} == {"무선매출", "전력비", "마케팅비"}
    assert len(loaded.explanations) == 1
    assert loaded.explanations[0].metadata.account_code == "마케팅비"


def test_monthly_cause_loader_raises_on_missing_cycle_or_month_mismatch() -> None:
    api = _FakeBeApi(_base_routes())
    with pytest.raises(CycleNotFound):
        load_monthly_cause_inputs_with_stats(api, cycle_id="999", year_month=YM)
    with pytest.raises(MonthMismatch):
        load_monthly_cause_inputs_with_stats(api, cycle_id="10", year_month="2026-09")


# ---------- 2. POST /monthly-causes HTTP 계약 ----------


def test_monthly_causes_happy_path_reconciles_and_uses_short_title(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO):
        with _serving() as base_url:
            status, data, headers = _post_json(f"{base_url}{MONTHLY_CAUSES_PATH}", REQUEST)

    assert status == 200
    assert headers.get("Cache-Control") == "no-store"
    assert data["year_month"] == YM
    # 매출 +20,000, 전력비 -10,000, 마케팅비 -50,000 => 영업이익 영향 -40,000
    assert data["operating_profit"]["profit_impact"] == -40000
    assert len(data["causes"]) == 1
    assert data["causes"][0]["name"] == "신규 단말 프로모션"
    assert data["causes"][0]["summary"] == "신규 단말 출시에 따른 마케팅 프로모션 비용 확대."
    assert data["causes"][0]["profit_impact"] == -50000
    assert {u["account_code"]: u["profit_impact"] for u in data["unexplained"]} == {"무선매출": 20000, "전력비": -10000}
    messages = " ".join(r.getMessage() for r in caplog.records)
    assert "elapsed=" in messages
    assert "프로모션" not in messages and "50000" not in messages


def test_monthly_causes_auth_validation_and_error_codes() -> None:
    # 400: 잘못된 입력 및 회차월 불일치
    with _serving() as base_url:
        assert _post_json(f"{base_url}{MONTHLY_CAUSES_PATH}", {**REQUEST, "year_month": "2026-09"})[:2] == (
            400, {"error": "INVALID_REQUEST"},
        )
        assert _post_json(f"{base_url}{MONTHLY_CAUSES_PATH}", {**REQUEST, "user_id": "abc"})[:2] == (
            400, {"error": "INVALID_REQUEST"},
        )
        # 404: 없는 회차
        assert _post_json(f"{base_url}{MONTHLY_CAUSES_PATH}", {**REQUEST, "cycle_id": "999"})[:2] == (
            404, {"error": "NOT_FOUND"},
        )

    # 403: PLANNER 아님 / BE 403
    non_planner = _base_routes()
    non_planner["/me"] = {"user": {"app_user_id": 1, "app_user_role": "SUBMITTER", "app_user_active": True}}
    with _serving(routes=non_planner) as base_url:
        assert _post_json(f"{base_url}{MONTHLY_CAUSES_PATH}", REQUEST)[:2] == (403, {"error": "FORBIDDEN"})
    with _serving(api_factory=lambda uid: _FakeBeApi({"/me": _FakeApiError(403)})) as base_url:
        assert _post_json(f"{base_url}{MONTHLY_CAUSES_PATH}", REQUEST)[:2] == (403, {"error": "FORBIDDEN"})


def test_monthly_causes_503_unavailable_busy_and_too_many_docs(caplog: pytest.LogCaptureFixture) -> None:
    # 503 UNAVAILABLE (원문 로그 미노출)
    with caplog.at_level(logging.WARNING):
        with _serving(api_factory=lambda uid: _FakeBeApi({"/me": TimeoutError("민감 원문 50000")})) as base_url:
            assert _post_json(f"{base_url}{MONTHLY_CAUSES_PATH}", REQUEST)[:2] == (
                503, {"error": "MONTHLY_CAUSES_UNAVAILABLE"},
            )
    assert not any("민감 원문" in r.getMessage() or "50000" in r.getMessage() for r in caplog.records)

    # 503 TOO_MANY_DOCS (LLM 호출 0회)
    routes = _base_routes()
    routes[f"/gap-analysis/reasons?collection_cycle_id=10&period_month={YM}"].append({
        "reason": {"gap_reason_id": 102, "document_version_id": 501},
        "revisions": [{
            "reason_revision_id": 902,
            "reason_revision_reason_kind": "ORIGINAL",
            "reason_revision_revision_no": 1,
            "reason_revision_submitted_at": "2026-10-15T11:00:00Z",
            "reason_revision_content": "추가 소명.",
        }],
        "links": [{"gap_cell_id": 701, "reason_revision_id": 902}],
    })
    called = False

    def _boom_llm(max_calls: int) -> LLMClient:
        nonlocal called
        called = True
        raise AssertionError("상한 초과 시 LLMClient를 생성하면 안 됩니다")

    with _serving(routes=routes, max_docs=1, llm_factory=_boom_llm) as base_url:
        assert _post_json(f"{base_url}{MONTHLY_CAUSES_PATH}", REQUEST)[:2] == (
            503, {"error": "MONTHLY_CAUSES_TOO_MANY_DOCS"},
        )
    assert called is False

    # 503 BUSY (동시성 슬롯 가득 참)
    entered, release = threading.Event(), threading.Event()

    def _blocking_llm(max_calls: int) -> LLMClient:
        entered.set()
        release.wait(timeout=5)
        return _mock_tagging_client(max_calls)

    with _serving(max_concurrent=1, llm_factory=_blocking_llm) as base_url:
        first_result: list[int] = []
        worker = threading.Thread(
            target=lambda: first_result.append(_post_json(f"{base_url}{MONTHLY_CAUSES_PATH}", REQUEST)[0]),
        )
        worker.start()
        assert entered.wait(timeout=3)
        busy_status, busy_data, _ = _post_json(f"{base_url}{MONTHLY_CAUSES_PATH}", REQUEST)
        release.set()
        worker.join(timeout=5)

    assert busy_status == 503 and busy_data == {"error": "MONTHLY_CAUSES_BUSY"}
    assert first_result == [200]


# ---------- 2-1. 승인 집계와 최신 갭을 합칠 때의 정합성 ----------


def _multi_row_marketing_routes() -> dict[str, Any]:
    """마케팅비가 하위 행 둘(계획 200,000+100,000 / 실적 250,000+105,000)이고, 그중 한 행만 갭 목록에 있다."""
    routes = _base_routes()
    routes["/aggregates?collection_cycle_id=10"]["organization_values"].extend(
        {"ledger_id": 1, "period_month": f"{YM}-01", "account_key": "마케팅비", "value_type": vt, "approved_amount": amount}
        for vt, amount in (("PLAN", "200000"), ("PLAN", "100000"), ("ACTUAL", "250000"), ("ACTUAL", "105000"))
    )
    routes["/parse-runs/300/grid"]["rows"].extend(
        {"data_row_id": row_id, "version_sheet_id": 2, "data_row_account_key": "마케팅비", "data_row_account_path": path}
        for row_id, path in ((3, "마케팅비 > 단말"), (4, "마케팅비 > 대리점"))
    )
    return routes


def test_계획이_같아도_승인_격자에서_같은_계정_행이_둘이면_승인값을_유지한다() -> None:
    routes = _multi_row_marketing_routes()
    values = routes["/aggregates?collection_cycle_id=10"]["organization_values"]
    values[:] = [v for v in values if v["account_key"] != "마케팅비" or v["value_type"] != "PLAN"]
    values.extend(  # 계획은 한 행에만 있어 합계가 갭의 계획과 같지만 실적은 두 행의 합이다
        {"ledger_id": 1, "period_month": f"{YM}-01", "account_key": "마케팅비", "value_type": "PLAN", "approved_amount": a}
        for a in ("200000", "0")
    )

    loaded = load_monthly_cause_inputs_with_stats(_FakeBeApi(routes), cycle_id="10", year_month=YM)

    cell = next(row for row in loaded.monthly_pnl if row.account_code == "마케팅비")
    assert (cell.base_amount, cell.curr_amount) == (200000, 355000)
    assert loaded.excluded_counts == {"PARTIAL_ROW_GAP_KEPT_APPROVED": 1}


def test_하위_행_갭_하나가_집계_합계를_덮어쓰지_않고_승인값을_유지한다() -> None:
    loaded = load_monthly_cause_inputs_with_stats(_FakeBeApi(_multi_row_marketing_routes()), cycle_id="10", year_month=YM)

    cell = next(row for row in loaded.monthly_pnl if row.account_code == "마케팅비")
    assert (cell.base_amount, cell.curr_amount) == (300000, 355000)
    assert loaded.excluded_counts == {"PARTIAL_ROW_GAP_KEPT_APPROVED": 1}
    assert [doc.metadata.account_code for doc in loaded.explanations] == ["마케팅비"]  # 소명은 그 칸에 그대로 붙는다


def test_감사_입력은_기존처럼_최신_갭으로_덮어쓴다() -> None:
    routes = _multi_row_marketing_routes()
    routes["/submissions?collection_cycle_id=9"] = []  # 직전 월 이력: 승인본 없음
    pnl, _ = load_audit_inputs(_FakeBeApi(routes), cycle_id="10", year_month=YM)

    cell = next(row for row in pnl if row.account_code == "마케팅비" and row.year_month == YM)
    assert (cell.base_amount, cell.curr_amount) == (200000, 250000)


def test_계획이_같고_실적만_바뀐_재제출은_최신_갭으로_덮어쓰고_센다() -> None:
    routes = _base_routes()
    routes["/aggregates?collection_cycle_id=10"]["organization_values"].extend(
        {"ledger_id": 1, "period_month": f"{YM}-01", "account_key": "마케팅비", "value_type": vt, "approved_amount": amount}
        for vt, amount in (("PLAN", "200000"), ("ACTUAL", "230000"))
    )
    routes["/parse-runs/300/grid"]["rows"].append(
        {"data_row_id": 3, "version_sheet_id": 2, "data_row_account_key": "마케팅비", "data_row_account_path": "마케팅비"},
    )

    loaded = load_monthly_cause_inputs_with_stats(_FakeBeApi(routes), cycle_id="10", year_month=YM)

    cell = next(row for row in loaded.monthly_pnl if row.account_code == "마케팅비")
    assert (cell.base_amount, cell.curr_amount) == (200000, 250000)
    assert loaded.cell_sources == {"approved_cells": 3, "gap_only_cells": 0, "overridden_cells": 1}
    assert loaded.excluded_counts == {}


def test_응답에_영업이익이_어떤_입력으로_계산됐는지_범위를_싣는다() -> None:
    with _serving() as base_url:
        status, data, _ = _post_json(f"{base_url}{MONTHLY_CAUSES_PATH}", REQUEST)

    assert status == 200
    # 승인 집계 2칸(무선매출·전력비) + 승인 집계에 없고 최신 제출본 갭으로만 채운 1칸(마케팅비)
    assert data["input_coverage"] == {
        "approved_cells": 2, "gap_only_cells": 1, "overridden_cells": 0, "excluded_counts": {},
    }


# ---------- 2-2. 다중 행 계정의 행별 복원(월간 경로 전용) ----------

MKT_ROWS = {"MKT|단말": (11, 200000, 250000), "MKT|대리점": (12, 100000, 105000), "MKT|기타": (13, 50000, 40000)}
GAP_ROW_KEYS = ("MKT|단말", "MKT|기타")  # 대리점 행은 임계 이하라 갭 목록에 없다


def _row_hash(business_key: str) -> str:
    return hashlib.sha1(business_key.encode("utf-8")).hexdigest()[:8]


def _amount_cells(row_id: int, plan: int, actual: int) -> list[dict[str, Any]]:
    return [
        {
            "cell_value_id": row_id * 10 + offset, "data_row_id": row_id, "cell_value_period_kind": "MONTH",
            "cell_value_value_kind": "AMOUNT", "cell_value_period_start": f"{YM}-01",
            "cell_value_value_type": value_type, "cell_value_normalized_value": str(amount),
        }
        for offset, (value_type, amount) in enumerate((("PLAN", plan), ("ACTUAL", actual)))
    ]


def _mkt_row(row_id: int, key: str | None, role: str = "DETAIL") -> dict[str, Any]:
    row = {
        "data_row_id": row_id, "parse_run_id": 310, "version_sheet_id": 2, "organization_id": 100,
        "data_row_account_key": "마케팅비", "data_row_account_path": "마케팅비", "data_row_row_role": role,
    }
    return row if key is None else {**row, "data_row_business_key": key}


def _row_level_routes() -> dict[str, Any]:
    """마케팅비가 하위 행 셋(단말·대리점·기타)이고 갭 목록에는 단말·기타만 있다. 소계 행도 격자에 있다."""
    routes = _base_routes()
    grid_rows = [_mkt_row(row_id, key) for key, (row_id, _, _) in MKT_ROWS.items()]
    grid_rows.append(_mkt_row(19, "MKT|소계", "SUBTOTAL"))
    grid_cells = [cell for _, (row_id, plan, actual) in MKT_ROWS.items() for cell in _amount_cells(row_id, plan, actual)]
    grid_cells += _amount_cells(19, 350000, 395000)
    routes["/parse-runs/310/grid"] = {
        "sheets": [{"version_sheet_id": 2, "version_sheet_sheet_name": OPEX_SHEET}], "rows": grid_rows, "cells": grid_cells,
    }
    gap_key = f"/gap-analysis?collection_cycle_id=10&period_month={YM}&comparison_basis=PLAN"
    gap_rows = [_mkt_row(MKT_ROWS[key][0], key) for key in GAP_ROW_KEYS]
    gap_cells = [c for key in GAP_ROW_KEYS for c in _amount_cells(MKT_ROWS[key][0], *MKT_ROWS[key][1:])]
    gaps = [
        {
            "gap_cell_id": 700 + MKT_ROWS[key][0], "baseline_cell_value_id": MKT_ROWS[key][0] * 10,
            "current_cell_value_id": MKT_ROWS[key][0] * 10 + 1, "gap_cell_delta_value": str(MKT_ROWS[key][2] - MKT_ROWS[key][1]),
        }
        for key in GAP_ROW_KEYS
    ]
    routes[gap_key] = {"rows": gap_rows, "cells": gap_cells, "gaps": gaps}
    reasons = routes[f"/gap-analysis/reasons?collection_cycle_id=10&period_month={YM}"]
    reasons[0]["links"] = [{"gap_cell_id": 700 + MKT_ROWS[key][0], "reason_revision_id": 901} for key in GAP_ROW_KEYS]
    return routes


def _marketing_cells(loaded: Any) -> list[Any]:
    return [row for row in loaded.monthly_pnl if row.account_code.startswith("마케팅비")]


def test_다중_행_계정은_임계_이하_행까지_격자에서_행별로_복원하고_소계_행은_뺀다() -> None:
    loaded = load_monthly_cause_inputs_with_stats(_FakeBeApi(_row_level_routes()), cycle_id="10", year_month=YM)

    cells = _marketing_cells(loaded)
    assert {row.account_code: row.gap_amount for row in cells} == {
        f"마케팅비#row:{_row_hash(key)}": MKT_ROWS[key][2] - MKT_ROWS[key][1] for key in MKT_ROWS
    }
    assert sum(row.base_amount for row in cells) == 350000 and sum(row.curr_amount for row in cells) == 395000
    assert loaded.excluded_counts == {}
    assert loaded.cell_sources == {"approved_cells": 2, "gap_only_cells": 1, "overridden_cells": 0}


def test_같은_소명이_여러_행에_연결되면_행마다_다른_doc_id와_행_갭을_가진다() -> None:
    loaded = load_monthly_cause_inputs_with_stats(_FakeBeApi(_row_level_routes()), cycle_id="10", year_month=YM)

    docs = {doc.doc_id: doc for doc in loaded.explanations}
    expected = {f"reason-101-마케팅비-{YM}-r{_row_hash(key)}" for key in GAP_ROW_KEYS}
    assert set(docs) == expected
    assert sorted(doc.metadata.gap_amount for doc in docs.values()) == [-10000, 50000]
    assert all(doc.metadata.account_code.startswith("마케팅비#row:") for doc in docs.values())


def _drop_business_key(routes: dict[str, Any]) -> None:
    routes["/parse-runs/310/grid"]["rows"][1].pop("data_row_business_key")


def _poison_amount(routes: dict[str, Any]) -> None:
    routes["/parse-runs/310/grid"]["cells"][3]["cell_value_normalized_value"] = "1.5"


def _drop_plan_cell(routes: dict[str, Any]) -> None:
    routes["/parse-runs/310/grid"]["cells"].pop(2)


@pytest.mark.parametrize(
    ("break_grid", "code"),
    [(_drop_business_key, "ROW_KEY_MISSING"), (_poison_amount, "NON_INTEGER_AMOUNT"), (_drop_plan_cell, "ROW_AMOUNT_MISSING")],
)
def test_행_금액을_다_얻지_못하면_행_분해를_포기하고_기존_규칙을_따른다(break_grid: Any, code: str) -> None:
    routes = _row_level_routes()
    break_grid(routes)

    loaded = load_monthly_cause_inputs_with_stats(_FakeBeApi(routes), cycle_id="10", year_month=YM)

    assert _marketing_cells(loaded) == []  # 승인 집계에 없던 계정이라 합계를 만들 수 없다
    assert loaded.explanations == []
    assert loaded.excluded_counts == {code: 1, "DUPLICATE_ACCOUNT_GAP": 2, "REASON_WITHOUT_GAP": 1}


def test_미승인_다중_행_계정의_계정명은_행_경로로_유지한다() -> None:
    routes = _row_level_routes()
    for row in routes["/parse-runs/310/grid"]["rows"]:
        row["data_row_account_path"] = "판매비 > 마케팅비"

    loaded = load_monthly_cause_inputs_with_stats(_FakeBeApi(routes), cycle_id="10", year_month=YM)

    assert {row.account_name for row in _marketing_cells(loaded)} == {"판매비 > 마케팅비"}


def test_같은_계정에_행_키가_중복되면_행_분해를_포기하고_기존_규칙을_따른다() -> None:
    routes = _row_level_routes()
    routes["/parse-runs/310/grid"]["rows"][1]["data_row_business_key"] = "MKT|단말"

    loaded = load_monthly_cause_inputs_with_stats(_FakeBeApi(routes), cycle_id="10", year_month=YM)

    assert _marketing_cells(loaded) == []
    assert loaded.excluded_counts == {"AMBIGUOUS_ROW_MAPPING": 1, "DUPLICATE_ACCOUNT_GAP": 2, "REASON_WITHOUT_GAP": 1}


def test_연결_없이_계정_금액만_있는_소명은_다중_행_계정이면_모호해서_제외한다() -> None:
    routes = _row_level_routes()
    view = routes[f"/gap-analysis/reasons?collection_cycle_id=10&period_month={YM}"][0]
    view["links"] = []
    view["account_amounts"] = [{"data_row_account_key": "마케팅비"}]

    loaded = load_monthly_cause_inputs_with_stats(_FakeBeApi(routes), cycle_id="10", year_month=YM)

    assert loaded.explanations == []
    assert loaded.excluded_counts == {"AMBIGUOUS_ROW_MAPPING": 1}


def test_소명_검증_입력은_다중_행_계정을_그대로_중복_제외한다() -> None:
    routes = _row_level_routes()
    routes["/submissions?collection_cycle_id=9"] = []  # 직전 월 이력: 승인본 없음

    loaded = load_audit_inputs_with_stats(_FakeBeApi(routes), cycle_id="10", year_month=YM)

    assert loaded.excluded_counts == {"DUPLICATE_ACCOUNT_GAP": 2, "REASON_WITHOUT_GAP": 1}
    assert all("#row:" not in row.account_code for row in loaded.monthly_pnl)
    assert all("#row:" not in doc.metadata.account_code for doc in loaded.explanations)


def test_단일_행_계정의_doc_id와_계정_코드는_기존과_같다() -> None:
    loaded = load_monthly_cause_inputs_with_stats(_FakeBeApi(_base_routes()), cycle_id="10", year_month=YM)

    assert [(doc.doc_id, doc.metadata.account_code) for doc in loaded.explanations] == [(f"reason-101-마케팅비-{YM}", "마케팅비")]


def test_다중_행_응답은_가상_코드를_싣지_않고_원인_합과_소명_없음이_영업이익_차이와_같다() -> None:
    with _serving(routes=_row_level_routes()) as base_url:
        status, data, _ = _post_json(f"{base_url}{MONTHLY_CAUSES_PATH}", REQUEST)

    assert status == 200
    assert "#row:" not in json.dumps(data, ensure_ascii=False)
    explained = sum(cause["profit_impact"] for cause in data["causes"])
    assert explained + sum(u["profit_impact"] for u in data["unexplained"]) == data["operating_profit"]["profit_impact"]
    marketing = [u["profit_impact"] for u in data["unexplained"] if u["account_code"] == "마케팅비"]
    assert marketing == [-5000]  # 대리점 행 하나만 소명이 없다(행마다 나뉘지 않고 계정 하나로 나온다)
    assert data["input_coverage"] == {"approved_cells": 2, "gap_only_cells": 1, "overridden_cells": 0, "excluded_counts": {}}


# ---------- 3. 경계·함수 길이 가드 ----------


@pytest.mark.parametrize(
    "module_file",
    [
        "explanation_audit_service.py", "explanation_audit_inputs.py", "monthly_causes.py", "reason_tagger_cluster.py",
        "row_level_pnl.py",
    ],
)
def test_no_forbidden_imports_and_function_length_within_50_lines(module_file: str) -> None:
    tree = ast.parse((ANALYSIS_DIR / module_file).read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert not (imported & {"reconcile", "audit", "openai", "chromadb"})
    assert len((ANALYSIS_DIR / module_file).read_text(encoding="utf-8").splitlines()) < 800
    too_long = [
        (node.name, (node.end_lineno or node.lineno) - node.lineno + 1)
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and ((node.end_lineno or node.lineno) - node.lineno + 1) > 50
    ]
    assert too_long == []
