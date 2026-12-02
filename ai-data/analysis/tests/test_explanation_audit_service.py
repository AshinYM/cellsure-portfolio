"""CELL-227 B안 `POST /explanation-audits` HTTP 입구 단위·통합 테스트 (TDD, 100% Mock)."""
from __future__ import annotations

import ast
from collections.abc import Iterator
from contextlib import contextmanager
import http.client
import json
import logging
from pathlib import Path
import threading
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest
from pydantic import BaseModel

import explanation_audit_service as svc
from contracts import ApprovalStatus, ReconciliationStatus, SheetType
from explanation_audit_service import (
    AUDIT_CONFIRM_OVER_THRESHOLD,
    AUDIT_EXCLUDE_REJECTED,
    AUDIT_INCLUDE_UNAPPROVED,
    AUDIT_UNAPPROVED_REASON,
    DEFAULT_MAX_CONCURRENT,
    DEFAULT_MAX_TARGET_DOCS,
    DEFECT_LLM_MAX_TOKENS,
    DEFECT_LLM_TIMEOUT_SECONDS,
    ENV_DEFECT_MODEL,
    ENV_MAX_CONCURRENT,
    ENV_MAX_TARGET_DOCS,
    LLM_CALL_MARGIN,
    SOCKET_TIMEOUT_SECONDS,
    CycleNotFound,
    MonthMismatch,
    bind_address,
    create_handler,
    create_server,
    load_audit_inputs,
    map_be_approval_status,
    max_concurrent_audits,
    max_target_docs,
    parse_use_embeddings,
    resolve_defect_model,
    resolve_llm_model,
)
from llm_client import LLMClient

ANALYSIS_DIR = Path(__file__).resolve().parents[1]
YM = "2026-10"
REQUEST = {"user_id": "1", "cycle_id": "10", "year_month": YM}
OPEX_SHEET = "OpEx_세부_IFRS15後"
REVENUE_SHEET = "매출_세부_IFRS15後"


def _slot_response(*, direction: str = "INCREASE", impact_nature: str = "일회성") -> dict[str, Any]:
    return {
        "items": [
            {
                "placeholder_id": "DOC_01:AMT_01",
                "structural_cue": "DOC_01:AMT_01",
                "direction": direction,
                "is_duplicate_or_subtotal": False,
                "parent_placeholder_id": None,
                "impact_nature": impact_nature,
                "expected_reversal_month": None,
            },
        ],
    }


def _defect_response() -> dict[str, Any]:
    return {
        "evidence_quote": "구체적 운영 사유",
        "is_tautology": False,
        "is_vague_cause": False,
        "reasoning": "정상 소명",
    }


def _mock_primary(max_calls: int) -> LLMClient:
    return LLMClient(
        use_mock=True, mock_structured=lambda p, s, sp: s.model_validate(_slot_response()), max_calls=max_calls,
    )


def _mock_defect(max_calls: int) -> LLMClient:
    return LLMClient(
        use_mock=True, mock_structured=lambda p, s, sp: s.model_validate(_defect_response()), max_calls=max_calls,
    )


class _FakeBeApi:
    """BE REST API 목. 경로별 응답을 사전으로 돌려준다."""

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
    """cellsure_ax.ApiError 대역(status 속성만 같다)."""

    def __init__(self, status: int) -> None:
        super().__init__(f"{status} FAKE")
        self.status = status


# ---------- BE 응답 픽스처 (실제 BE 의미를 따른다) ----------
# - /aggregates 는 승인 사건의 승인분만 합산한다(승인 전 제출본 값은 없다).
# - /gap-analysis 는 제출 대상별 '최신 버전'의 기준 초과 갭만 준다(PLAN 기준 셀 + 현재 셀 + 차이).
# - 버전 상태는 PENDING_REVIEW / APPROVED / REJECTED / SUPERSEDED 이다.


def _cell(cell_id: int, row_id: int, ym: str, value_type: str, value: str) -> dict[str, Any]:
    return {
        "cell_value_id": cell_id, "data_row_id": row_id, "cell_value_period_start": f"{ym}-01",
        "cell_value_period_kind": "MONTH", "cell_value_value_type": value_type,
        "cell_value_value_kind": "AMOUNT", "cell_value_normalized_value": value,
    }


def _gap_entry(
    *, account: str = "마케팅비", gap_id: int = 701, base: str = "200000", curr: str = "250000",
    curr_type: str = "ACTUAL", delta: str | None = "auto", row_id: int = 11, cell_base: int = 601,
    org: int = 10, run: int = 310, sheet: int = 2,
) -> dict[str, Any]:
    return {
        "account": account, "gap_id": gap_id, "base": base, "curr": curr, "curr_type": curr_type, "delta": delta,
        "row_id": row_id, "cell_base": cell_base, "org": org, "run": run, "sheet": sheet,
    }


def _overview(ym: str, *entries: dict[str, Any]) -> dict[str, Any]:
    rows, cells, gaps = [], [], []
    for e in entries:
        delta = str(int(e["curr"]) - int(e["base"])) if e["delta"] == "auto" else e["delta"]
        rows.append({
            "data_row_id": e["row_id"], "parse_run_id": e["run"], "version_sheet_id": e["sheet"],
            "organization_id": e["org"], "data_row_account_key": e["account"], "data_row_account_path": e["account"],
        })
        cells.append(_cell(e["cell_base"], e["row_id"], ym, "PLAN", e["base"]))
        cells.append(_cell(e["cell_base"] + 1, e["row_id"], ym, e["curr_type"], e["curr"]))
        gaps.append({
            "gap_cell_id": e["gap_id"], "baseline_cell_value_id": e["cell_base"],
            "current_cell_value_id": e["cell_base"] + 1, "gap_cell_delta_value": delta,
        })
    return {"comparisons": [], "rows": rows, "cells": cells, "gaps": gaps}


def _reason_view(
    *, reason_id: int, version_id: int, rev_id: int, text: str, gap_ids: list[int], ym: str,
    accounts: list[str] | None = None, kind: str = "ORIGINAL", submitted: bool = True,
) -> dict[str, Any]:
    return {
        "reason": {"gap_reason_id": reason_id, "document_version_id": version_id},
        "revisions": [{
            "reason_revision_id": rev_id, "reason_revision_revision_no": 1, "reason_revision_reason_kind": kind,
            "reason_revision_content": text,
            "reason_revision_submitted_at": f"{ym}-20T10:00:00Z" if submitted else None,
        }],
        "links": [{"reason_gap_id": i, "reason_revision_id": rev_id, "gap_cell_id": g} for i, g in enumerate(gap_ids)],
        "account_amounts": [{"data_row_account_key": a, "amount": "50000"} for a in (accounts or [])],
    }


