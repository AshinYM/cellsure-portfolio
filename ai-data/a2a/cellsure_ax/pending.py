"""4장: 사람 확인 대기 저장소(HITL).

Agent는 되돌리기 어려운 행동(소명 제출, 승인·반려)을 직접 하지 않고 '제안'만 여기에 남긴다.
사람이 확인(confirm)하면 그때 그 사람의 권한으로 BE를 부르고, 결과를 같은 행에 남긴다.
→ 한 행만 보면 "Agent가 무엇을 제안했고, 누가 무엇으로 고쳐 확정했고, BE에 무엇이 생겼나"가 다 보인다(감사 기록).

상태: PENDING → CONFIRMED | DISCARDED | FAILED (실패하면 BE 오류를 남기고 다시 제안받는다)
저장: SQLite 파일(기본 ai-data/a2a/var/pending.sqlite, git 제외). 여러 Agent가 공유하는 MCP 서버 한 곳에 둔다.
"""

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .cellsure_api import ApiError, CellSureApi

DB_PATH = Path(os.environ.get("AX_PENDING_DB", Path(__file__).resolve().parent.parent / "var" / "pending.sqlite"))

SCHEMA = """
create table if not exists pending_actions (
    pending_id      integer primary key autoincrement,
    kind            text not null,              -- SUBMIT_REASON | REVIEW_DECISION
    status          text not null default 'PENDING',
    owner_user_id   text not null,              -- 이 제안을 확정할 수 있는 사람(제안을 요청한 사용자)
    proposed_by     text not null,              -- 제안한 Agent 이름
    summary         text not null,              -- 사람이 보는 한 줄 요약
    payload         text not null,              -- Agent가 제안한 원본(JSON)
    final_payload   text,                       -- 사람이 확정한 내용(고쳤으면 다름)
    result          text,                       -- BE 실행 결과나 오류(JSON)
    created_at      text not null,
    decided_at      text,
    decided_by      text
)
"""


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def _conn():
    """연결 하나를 열어 블록이 끝나면 커밋하고 닫는다.
    (sqlite3의 `with conn:`은 커밋만 하고 닫지 않는다. 그리고 블록 안에서 다른 연결로 읽으면 아직 커밋 전이라 안 보인다)"""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute(SCHEMA)
        yield conn
        conn.commit()
    finally:
        conn.close()


def _row(row):
    if row is None:
        return None
    out = dict(row)
    for key in ("payload", "final_payload", "result"):
        if out[key] is not None:
            out[key] = json.loads(out[key])
    return out


def propose(kind, owner_user_id, proposed_by, summary, payload):
    with _conn() as conn:
        pending_id = conn.execute(
            "insert into pending_actions (kind, owner_user_id, proposed_by, summary, payload, created_at) "
            "values (?, ?, ?, ?, ?, ?)",
            (kind, str(owner_user_id), proposed_by, summary, json.dumps(payload, ensure_ascii=False), _now())).lastrowid
    return get(pending_id)


def get(pending_id):
    with _conn() as conn:
        return _row(conn.execute("select * from pending_actions where pending_id = ?", (pending_id,)).fetchone())


def list_for(owner_user_id, status="PENDING"):
    with _conn() as conn:
        rows = conn.execute("select * from pending_actions where owner_user_id = ? and (? is null or status = ?) "
                            "order by pending_id", (str(owner_user_id), status, status)).fetchall()
        return [_row(r) for r in rows]


def _decide(pending_id, status, user_id, final_payload=None, result=None):
    with _conn() as conn:
        conn.execute(
            "update pending_actions set status = ?, decided_at = ?, decided_by = ?, final_payload = ?, result = ? "
            "where pending_id = ?",
            (status, _now(), str(user_id), None if final_payload is None else json.dumps(final_payload, ensure_ascii=False),
             None if result is None else json.dumps(result, ensure_ascii=False), pending_id))
    return get(pending_id)


def _require_open(pending_id, user_id):
    action = get(pending_id)
    if action is None:
        raise LookupError(f"확인 대기 {pending_id}가 없습니다.")
    if action["owner_user_id"] != str(user_id):
        raise PermissionError("이 제안은 요청한 본인만 확정하거나 버릴 수 있습니다.")
    if action["status"] != "PENDING":
        raise ValueError(f"이미 처리된 제안입니다({action['status']}).")
    return action


