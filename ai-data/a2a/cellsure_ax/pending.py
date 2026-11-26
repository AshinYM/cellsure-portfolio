"""4장 → 17장: 사람 확인 대기(HITL). 저장과 확정 실행은 BE가 한다(CELL-200, API-AX-01~05).

Agent는 되돌리기 어려운 행동(소명 제출, 승인·반려, 집계 결정)을 직접 하지 않고 '제안'만 남긴다.
사람이 확인(confirm)하면 BE가 그 사람의 권한으로 실행하고 결과를 같은 행에 남긴다.
→ 한 행만 보면 "Agent가 무엇을 제안했고, 누가 무엇으로 고쳐 확정했고, BE에 무엇이 생겼나"가 다 보인다(감사 기록).

처음(4장)에는 AX의 SQLite 파일에 두었다. 운영에서는 사람이 FE에서 자기 로그인으로 확정해야 하는데 AX 저장소는
FE가 볼 수 없어서 BE로 옮겼다(제안서 docs/제안_확인대기_BE이관.md, B안 채택).

- 만들기: 서비스 키 + 대신할 사용자(X-On-Behalf-Of). BE는 서비스만 만들 수 있게 막는다. 주인은 대신한 사용자다
- 조회: 그 사용자 것만(서비스 대리 조회 또는 사람 로그인)
- 확정·버리기: 사람 로그인만(서비스는 403). 개발에서는 confirm_cli가 개발 BE의 X-User-Id로 한다. 운영은 FE 화면
- 상태: PENDING → CONFIRMED | DISCARDED | FAILED(실행이 업무 규칙으로 실패하면 이유를 남긴다)

돌려주는 모양은 4장 그대로다(pending_id·kind·status·owner_user_id·payload·final_payload·result …).
Agent 답의 pending_id 대조(8장 가드레일)와 평가 채점이 이 이름을 쓴다.
"""

from .cellsure_api import ApiError, CellSureApi

PATH = "/agent-proposals"


def _row(p):
    """BE 응답(API-AX) → 4장 모양"""
    decided_by = p.get("decided_by_app_user_id")
    return {"pending_id": int(p["agent_proposal_id"]), "kind": p["agent_proposal_kind"],
            "status": p["agent_proposal_status"], "owner_user_id": str(p["owner_app_user_id"]),
            "proposed_by": p["agent_proposal_proposed_by"], "summary": p["agent_proposal_summary"],
            "payload": p.get("agent_proposal_payload"), "final_payload": p.get("agent_proposal_final_payload"),
            "result": p.get("agent_proposal_result"), "created_at": p.get("agent_proposal_created_at"),
            "decided_at": p.get("agent_proposal_decided_at"),
            "decided_by": None if decided_by is None else str(decided_by),
            "row_version": p.get("agent_proposal_row_version")}


def _call(fn):
    """BE 오류를 확인 명령이 쓰던 예외로 바꾼다. 남의 제안은 BE가 404로 숨긴다"""
    try:
        return fn()
    except ApiError as e:
        if e.status == 404:
            raise LookupError(e.message or "확인 대기가 없습니다.") from None
        if e.status == 403:
            raise PermissionError(e.message) from None
        if e.status == 409:
            raise ValueError(e.message) from None
        raise


def propose(api: CellSureApi, kind, proposed_by, summary, payload):
    """Agent가 제안한다. api는 서비스 키로 그 사용자를 대신하는 클라이언트다. 주인은 BE가 대신한 사용자로 정한다."""
    return _row(api.post(PATH, {"agent_proposal_kind": kind, "agent_proposal_summary": summary,
                                "agent_proposal_proposed_by": proposed_by, "agent_proposal_payload": payload}))


def list_for(api: CellSureApi, status="PENDING"):
    return [_row(p) for p in api.get(PATH + (f"?status={status}" if status else ""))]


def get(api: CellSureApi, pending_id):
    return _call(lambda: _row(api.get(f"{PATH}/{pending_id}")))


def confirm(api: CellSureApi, pending_id, edited_content=None):
    """사람이 확정한다. 내용을 고쳐서 확정할 수 있다. BE가 확정한 사람의 권한으로 실행한다."""
    body = {} if edited_content is None else {"final_content": edited_content}
    return _call(lambda: _row(api.post(f"{PATH}/{pending_id}/confirm", body)))


def discard(api: CellSureApi, pending_id):
    return _call(lambda: _row(api.post(f"{PATH}/{pending_id}/discard", {})))