def _aggregate(values: list[tuple[str, str, str]], *, approved: bool = True) -> dict[str, Any]:
    """(월, 값 유형, 금액) 목록을 마케팅비 계정의 승인 집계로 만든다."""
    return {
        "used_versions": [{
            "ledger": {"ledger_id": 100, "organization_id": 10},
            "review_event": {"review_event_id": 200, "parse_run_id": 300} if approved else None,
            "version": {"document_version_id": 500} if approved else None,
        }],
        "organization_values": [
            {"ledger_id": 100, "period_month": ym, "account_key": "마케팅비", "value_type": vt, "approved_amount": amt}
            for ym, vt, amt in values
        ] if approved else [],
    }


def _approved_grid(sheet_name: str = OPEX_SHEET) -> dict[str, Any]:
    return {
        "sheets": [{"version_sheet_id": 1, "version_sheet_sheet_name": sheet_name}],
        "rows": [{"data_row_id": 11, "version_sheet_id": 1, "data_row_account_key": "마케팅비",
                  "data_row_account_path": "마케팅비"}],
    }


HISTORY = [  # (회차, 월, 버전, 소명, 개정, 갭 ID, 기준값, 현재값)
    (8, "2026-08", 408, 88, 881, 788, "100000", "140000", "감속기 긴급 교체로 4천만원 증가 #일회성"),
    (6, "2026-06", 406, 86, 861, 786, "100000", "130000", "감속기 긴급 보수로 3천만원 증가 #일회성"),
]


def _base_be_routes(
    *,
    role: str = "PLANNER",
    active: bool = True,
    workflow_status: Any = "PENDING_REVIEW",
    reason_count: int = 1,
    include_history_cycles: bool = False,
    approved_target_month: bool = True,
    submitted_curr: str = "250000",
    reason_text: str = "신규 단말 프로모션 지원금 5천만원을 추가 집행했습니다.",
) -> dict[str, Any]:
    cycles = [{
        "collection_cycle_id": 10, "collection_cycle_planning_year": 2026,
        "collection_cycle_collection_month": "2026-10-01",
    }]
    approved_values = [("2026-09", "PLAN", "100000"), ("2026-09", "ACTUAL", "120000"),
                       ("2026-08", "PLAN", "100000"), ("2026-08", "ACTUAL", "140000"),
                       ("2026-06", "PLAN", "100000"), ("2026-06", "ACTUAL", "130000")]
    if approved_target_month:
        approved_values += [("2026-10", "PLAN", "200000"), ("2026-10", "ACTUAL", "250000")]
    routes: dict[str, Any] = {
        "/me": {"user": {"app_user_id": 1, "app_user_role": role, "app_user_active": active}},
        "/organizations": [{"organization_id": 10, "organization_name": "마케팅본부"}],
        "/aggregates?collection_cycle_id=10": _aggregate(approved_values),
        "/parse-runs/300/grid": _approved_grid(),
        "/parse-runs/310/grid": {"sheets": [{"version_sheet_id": 2, "version_sheet_sheet_name": OPEX_SHEET}],
                                 "rows": []},
        "/submissions?collection_cycle_id=10": [{
            "ledger": {"ledger_id": 100, "organization_id": 10},
            "versions": [{"document_version_id": 501, "document_version_workflow_status": workflow_status}],
        }],
        f"/gap-analysis?collection_cycle_id=10&period_month={YM}&comparison_basis=PLAN":
            _overview(YM, _gap_entry(curr=submitted_curr)),
        f"/gap-analysis/reasons?collection_cycle_id=10&period_month={YM}": [
            _reason_view(reason_id=101 + i, version_id=501, rev_id=901 + i, text=reason_text, gap_ids=[701], ym=YM,
                         accounts=["마케팅비"])
            for i in range(reason_count)
        ],
    }
    if include_history_cycles:
        for cid, ym, vid, rid, rev_id, gcell_id, base, curr, text in HISTORY:
            cycles.append({"collection_cycle_id": cid, "collection_cycle_planning_year": 2026,
                           "collection_cycle_collection_month": f"{ym}-01"})
            routes[f"/submissions?collection_cycle_id={cid}"] = [{
                "ledger": {"ledger_id": 100, "organization_id": 10},
                "versions": [{"document_version_id": vid, "document_version_workflow_status": "APPROVED"}],
            }]
            routes[f"/gap-analysis?collection_cycle_id={cid}&period_month={ym}&comparison_basis=PLAN"] = _overview(
                ym, _gap_entry(gap_id=gcell_id, base=base, curr=curr, cell_base=cid * 100, run=cid * 10 + 1,
                               sheet=cid))
            routes[f"/gap-analysis/reasons?collection_cycle_id={cid}&period_month={ym}"] = [
                _reason_view(reason_id=rid, version_id=vid, rev_id=rev_id, text=text, gap_ids=[gcell_id], ym=ym),
            ]
    routes["/cycles"] = cycles
    return routes


# ---------- 서버·요청 도우미 ----------


@contextmanager
def _serving(
    *, routes: dict[str, Any] | None = None, api_factory: Any | None = None, llm_factory: Any | None = None,
    defect_llm_factory: Any | None = None, use_embeddings: bool = False, max_concurrent: int | None = None,
    max_docs: int | None = None, defect_model: str | None = None,
) -> Iterator[int]:
    server = create_server(
        ("127.0.0.1", 0),
        api_factory=api_factory or (lambda user_id: _FakeBeApi(routes if routes is not None else _base_be_routes())),
        llm_client_factory=llm_factory or _mock_primary,
        defect_llm_client_factory=defect_llm_factory or _mock_defect,
        use_embeddings=use_embeddings,
        max_concurrent=max_concurrent,
        max_docs=max_docs,
        defect_model=defect_model,
    )
    thread = threading.Thread(target=lambda: server.serve_forever(poll_interval=0.02), daemon=True)
    thread.start()
    try:
        yield server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def _post_json(url: str, body: bytes | dict[str, Any]) -> tuple[int, dict[str, Any]]:
    raw = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = Request(url, data=raw, method="POST",
                  headers={"Content-Type": "application/json", "Content-Length": str(len(raw))})
    try:
        with urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8"))


def _run_server_call(
    *, payload: bytes | dict[str, Any] = REQUEST, path: str = "/explanation-audits", **serving: Any,
) -> tuple[int, dict[str, Any]]:
    with _serving(**serving) as port:
        return _post_json(f"http://127.0.0.1:{port}{path}", payload)


def _raw_request(
    port: int, *, headers: dict[str, str], body: bytes = b"", method: str = "POST", path: str = "/explanation-audits",
) -> tuple[int, bytes]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.putrequest(method, path)
        for key, value in headers.items():
            conn.putheader(key, value)
        conn.endheaders()
        if body:
            conn.send(body)
        resp = conn.getresponse()
        return resp.status, resp.read()
    finally:
        conn.close()


