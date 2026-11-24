"""7장: 경영기획 → 부서 Agent A2A 알림(반려). dept_notify의 반대 방향.

경영기획 담당자가 반려를 확정하면(confirm_cli) 부서 Agent에 '소명 반려됨'을 보낸다.
지금은 부서 Agent 하나(AX_DEPT_AGENT_URL)로 보낸다. 부서가 여럿이면 원장 조직 → 부서 Agent 주소 표가 필요하다.

  python -m cellsure_ax.planner_notify 1500 [--wait]
"""

import argparse
import json
import os

from . import a2a

DEPT_AGENT_URL = os.environ.get("AX_DEPT_AGENT_URL", "http://127.0.0.1:8791")


def notify_reason_rejected(document_version_id):
    return a2a.send_message(DEPT_AGENT_URL, [
        a2a.text_part(f"버전 {document_version_id}의 소명이 반려됐습니다. 반려 사유를 보고 보완해 주세요."),
        a2a.data_part({"event": "REASON_REJECTED", "document_version_id": str(document_version_id)}),
    ])


def main():
    p = argparse.ArgumentParser()
    p.add_argument("document_version_id")
    p.add_argument("--wait", action="store_true")
    a = p.parse_args()
    task = notify_reason_rejected(a.document_version_id)
    print(f"Task {task['id'][:8]} 상태 {task['status']['state']}")
    if a.wait:
        task = a2a.wait_task(DEPT_AGENT_URL, task["id"])
        print(f"Task {task['id'][:8]} 상태 {task['status']['state']}")
        for art in task["artifacts"]:
            for part in art["parts"]:
                print(part["text"] if part["kind"] == "text" else json.dumps(part["data"], ensure_ascii=False))
        if task["status"].get("message"):
            print(task["status"]["message"]["parts"][0]["text"])


if __name__ == "__main__":
    main()