def discard(pending_id, user_id):
    _require_open(pending_id, user_id)
    return _decide(pending_id, "DISCARDED", user_id)


def confirm(pending_id, user_id, edited_content=None):
    """사람이 확정한다. 내용을 고쳐서 확정할 수 있다. BE는 확정한 사람의 권한으로 부른다."""
    action = _require_open(pending_id, user_id)
    final = dict(action["payload"])
    if edited_content is not None:
        final["content"] = edited_content
    try:
        result = EXECUTORS[action["kind"]](CellSureApi(user_id), final)
    except ApiError as e:
        return _decide(pending_id, "FAILED", user_id, final, {"error": e.code, "message": e.message})
    return _decide(pending_id, "CONFIRMED", user_id, final, result)


def _submit_reason(api: CellSureApi, p):
    """소명 작성 + 검토 요청을 한 번에. BE는 이 둘을 따로 받는다."""
    version_id = p["document_version_id"]
    view = api.post(f"/versions/{version_id}/reasons",
                    {"reason_revision_content": p["content"], "gap_cell_ids": [int(i) for i in p["gap_cell_ids"]]})
    revision_id = max(view["revisions"], key=lambda r: r["reason_revision_revision_no"])["reason_revision_id"]
    # 버전 row_version은 소명을 쓰면 바뀔 수 있어 검토 요청 직전에 다시 읽는다(낙관적 잠금).
    row_version = api.get(f"/versions/{version_id}/gaps")["version"]["document_version_row_version"]
    decision = api.post(f"/versions/{version_id}/review-requests",
                        {"reason_revision_ids": [int(revision_id)], "document_version_row_version": row_version})
    return {"gap_reason_id": view["reason"]["gap_reason_id"], "reason_revision_id": revision_id,
            "review_event_id": decision["event"]["review_event_id"],
            "version_status": decision["version"]["document_version_workflow_status"]}


def _review_decision(api: CellSureApi, p):
    """경영기획의 승인 또는 반려. 파싱 실행 ID와 최신 row_version은 실행 직전에 다시 읽는다."""
    version_id = p["document_version_id"]
    gaps = api.get(f"/versions/{version_id}/gaps")
    run_id = gaps["comparisons"][0]["current_parse_run_id"]
    row_version = gaps["version"]["document_version_row_version"]
    if p["decision"] == "APPROVE":
        decision = api.post(f"/versions/{version_id}/approvals",
                            {"parse_run_id": int(run_id), "document_version_row_version": row_version})
    else:
        decision = api.post(f"/versions/{version_id}/rejections",
                            {"parse_run_id": int(run_id), "review_event_review_comment": p["content"],
                             "document_version_row_version": row_version})
    return {"review_event_id": decision["event"]["review_event_id"],
            "version_status": decision["version"]["document_version_workflow_status"]}


def _aggregate_decision(api: CellSureApi, p):
    """화이트보드 4: 집계 확정·보류. BE에 집계 확정 API가 없어 지금은 '사람이 결정했다'는 기록만 남긴다.
    확정 직전에 막는 대상(blockers)을 다시 계산해, 제안 뒤 상태가 바뀌었으면 확정을 거부한다(낙관적 확인)."""
    from .tools import get_cycle_review
    review = get_cycle_review(api, p["collection_cycle_id"])
    if p["decision"] == "CONFIRM" and review["blockers"]:
        raise ApiError(409, "AGGREGATE_BLOCKED", f"확정을 막는 대상이 생겼습니다: {[b['ledger_name'] for b in review['blockers']]}")
    return {"recorded_only": True, "be_api": None,
            "note": "BE에 집계 확정 API가 없어 결정만 기록했습니다(BE 확인 필요).",
            "blockers_at_confirm": review["blockers"]}


EXECUTORS = {"SUBMIT_REASON": _submit_reason, "REVIEW_DECISION": _review_decision,
             "AGGREGATE_DECISION": _aggregate_decision}