class _Boom:
    def __init__(self, exc: Exception) -> None:
        self.exc = exc

    def get(self, path: str) -> Any:
        raise self.exc


# ---------- 1. 패키지 경계 및 설정 상수 ----------


@pytest.mark.parametrize("module_file", ["explanation_audit_service.py", "explanation_audit_inputs.py"])
def test_package_boundary_no_direct_reconcile_audit_openai_imports(module_file: str) -> None:
    tree = ast.parse((ANALYSIS_DIR / module_file).read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert not (imported & {"reconcile", "audit", "openai", "chromadb"})


def test_default_policy_constants_and_env_parsing() -> None:
    assert AUDIT_INCLUDE_UNAPPROVED is True
    assert AUDIT_UNAPPROVED_REASON == "EXPLANATION_VERIFICATION"
    assert AUDIT_EXCLUDE_REJECTED is True
    assert AUDIT_CONFIRM_OVER_THRESHOLD is True
    assert DEFECT_LLM_MAX_TOKENS == 256
    assert DEFECT_LLM_TIMEOUT_SECONDS == 15
    assert LLM_CALL_MARGIN >= 4
    assert bind_address({}) == ("127.0.0.1", 8088)
    assert bind_address({"CELLSURE_EXPLANATION_AUDIT_HOST": "0.0.0.0", "CELLSURE_EXPLANATION_AUDIT_PORT": "9000"}) == (
        "0.0.0.0", 9000)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [(None, False), ("", False), ("false", False), ("0", False), ("no", False),
     ("true", True), ("TRUE", True), (" 1 ", True), ("yes", True)],
)
def test_parse_use_embeddings_variants(raw: str | None, expected: bool) -> None:
    env = {} if raw is None else {"CELLSURE_EXPLANATION_AUDIT_USE_EMBEDDINGS": raw}
    assert parse_use_embeddings(env) is expected


def test_max_concurrent_env_parsing_and_socket_timeout() -> None:
    assert max_concurrent_audits({}) == DEFAULT_MAX_CONCURRENT
    assert max_concurrent_audits({ENV_MAX_CONCURRENT: "3"}) == 3
    with pytest.raises(ValueError):
        max_concurrent_audits({ENV_MAX_CONCURRENT: "0"})
    assert create_handler(api_factory=lambda uid: _FakeBeApi({})).timeout == SOCKET_TIMEOUT_SECONDS


def test_default_defect_factory_limits_tokens_and_timeout() -> None:
    primary = svc._default_llm_client_factory(21)
    defect = svc._default_defect_llm_client_factory(15)
    assert primary.max_calls == 21
    assert (defect.max_calls, defect.max_tokens, defect.timeout_seconds) == (15, 256, 15)


# ---------- 2. 승인 상태 Fail-Closed 매핑 (BE 실제 열거값) ----------


@pytest.mark.parametrize(
    ("raw_status", "expected"),
    [
        ("APPROVED", ApprovalStatus.APPROVED),
        (" approved ", ApprovalStatus.APPROVED),
        ("REJECTED", ApprovalStatus.REJECTED),
        ("PENDING_REVIEW", ApprovalStatus.UNAPPROVED),
        ("SUPERSEDED", ApprovalStatus.UNAPPROVED),
        ("", ApprovalStatus.UNAPPROVED),
        (None, ApprovalStatus.UNAPPROVED),
        ("UNKNOWN_NEW_STATE", ApprovalStatus.UNAPPROVED),
        (123, ApprovalStatus.UNAPPROVED),
    ],
)
def test_map_be_approval_status_fail_closed(raw_status: Any, expected: ApprovalStatus) -> None:
    assert map_be_approval_status(raw_status) is expected


# ---------- 3. 요청 형식 오류(400), 권한 오류(403), 회차 없음(404), 경로 ----------


@pytest.mark.parametrize(
    "bad_payload",
    [
        b"not-json",
        b"[]",
        b"null",
        {},
        {"user_id": "1", "cycle_id": "10"},  # year_month 누락
        {"user_id": 1, "cycle_id": "10", "year_month": YM},  # int 거부
        {"user_id": "abc", "cycle_id": "10", "year_month": YM},
        {"user_id": "1", "cycle_id": "10", "year_month": "2026-13"},
        {"user_id": "1", "cycle_id": "10", "year_month": "2026-10-01"},
    ],
)
def test_invalid_request_returns_400(bad_payload: bytes | dict[str, Any]) -> None:
    status, data = _run_server_call(payload=bad_payload)
    assert status == 400
    assert isinstance(data, dict)


@pytest.mark.parametrize(
    "content_length",
    [None, "0", "-5", "abc", str(svc.MAX_BODY_BYTES + 1)],
)
def test_invalid_content_length_returns_400(content_length: str | None) -> None:
    headers = {"Content-Type": "application/json"}
    if content_length is not None:
        headers["Content-Length"] = content_length
    with _serving() as port:
        status, _ = _raw_request(port, headers=headers, body=b"{}")
    assert status == 400


def test_non_planner_and_inactive_planner_return_403() -> None:
    assert _run_server_call(routes=_base_be_routes(role="ORG_MEMBER"))[0] == 403
    assert _run_server_call(routes=_base_be_routes(active=False))[0] == 403


def test_be_rejecting_the_delegated_user_returns_403_and_other_failures_503() -> None:
    assert _run_server_call(api_factory=lambda uid: _Boom(_FakeApiError(403)))[0] == 403
    assert _run_server_call(api_factory=lambda uid: _Boom(_FakeApiError(401)))[0] == 403
    assert _run_server_call(api_factory=lambda uid: _Boom(_FakeApiError(500)))[0] == 503


@pytest.mark.parametrize("exc", [TimeoutError("t"), ConnectionResetError("r"), AttributeError("a"), KeyError("k")])
def test_unexpected_errors_still_return_structured_503(exc: Exception) -> None:
    status, data = _run_server_call(api_factory=lambda uid: _Boom(exc))
    assert status == 503
    assert data == {"error": "EXPLANATION_AUDIT_UNAVAILABLE"}


def test_malformed_me_response_returns_503() -> None:
    routes = _base_be_routes()
    routes["/me"] = {"unexpected": True}
    assert _run_server_call(routes=routes)[0] == 503


def test_unknown_cycle_returns_404() -> None:
    status, _ = _run_server_call(payload={**REQUEST, "cycle_id": "999"})
    assert status == 404


def test_year_month_that_differs_from_cycle_month_returns_400() -> None:
    status, _ = _run_server_call(payload={**REQUEST, "year_month": "2026-09"})
    assert status == 400


