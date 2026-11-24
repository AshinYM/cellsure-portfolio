"""4장: 사람이 Agent 제안을 확인하는 명령. (이후 FE 화면이 같은 일을 한다)

  python -m cellsure_ax.confirm_cli --user 1364 list
  python -m cellsure_ax.confirm_cli --user 1364 show 3
  python -m cellsure_ax.confirm_cli --user 1364 confirm 3 [--content "고친 본문"]
  python -m cellsure_ax.confirm_cli --user 1364 discard 3

Agent가 아니라 '사람'이 실행한다. 확정하면 이 사용자의 권한으로 BE를 부른다.
"""

import argparse
import json
import sys

from . import pending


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
    c.add_argument("--no-notify", action="store_true", help="소명 제출 확정 후 경영기획 Agent에 A2A로 알리지 않는다")
    a = p.parse_args()

    if a.cmd == "list":
        for x in pending.list_for(a.user):
            print(f"#{x['pending_id']} [{x['kind']}] {x['summary']} (제안: {x['proposed_by']}, {x['created_at']})")
        return
    try:
        if a.cmd == "show":
            out = pending.get(a.pending_id)
        elif a.cmd == "discard":
            out = pending.discard(a.pending_id, a.user)
        else:
            out = pending.confirm(a.pending_id, a.user, a.content)
    except (LookupError, PermissionError, ValueError) as e:
        sys.exit(f"거부: {e}")
    print(json.dumps(out, ensure_ascii=False, indent=2))
    if a.cmd == "confirm" and out["status"] == "CONFIRMED" and out["kind"] == "SUBMIT_REASON" and not a.no_notify:
        notify(out)


def notify(action):
    """7장: 제출이 확정되면 부서 Agent가 경영기획 Agent에 A2A로 알린다. 알림 실패는 제출을 되돌리지 않는다."""
    from .dept_notify import notify_reason_submitted
    try:
        task = notify_reason_submitted(action["final_payload"]["document_version_id"], action["result"]["gap_reason_id"])
        print(f"경영기획 Agent에 알림 → Task {task['id'][:8]} ({task['status']['state']})")
    except OSError as e:
        print(f"경영기획 Agent 알림 실패(제출은 완료됨): {e}", file=sys.stderr)


if __name__ == "__main__":
    main()
