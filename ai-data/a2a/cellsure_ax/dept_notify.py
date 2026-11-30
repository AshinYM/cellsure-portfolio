"""7장: 부서 Agent → 경영기획 Agent A2A 알림.

부서 담당자가 소명 제출을 확정하면(confirm_cli), 부서 Agent가 경영기획 Agent에 '소명 제출됨'을 보낸다.
A2A는 알림·요청만 하고 상태 변경은 하지 않는다. 제출 자체는 이미 MCP·BE에서 끝났다(원칙: 상태의 원본은 CellSure).

  python -m cellsure_ax.dept_notify 1499 [--note "..."] [--wait]
"""

import argparse
import json
import os

from . import a2a, departments
from .cellsure_api import ApiError, CellSureApi

PLANNER_AGENT_URL = os.environ.get("AX_PLANNER_AGENT_URL", "http://127.0.0.1:8790")


def department_of(document_version_id, user_id):
    """보내는 부서 이름(9장). 등록부가 없거나 못 찾으면 이름 없이 보낸다 — 알림 자체를 막지 않는다."""
    try:
        dept = departments.for_version(CellSureApi(user_id), departments.load(), document_version_id)
    except (OSError, ApiError):
        return None
    return dept and departments.display_name(dept)


def notify_reason_submitted(document_version_id, gap_reason_id=None, note=None, user_id=None):
    department = department_of(document_version_id, user_id) if user_id else None
    return a2a.send_message(PLANNER_AGENT_URL, [
        a2a.text_part(f"{department or '부서'}: 버전 {document_version_id}에 소명을 제출했습니다. 검토 부탁드립니다."),
        a2a.data_part({"event": "REASON_SUBMITTED", "document_version_id": str(document_version_id),
                       "gap_reason_id": gap_reason_id, "note": note, "department": department}),
    ], sender=f"CellSure 부서 Agent · {department}" if department else "CellSure 부서 Agent")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("document_version_id")
    p.add_argument("--note")
    p.add_argument("--wait", action="store_true", help="경영기획 Agent의 Task가 끝날 때까지 기다린다")
    a = p.parse_args()
    card = a2a.fetch_card(PLANNER_AGENT_URL)
    print(f"상대 Agent: {card['name']} — 기술 {[s['name'] for s in card['skills']]}")
    task = notify_reason_submitted(a.document_version_id, note=a.note)
    print(f"Task {task['id'][:8]} 상태 {task['status']['state']}")
    if a.wait:
        task = a2a.wait_task(PLANNER_AGENT_URL, task["id"])
        print(f"Task {task['id'][:8]} 상태 {task['status']['state']}")
        for art in task["artifacts"]:
            for part in art["parts"]:
                print(part["text"] if part["kind"] == "text" else json.dumps(part["data"], ensure_ascii=False))
        if task["status"].get("message"):
            print(task["status"]["message"]["parts"][0]["text"])


if __name__ == "__main__":
    main()