def test_health_endpoints_and_unknown_paths() -> None:
    with _serving() as port:
        assert _raw_request(port, headers={}, method="GET", path="/healthz") == (200, b'{"status": "ok"}')
        assert _raw_request(port, headers={}, method="GET", path="/readyz")[0] == 200
        assert _raw_request(port, headers={}, method="GET", path="/nope")[0] == 404
        assert _raw_request(port, headers={"Content-Length": "2"}, body=b"{}", path="/healthz")[0] == 404


# ---------- 4. 정상 응답 · 승인 전 제출본은 '최신 제출본' 갭으로 대조 ----------


def test_happy_path_returns_top_level_object_and_unapproved_status_label() -> None:
    status, data = _run_server_call()
    assert status == 200
    assert data["year_month"] == YM
    assert data["total_count"] == 1
    assert set(data["included_statuses"]) == {"APPROVED", "UNAPPROVED"}
    item = data["items"][0]
    assert item["report"]["approval_status"] == "UNAPPROVED"
    assert item["report"]["status_label"] == "[미승인]"
    assert item["report"]["reconciliation"]["status"] == ReconciliationStatus.MATCHED.value


def test_pending_version_is_audited_even_when_no_approved_aggregate_exists() -> None:
    routes = _base_be_routes()
    routes["/aggregates?collection_cycle_id=10"] = _aggregate([], approved=False)  # 승인 사건이 없는 원장
    status, data = _run_server_call(routes=routes)
    assert status == 200
    assert data["total_count"] == 1
    assert data["items"][0]["report"]["reconciliation"]["target_gap"] == 50_000


def test_gap_comes_from_the_submitted_version_not_the_stale_approved_aggregate() -> None:
    # 승인 집계의 당월 갭은 +50,000이지만 제출본(최신 버전)의 갭은 -30,000이다.
    routes = _base_be_routes(submitted_curr="170000", reason_text="판촉비 3천만원을 절감했습니다.")
    status, data = _run_server_call(routes=routes)
    assert status == 200
    assert data["items"][0]["report"]["reconciliation"]["target_gap"] == -30_000


def test_target_month_value_type_and_sheet_type_follow_the_submitted_cells() -> None:
    routes = _base_be_routes()
    overview = routes[f"/gap-analysis?collection_cycle_id=10&period_month={YM}&comparison_basis=PLAN"]
    overview["cells"][1]["cell_value_value_type"] = "ESTIMATE"
    routes["/parse-runs/310/grid"] = {"sheets": [{"version_sheet_id": 2, "version_sheet_sheet_name": REVENUE_SHEET}],
                                      "rows": []}
    pnl, docs = load_audit_inputs(_FakeBeApi(routes), cycle_id="10", year_month=YM)
    row = next(r for r in pnl if r.year_month == YM)
    assert (row.value_type.value, row.sheet_type, row.gap_amount) == ("ESTIMATE", SheetType.REVENUE, 50_000)
    assert docs[0].metadata.sheet_type is SheetType.REVENUE


def test_approved_aggregate_prefers_actual_over_estimate_for_past_months() -> None:
    routes = _base_be_routes()
    routes["/aggregates?collection_cycle_id=10"]["organization_values"].append(
        {"ledger_id": 100, "period_month": "2026-09", "account_key": "마케팅비", "value_type": "ESTIMATE",
         "approved_amount": "999999"})
    pnl, _ = load_audit_inputs(_FakeBeApi(routes), cycle_id="10", year_month=YM)
    september = next(r for r in pnl if r.year_month == "2026-09")
    assert (september.value_type.value, september.gap_amount) == ("ACTUAL", 20_000)


def test_zero_reasons_returns_200_with_included_statuses_and_zero_llm_calls() -> None:
    def _fail_llm(max_calls: int) -> LLMClient:
        def _boom(p: str, s: type[BaseModel], sp: str | None) -> BaseModel:
            raise AssertionError("0건이면 LLM을 호출하면 안 됩니다")

        return LLMClient(use_mock=True, mock_structured=_boom, max_calls=max_calls)

    status, data = _run_server_call(
        routes=_base_be_routes(reason_count=0), llm_factory=_fail_llm, defect_llm_factory=_fail_llm,
    )
    assert status == 200
    assert data["total_count"] == 0
    assert data["items"] == []
    assert set(data["included_statuses"]) == {"APPROVED", "UNAPPROVED"}


# ---------- 5. 데이터 로드 (직전 6개월 승인 이력 · 연도 경계 · 제외 사유) ----------


def test_history_comes_from_approved_versions_with_the_gap_they_explained() -> None:
    api = _FakeBeApi(_base_be_routes(include_history_cycles=True))
    pnl, docs = load_audit_inputs(api, cycle_id="10", year_month=YM)
    history = {d.metadata.year_month: d for d in docs if d.metadata.year_month != YM}
    assert {m: d.metadata.gap_amount for m, d in history.items()} == {"2026-08": 40_000, "2026-06": 30_000}
    assert all(d.metadata.approval_status is ApprovalStatus.APPROVED for d in history.values())
    assert all(d.metadata.sheet_type is SheetType.OPEX and d.metadata.tags == ["#일회성"] for d in history.values())
    assert {r.year_month for r in pnl} >= {"2026-10", "2026-09", "2026-08", "2026-06"}


def test_history_cycle_without_approved_version_is_not_loaded_at_all() -> None:
    routes = _base_be_routes(include_history_cycles=True)
    routes["/submissions?collection_cycle_id=8"][0]["versions"][0]["document_version_workflow_status"] = "REJECTED"
    del routes["/gap-analysis?collection_cycle_id=8&period_month=2026-08&comparison_basis=PLAN"]
    del routes["/gap-analysis/reasons?collection_cycle_id=8&period_month=2026-08"]
    api = _FakeBeApi(routes)  # 호출되면 AssertionError
    _, docs = load_audit_inputs(api, cycle_id="10", year_month=YM)
    assert {d.metadata.year_month for d in docs} == {YM, "2026-06"}


def test_history_doc_without_a_gap_row_is_dropped_instead_of_defaulted_to_zero() -> None:
    routes = _base_be_routes(include_history_cycles=True)
    routes["/gap-analysis?collection_cycle_id=8&period_month=2026-08&comparison_basis=PLAN"] = _overview("2026-08")
    _, docs = load_audit_inputs(_FakeBeApi(routes), cycle_id="10", year_month=YM)
    assert "2026-08" not in {d.metadata.year_month for d in docs}
    assert all(d.metadata.gap_amount != 0 for d in docs)


