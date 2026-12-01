"""4장: 사람이 Agent 제안을 확인하는 명령. (이후 FE 화면이 같은 일을 한다)

  python -m cellsure_ax.confirm_cli --user 1364 list
  python -m cellsure_ax.confirm_cli --user 1364 show 3
  python -m cellsure_ax.confirm_cli --user 1364 confirm 3 [--content "고친 본문"]
  python -m cellsure_ax.confirm_cli --user 1364 discard 3

Agent가 아니라 '사람'이 실행한다. 확인 대기는 BE에 있고(CELL-200), 확정하면 BE가 이 사용자의 권한으로 실행한다.
개발 BE(CELLSURE_DEV_USER_HEADER=true)의 X-User-Id로 부른다. 운영 BE에서는 FE 화면에서 자기 로그인으로 확정한다.
"""

import argparse
import json
import sys

from . import pending
from .cellsure_api import ApiError, CellSureApi
from .proposal_events import is_closed


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--user", required=True)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    for name in ("show", "discard"):
        sub.add_parser(name).add_argument("pending_id", type=int)
    c = sub.add_parser("confirm")
    c.add_argument("pending_id", type=int)
    c.add_argument("--content", help="고쳐서 확정할 본문")
    c.add_argument("--no-notify", action="store_true", help="확정 후 상대 Agent에 A2A로 알리지 않는다(제출 → 경영기획, 반려 → 부서)")
    a = p.parse_args()
    api = CellSureApi.person(a.user)

    if a.cmd == "list":
        for x in pending.list_for(api):
            print(f"#{x['pending_id']} [{x['kind']}] {x['summary']} (제안: {x['proposed_by']}, {x['created_at']})")
        return
    try:
        if a.cmd == "show":
            out = pending.get(api, a.pending_id)
        elif a.cmd == "discard":
            out = pending.discard(api, a.pending_id)
        else:
            out = pending.confirm(api, a.pending_id, a.content)
    except (LookupError, PermissionError, ValueError, ApiError) as e:
        sys.exit(f"거부: {e}")
    print(json.dumps(out, ensure_ascii=False, indent=2))
    if a.cmd == "confirm" and out["status"] == "CONFIRMED" and not a.no_notify:
        if out["kind"] == "SUBMIT_REASON":
            notify(out)
        elif out["kind"] == "REVIEW_DECISION" and out["final_payload"]["decision"] == "REJECT":
            notify_rejected(out)
        elif out["kind"] == "AGGREGATE_DECISION" and out["final_payload"]["decision"] == "HOLD" \
                and not is_closed(out["result"] or {}):   # 집계 확정(CONFIRM)은 회차를 마감하므로 알릴 부서가 없다
            notify_hold(out)


def notify(action):
    """7장: 제출이 확정되면 부서 Agent가 경영기획 Agent에 A2A로 알린다. 알림 실패는 제출을 되돌리지 않는다."""
    from .dept_notify import notify_reason_submitted
    try:
        task = notify_reason_submitted(action["final_payload"]["document_version_id"], action["result"]["gap_reason_id"],
                                       user_id=action["owner_user_id"])
        print(f"경영기획 Agent에 알림 → Task {task['id'][:8]} ({task['status']['state']})")
    except OSError as e:
        print(f"경영기획 Agent 알림 실패(제출은 완료됨): {e}", file=sys.stderr)


def notify_rejected(action):
    """7장: 반려가 확정되면 경영기획 Agent 쪽이 부서 Agent에 A2A로 알린다."""
    from .planner_notify import notify_reason_rejected
    try:
        task = notify_reason_rejected(action["final_payload"]["document_version_id"])
        print(f"부서 Agent에 반려 알림 → Task {task['id'][:8]} ({task['status']['state']})")
    except (OSError, LookupError) as e:   # 등록부 없음·부서 못 찾음 포함
        print(f"부서 Agent 알림 실패(반려는 완료됨): {e}", file=sys.stderr)


def notify_hold(action):
    """화이트보드 4: 집계 보류가 확정되면 막는 대상 부서 Agent마다 A2A로 알린다."""
    from .planner_notify import notify_aggregate_hold
    try:
        # 제안할 때 계산한 대상. BE 확정은 보류 대상을 다시 계산하지 않는다(보류는 기록만, CELL-200)
        blockers = (action["result"] or {}).get("blockers_at_confirm") or action["final_payload"].get("blockers") or []
        sent, skipped = notify_aggregate_hold(action["final_payload"]["collection_cycle_id"], blockers)
        for x in sent:
            print(f"부서 Agent에 보류 알림 → {x['department']} Task {x['task_id'][:8]}")
        if skipped:
            print(f"등록부에 없어 알리지 못한 원장: {skipped}", file=sys.stderr)
    except (OSError, LookupError) as e:
        print(f"부서 Agent 알림 실패(보류 기록은 완료됨): {e}", file=sys.stderr)


if __name__ == "__main__":
    main()