def test_history_across_a_planning_year_boundary_reads_the_previous_year_aggregate() -> None:
    routes = _base_be_routes()
    routes["/cycles"] = [
        {"collection_cycle_id": 20, "collection_cycle_planning_year": 2027, "collection_cycle_collection_month": "2027-02-01"},
        {"collection_cycle_id": 12, "collection_cycle_planning_year": 2026, "collection_cycle_collection_month": "2026-12-01"},
    ]
    routes["/aggregates?collection_cycle_id=20"] = _aggregate([], approved=False)
    routes["/aggregates?collection_cycle_id=12"] = _aggregate([("2026-12", "PLAN", "100000"), ("2026-12", "ACTUAL", "160000")])
    routes["/submissions?collection_cycle_id=20"] = []
    routes["/gap-analysis?collection_cycle_id=20&period_month=2027-02&comparison_basis=PLAN"] = _overview("2027-02")
    routes["/gap-analysis/reasons?collection_cycle_id=20&period_month=2027-02"] = []
    routes["/submissions?collection_cycle_id=12"] = [{
        "ledger": {"ledger_id": 100, "organization_id": 10},
        "versions": [{"document_version_id": 412, "document_version_workflow_status": "APPROVED"}],
    }]
    routes["/gap-analysis?collection_cycle_id=12&period_month=2026-12&comparison_basis=PLAN"] = _overview(
        "2026-12", _gap_entry(gap_id=712, base="100000", curr="160000", cell_base=1200))
    routes["/gap-analysis/reasons?collection_cycle_id=12&period_month=2026-12"] = [
        _reason_view(reason_id=92, version_id=412, rev_id=921, text="연말 설비 보수 6천만원.", gap_ids=[712], ym="2026-12"),
    ]
    api = _FakeBeApi(routes)
    pnl, docs = load_audit_inputs(api, cycle_id="20", year_month="2027-02")
    assert "/aggregates?collection_cycle_id=12" in api.calls
    assert any(r.year_month == "2026-12" and r.gap_amount == 60_000 for r in pnl)
    assert [(d.metadata.year_month, d.metadata.gap_amount) for d in docs] == [("2026-12", 60_000)]


def test_reason_without_links_falls_back_to_account_amounts_and_needs_a_gap_row() -> None:
    routes = _base_be_routes()
    view = routes[f"/gap-analysis/reasons?collection_cycle_id=10&period_month={YM}"][0]
    view["links"] = []
    _, docs = load_audit_inputs(_FakeBeApi(routes), cycle_id="10", year_month=YM)
    assert [d.doc_id for d in docs] == ["reason-101-마케팅비-2026-10"]
    view["account_amounts"] = [{"data_row_account_key": "광고비", "amount": "1"}]  # 갭 행이 없는 계정
    _, docs = load_audit_inputs(_FakeBeApi(routes), cycle_id="10", year_month=YM)
    assert docs == []


def test_skipped_inputs_are_counted_by_reason_code_without_amounts_or_text(caplog: pytest.LogCaptureFixture) -> None:
    routes = _base_be_routes()
    overview = routes[f"/gap-analysis?collection_cycle_id=10&period_month={YM}&comparison_basis=PLAN"]
    overview["cells"][1]["cell_value_normalized_value"] = "250000.5"  # 천원 정수가 아님 -> 갭 1건 제외
    with caplog.at_level(logging.INFO):
        pnl, docs = load_audit_inputs(_FakeBeApi(routes), cycle_id="10", year_month=YM)
    assert docs == []
    messages = " ".join(r.getMessage() for r in caplog.records)
    assert "NON_INTEGER_AMOUNT" in messages
    assert "250000" not in messages and "프로모션" not in messages


def test_gap_whose_delta_disagrees_with_its_cells_is_excluded(caplog: pytest.LogCaptureFixture) -> None:
    routes = _base_be_routes()
    overview = routes[f"/gap-analysis?collection_cycle_id=10&period_month={YM}&comparison_basis=PLAN"]
    overview["gaps"][0]["gap_cell_delta_value"] = "49000"  # 현재 − 기준(50,000)과 다르다
    with caplog.at_level(logging.INFO):
        _, docs = load_audit_inputs(_FakeBeApi(routes), cycle_id="10", year_month=YM)
    assert docs == []
    assert "GAP_DELTA_MISMATCH" in " ".join(r.getMessage() for r in caplog.records)


def test_gap_on_an_unmapped_sheet_is_excluded_with_a_reason_code(caplog: pytest.LogCaptureFixture) -> None:
    routes = _base_be_routes()
    routes["/parse-runs/310/grid"]["sheets"][0]["version_sheet_sheet_name"] = "기타_시트"
    routes["/aggregates?collection_cycle_id=10"] = _aggregate([], approved=False)  # 승인 집계의 계정 시트 폴백도 없다
    with caplog.at_level(logging.INFO):
        pnl, docs = load_audit_inputs(_FakeBeApi(routes), cycle_id="10", year_month=YM)
    assert (pnl, docs) == ([], [])
    assert "SHEET_UNMAPPED" in " ".join(r.getMessage() for r in caplog.records)


def test_non_integer_aggregate_amount_drops_only_that_month_and_account() -> None:
    routes = _base_be_routes()
    routes["/aggregates?collection_cycle_id=10"]["organization_values"].append(
        {"ledger_id": 100, "period_month": "2026-09", "account_key": "마케팅비", "value_type": "ACTUAL",
         "approved_amount": "10.5"})
    pnl, _ = load_audit_inputs(_FakeBeApi(routes), cycle_id="10", year_month=YM)
    months = {r.year_month for r in pnl}
    assert "2026-09" not in months and "2026-08" in months and "2026-10" in months


def test_planner_notes_are_not_audited() -> None:
    routes = _base_be_routes()
    reasons = routes[f"/gap-analysis/reasons?collection_cycle_id=10&period_month={YM}"]
    reasons[0]["revisions"][0]["reason_revision_reason_kind"] = "PLANNING"
    _, docs = load_audit_inputs(_FakeBeApi(routes), cycle_id="10", year_month=YM)
    assert docs == []


def test_duplicate_reason_text_for_the_same_cell_makes_distinct_docs() -> None:
    _, docs = load_audit_inputs(_FakeBeApi(_base_be_routes(reason_count=2)), cycle_id="10", year_month=YM)
    assert [d.doc_id for d in docs] == ["reason-101-마케팅비-2026-10", "reason-102-마케팅비-2026-10"]


def test_load_audit_inputs_errors() -> None:
    api = _FakeBeApi(_base_be_routes())
    with pytest.raises(CycleNotFound):
        load_audit_inputs(api, cycle_id="999", year_month=YM)
    with pytest.raises(MonthMismatch):
        load_audit_inputs(api, cycle_id="10", year_month="2026-09")


# ---------- 6. 예산 부족 시 LLM 0회 중단 (503) · LLM 예산식 · 임베딩 실패 시 200 degrade ----------


def test_budget_exceeded_aborts_before_any_llm_call_and_returns_503() -> None:
    call_count = 0

    def _tiny_llm(max_calls: int) -> LLMClient:
        def _structured(p: str, s: type[BaseModel], sp: str | None) -> BaseModel:
            nonlocal call_count
            call_count += 1
            return s.model_validate(_slot_response())

        # 의도적으로 max_calls=0으로 설정해 check_dry_run에서 즉시 차단되는지 검증
        return LLMClient(use_mock=True, mock_structured=_structured, max_calls=0)

    status, data = _run_server_call(llm_factory=_tiny_llm, defect_llm_factory=_tiny_llm)
    assert status == 503
    assert call_count == 0
    assert "5천만원" not in json.dumps(data, ensure_ascii=False)


@pytest.mark.parametrize("doc_count", [0, 1, 2])
def test_llm_call_budgets_scale_with_the_number_of_target_docs(doc_count: int) -> None:
    seen: dict[str, int] = {}

    def _primary(max_calls: int) -> LLMClient:
        seen["primary"] = max_calls
        return _mock_primary(max_calls)

    def _defect(max_calls: int) -> LLMClient:
        seen["defect"] = max_calls
        return _mock_defect(max_calls)

    status, _ = _run_server_call(
        routes=_base_be_routes(reason_count=doc_count), llm_factory=_primary, defect_llm_factory=_defect,
    )
    assert status == 200
    # 라벨링 N + 임베딩 1 + 재시도 여유(N + MARGIN) / 결함 N + 재시도 여유(N + MARGIN)
    assert seen["primary"] == 2 * doc_count + 1 + LLM_CALL_MARGIN
    assert seen["defect"] == max(1, 2 * doc_count + LLM_CALL_MARGIN)


def test_embedding_failure_still_returns_200_with_manual_followup() -> None:
    def _failing_embed(texts: list[str]) -> list[list[float]]:
        raise RuntimeError("gateway /v1/embeddings unavailable")

    def _make_primary(max_calls: int) -> LLMClient:
        return LLMClient(
            use_mock=True,
            mock_structured=lambda p, s, sp: s.model_validate(_slot_response(impact_nature="일회성")),
            mock_embedder=_failing_embed,
            max_calls=max_calls,
        )

    # 이력 소명 본문에 `#일회성`을 직접 적은 합성 데이터다(BE 응답에는 태그 필드가 없어 본문 해시태그만 읽는다).
    status, data = _run_server_call(
        routes=_base_be_routes(include_history_cycles=True), llm_factory=_make_primary, use_embeddings=True,
    )
    assert status == 200
    questions = data["items"][0]["report"]["followup_questions"]
    assert any("임베딩 미제공" in q for q in questions)


# ---------- 7. 요청마다 새 LLMClient · 동시 실행 제한 · 로그 ----------


def test_fresh_llm_clients_created_per_request() -> None:
    created_primary: list[LLMClient] = []
    created_defect: list[LLMClient] = []

    def _make_primary(max_calls: int) -> LLMClient:
        created_primary.append(_mock_primary(max_calls))
        return created_primary[-1]

    def _make_defect(max_calls: int) -> LLMClient:
        created_defect.append(_mock_defect(max_calls))
        return created_defect[-1]

    with _serving(llm_factory=_make_primary, defect_llm_factory=_make_defect) as port:
        url = f"http://127.0.0.1:{port}/explanation-audits"
        s1, _ = _post_json(url, REQUEST)
        s2, _ = _post_json(url, REQUEST)

    assert s1 == 200 and s2 == 200
    assert len(created_primary) == 2 and created_primary[0] is not created_primary[1]
    assert len(created_defect) == 2 and created_defect[0] is not created_defect[1]


def test_busy_response_when_all_concurrency_slots_are_taken() -> None:
    entered, release = threading.Event(), threading.Event()

    def _blocking_primary(max_calls: int) -> LLMClient:
        def _structured(p: str, s: type[BaseModel], sp: str | None) -> BaseModel:
            entered.set()
            release.wait(5)
            return s.model_validate(_slot_response())

        return LLMClient(use_mock=True, mock_structured=_structured, max_calls=max_calls)

    first: dict[str, Any] = {}
    with _serving(llm_factory=_blocking_primary, max_concurrent=1) as port:
        url = f"http://127.0.0.1:{port}/explanation-audits"
        worker = threading.Thread(target=lambda: first.update(result=_post_json(url, REQUEST)))
        worker.start()
        assert entered.wait(5)
        busy_status, busy_data = _post_json(url, REQUEST)
        release.set()
        worker.join(5)

    assert busy_status == 503
    assert busy_data == {"error": "EXPLANATION_AUDIT_BUSY"}
    assert first["result"][0] == 200


def test_slot_is_released_after_a_failed_request() -> None:
    with _serving(max_concurrent=1, llm_factory=lambda mc: _mock_primary(0), defect_llm_factory=lambda mc: _mock_defect(0)) as port:
        url = f"http://127.0.0.1:{port}/explanation-audits"
        assert _post_json(url, REQUEST) == (503, {"error": "EXPLANATION_AUDIT_UNAVAILABLE"})  # 예산 0으로 실패
        # 슬롯이 반환됐다면 BUSY가 아니라 같은 실패가 다시 나온다
        assert _post_json(url, REQUEST) == (503, {"error": "EXPLANATION_AUDIT_UNAVAILABLE"})


def test_success_is_logged_with_elapsed_time_and_failures_never_log_text(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO):
        assert _run_server_call()[0] == 200
        assert _run_server_call(api_factory=lambda uid: _Boom(TimeoutError("프로모션 5천만원")))[0] == 503
    messages = [r.getMessage() for r in caplog.records]
    assert any("elapsed=" in m for m in messages)
    assert not any("프로모션" in m or "5천만원" in m for m in messages)


# ---------- 8. 중복 하위 행 갭 제외 & 대상 소명 절대 상한 (#664 리뷰 반영) ----------


def test_duplicate_subrow_account_gaps_excluded_without_overwriting(caplog: pytest.LogCaptureFixture) -> None:
    routes = _base_be_routes()
    routes[f"/gap-analysis?collection_cycle_id=10&period_month={YM}&comparison_basis=PLAN"] = _overview(
        YM,
        _gap_entry(gap_id=701, account="마케팅비", base="200000", curr="250000", row_id=11, cell_base=600, run=310, sheet=2),
        _gap_entry(gap_id=702, account="마케팅비", base="100000", curr="90000", row_id=12, cell_base=610, run=310, sheet=2),
    )
    routes[f"/gap-analysis/reasons?collection_cycle_id=10&period_month={YM}"] = [
        _reason_view(reason_id=101, version_id=501, rev_id=901, text="지원금 5천만원 증가.", gap_ids=[701], ym=YM),
        _reason_view(reason_id=102, version_id=501, rev_id=902, text="행사 취소 1천만원 감소.", gap_ids=[702], ym=YM),
    ]

    with caplog.at_level(logging.INFO):
        _, docs = load_audit_inputs(_FakeBeApi(routes), cycle_id="10", year_month=YM)

    assert [d for d in docs if d.metadata.year_month == YM] == []
    assert any("'DUPLICATE_ACCOUNT_GAP': 2" in r.getMessage() for r in caplog.records)


def test_single_subrow_account_gap_preserved_alongside_duplicate_account(caplog: pytest.LogCaptureFixture) -> None:
    routes = _base_be_routes()
    routes[f"/gap-analysis?collection_cycle_id=10&period_month={YM}&comparison_basis=PLAN"] = _overview(
        YM,
        _gap_entry(gap_id=701, account="마케팅비", base="200000", curr="250000", row_id=11, cell_base=600, run=310, sheet=2),
        _gap_entry(gap_id=702, account="마케팅비", base="100000", curr="90000", row_id=12, cell_base=610, run=310, sheet=2),
        _gap_entry(gap_id=703, account="외주비", base="50000", curr="80000", row_id=13, cell_base=620, run=310, sheet=2),
    )
    routes[f"/gap-analysis/reasons?collection_cycle_id=10&period_month={YM}"] = [
        _reason_view(reason_id=101, version_id=501, rev_id=901, text="지원금 5천만원 증가.", gap_ids=[701], ym=YM),
        _reason_view(reason_id=103, version_id=501, rev_id=903, text="외주 용역 3천만원 증가.", gap_ids=[703], ym=YM),
    ]

    with caplog.at_level(logging.INFO):
        pnl, docs = load_audit_inputs(_FakeBeApi(routes), cycle_id="10", year_month=YM)

    curr_docs = [d for d in docs if d.metadata.year_month == YM]
    assert [d.metadata.account_code for d in curr_docs] == ["외주비"]
    assert curr_docs[0].metadata.gap_amount == 30_000
    assert any(r.account_code == "외주비" and r.gap_amount == 30_000 for r in pnl)
    assert any("'DUPLICATE_ACCOUNT_GAP': 2" in r.getMessage() for r in caplog.records)


def test_max_target_docs_env_parsing_and_validation() -> None:
    assert DEFAULT_MAX_TARGET_DOCS == 30
    assert max_target_docs({}) == 30
    assert max_target_docs({ENV_MAX_TARGET_DOCS: "15"}) == 15
    with pytest.raises(ValueError):
        max_target_docs({ENV_MAX_TARGET_DOCS: "0"})
    with pytest.raises(ValueError):
        max_target_docs({ENV_MAX_TARGET_DOCS: "-5"})


def test_too_many_target_docs_returns_503_before_any_llm_call(caplog: pytest.LogCaptureFixture) -> None:
    routes = _base_be_routes()
    routes[f"/gap-analysis?collection_cycle_id=10&period_month={YM}&comparison_basis=PLAN"] = _overview(
        YM,
        _gap_entry(gap_id=701, account="마케팅비", base="200000", curr="250000", row_id=11, cell_base=600, run=310, sheet=2),
        _gap_entry(gap_id=702, account="외주비", base="50000", curr="80000", row_id=12, cell_base=610, run=310, sheet=2),
    )
    routes[f"/gap-analysis/reasons?collection_cycle_id=10&period_month={YM}"] = [
        _reason_view(reason_id=101, version_id=501, rev_id=901, text="지원금 5천만원 증가.", gap_ids=[701], ym=YM),
        _reason_view(reason_id=102, version_id=501, rev_id=902, text="외주비 3천만원 증가.", gap_ids=[702], ym=YM),
    ]

    factory_called = False

    def _boom_factory(max_calls: int) -> LLMClient:
        nonlocal factory_called
        factory_called = True
        raise AssertionError("대상 소명 상한 초과 시 LLMClient를 만들면 안 됩니다")

    # 상한 1건 < 대상 2건 -> LLM 호출 0회, 503
    with caplog.at_level(logging.WARNING):
        status, data = _run_server_call(
            routes=routes, max_docs=1, llm_factory=_boom_factory, defect_llm_factory=_boom_factory,
        )
    assert status == 503
    assert data == {"error": "EXPLANATION_AUDIT_TOO_MANY_DOCS"}
    assert factory_called is False
    assert any("count=2 limit=1" in r.getMessage() for r in caplog.records)

    # 경계값: 상한 2건 == 대상 2건 -> 200 정상 통과
    ok_status, ok_data = _run_server_call(routes=routes, max_docs=2)
    assert ok_status == 200
    assert ok_data["total_count"] == 2


def test_slot_is_released_after_too_many_docs_rejection() -> None:
    """D-1: 상한 초과 거절 후 동시 실행 슬롯이 누수 없이 반환되어 두 번째 요청도 BUSY가 아니어야 한다."""
    with _serving(routes=_base_be_routes(reason_count=2), max_docs=1, max_concurrent=1) as port:
        url = f"http://127.0.0.1:{port}/explanation-audits"
        first = _post_json(url, REQUEST)
        second = _post_json(url, REQUEST)
    assert first == (503, {"error": "EXPLANATION_AUDIT_TOO_MANY_DOCS"})
    assert second == (503, {"error": "EXPLANATION_AUDIT_TOO_MANY_DOCS"})


def test_duplicate_subrow_gaps_in_history_month_excluded(caplog: pytest.LogCaptureFixture) -> None:
    """D-2: 이력 회차(2026-08)의 같은 계정 하위 행 2개는 중복 제외되어 해당 월 이력 소명이 비어야 한다."""
    routes = _base_be_routes(include_history_cycles=True)
    routes["/gap-analysis?collection_cycle_id=8&period_month=2026-08&comparison_basis=PLAN"] = _overview(
        "2026-08",
        _gap_entry(gap_id=788, account="마케팅비", base="100000", curr="140000", row_id=21, cell_base=800, run=81, sheet=8),
        _gap_entry(gap_id=789, account="마케팅비", base="50000", curr="40000", row_id=22, cell_base=810, run=81, sheet=8),
    )

    with caplog.at_level(logging.INFO):
        _, docs = load_audit_inputs(_FakeBeApi(routes), cycle_id="10", year_month=YM)

    hist_months = [d.metadata.year_month for d in docs if d.metadata.year_month != YM]
    assert "2026-08" not in hist_months
    assert "2026-06" in hist_months
    assert any("'DUPLICATE_ACCOUNT_GAP': 2" in r.getMessage() for r in caplog.records)


def test_account_amounts_fallback_with_duplicate_subrow_gaps_excluded(caplog: pytest.LogCaptureFixture) -> None:
    """D-3: links 없이 account_amounts 폴백이어도 같은 계정 하위 행 2개면 제외된다."""
    routes = _base_be_routes()
    routes[f"/gap-analysis?collection_cycle_id=10&period_month={YM}&comparison_basis=PLAN"] = _overview(
        YM,
        _gap_entry(gap_id=701, account="마케팅비", base="200000", curr="250000", row_id=11, cell_base=600, run=310, sheet=2),
        _gap_entry(gap_id=702, account="마케팅비", base="100000", curr="90000", row_id=12, cell_base=610, run=310, sheet=2),
    )
    routes[f"/gap-analysis/reasons?collection_cycle_id=10&period_month={YM}"] = [
        _reason_view(
            reason_id=101, version_id=501, rev_id=901, text="지원금 5천만원 증가.",
            gap_ids=[], ym=YM, accounts=["마케팅비"],
        ),
    ]

    with caplog.at_level(logging.INFO):
        _, docs = load_audit_inputs(_FakeBeApi(routes), cycle_id="10", year_month=YM)

    assert [d for d in docs if d.metadata.year_month == YM] == []
    messages = [r.getMessage() for r in caplog.records]
    assert any("'DUPLICATE_ACCOUNT_GAP': 2" in m and "'REASON_WITHOUT_GAP': 1" in m for m in messages)


def test_duplicate_subrow_with_one_unmapped_sheet_still_excludes_both(caplog: pytest.LogCaptureFixture) -> None:
    """D-4 (B 회귀): 같은 계정 2행 중 하나의 시트가 미매핑이고 승인 집계에도 없으면 둘 다 중복 제외되어야 한다."""
    routes = _base_be_routes()
    routes["/parse-runs/310/grid"] = {
        "sheets": [
            {"version_sheet_id": 2, "version_sheet_sheet_name": OPEX_SHEET},
            {"version_sheet_id": 99, "version_sheet_sheet_name": "알수없는시트"},
        ],
        "rows": [],
    }
    routes[f"/gap-analysis?collection_cycle_id=10&period_month={YM}&comparison_basis=PLAN"] = _overview(
        YM,
        _gap_entry(gap_id=701, account="신규계정", base="200000", curr="250000", row_id=11, cell_base=600, run=310, sheet=2),
        _gap_entry(gap_id=702, account="신규계정", base="100000", curr="90000", row_id=12, cell_base=610, run=310, sheet=99),
    )
    routes[f"/gap-analysis/reasons?collection_cycle_id=10&period_month={YM}"] = [
        _reason_view(reason_id=101, version_id=501, rev_id=901, text="신규계정 5천만원 증가.", gap_ids=[701], ym=YM),
    ]

    with caplog.at_level(logging.INFO):
        _, docs = load_audit_inputs(_FakeBeApi(routes), cycle_id="10", year_month=YM)

    assert [d for d in docs if d.metadata.year_month == YM] == []
    messages = [r.getMessage() for r in caplog.records]
    assert any("'DUPLICATE_ACCOUNT_GAP': 2" in m for m in messages)
    assert not any("SHEET_UNMAPPED" in m for m in messages)


# ---------- 9. 결함 판정 모델 해석 및 전달 (E 항목) ----------


def test_resolve_models_priority_env() -> None:
    assert resolve_llm_model({}) is None
    assert resolve_llm_model({"AX_MODEL": "ax-default"}) == "ax-default"
    assert resolve_llm_model({"OPENAI_LLM_MODEL": "gpt-5.4-mini", "AX_MODEL": "ax-default"}) == "gpt-5.4-mini"

    assert resolve_defect_model({"AX_MODEL": "ax-default"}) == "ax-default"
    assert resolve_defect_model({"OPENAI_LLM_MODEL": "gpt-5.4-mini", "AX_MODEL": "ax-default"}) == "gpt-5.4-mini"
    assert resolve_defect_model({
        ENV_DEFECT_MODEL: "ax-fast",
        "OPENAI_LLM_MODEL": "gpt-5.4-mini",
        "AX_MODEL": "ax-default",
    }) == "ax-fast"
    assert resolve_defect_model({}) != "gpt-4o-mini"


def test_defect_model_propagates_to_defect_llm_call() -> None:
    captured_models: list[str | None] = []

    def _spy_defect_factory(max_calls: int) -> LLMClient:
        client = _mock_defect(max_calls)
        original = client.call_structured

        def _wrapped(*args: Any, **kwargs: Any) -> Any:
            captured_models.append(kwargs.get("model"))
            return original(*args, **kwargs)

        client.call_structured = _wrapped  # type: ignore[method-assign]
        return client

    status, data = _run_server_call(defect_llm_factory=_spy_defect_factory, defect_model="ax-default")
    assert status == 200
    assert data["total_count"] == 1
    assert captured_models == ["ax-default"]


# ---------- 10. 응답 excluded_counts 노출 (B 후속 제안 반영) ----------


def test_response_includes_empty_excluded_counts_when_nothing_skipped() -> None:
    status, data = _run_server_call()
    assert status == 200
    assert data["excluded_counts"] == {}


def test_response_includes_excluded_counts_for_duplicate_account_gaps() -> None:
    routes = _base_be_routes()
    routes[f"/gap-analysis?collection_cycle_id=10&period_month={YM}&comparison_basis=PLAN"] = _overview(
        YM,
        _gap_entry(gap_id=701, account="마케팅비", base="200000", curr="250000", row_id=11, cell_base=600, run=310, sheet=2),
        _gap_entry(gap_id=702, account="마케팅비", base="100000", curr="90000", row_id=12, cell_base=610, run=310, sheet=2),
        _gap_entry(gap_id=703, account="외주비", base="50000", curr="80000", row_id=13, cell_base=620, run=310, sheet=2),
    )
    routes[f"/gap-analysis/reasons?collection_cycle_id=10&period_month={YM}"] = [
        _reason_view(reason_id=101, version_id=501, rev_id=901, text="지원금 5천만원 증가.", gap_ids=[701], ym=YM),
        _reason_view(reason_id=103, version_id=501, rev_id=903, text="외주 용역 3천만원 증가.", gap_ids=[703], ym=YM),
    ]

    status, data = _run_server_call(routes=routes)
    assert status == 200
    assert data["total_count"] == 1
    assert data["excluded_counts"] == {"DUPLICATE_ACCOUNT_GAP": 2, "REASON_WITHOUT_GAP": 1}
