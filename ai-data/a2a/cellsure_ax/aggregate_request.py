"""화이트보드 4: 경영기획 Agent에 '집계 검토'를 요청한다(이후 FE 버튼·마감 일정이 같은 일을 한다).

  python -m cellsure_ax.aggregate_request 788 [--wait]
"""

import argparse
import json
import os

from . import a2a

PLANNER_AGENT_URL = os.environ.get("AX_PLANNER_AGENT_URL", "http://127.0.0.1:8790")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("collection_cycle_id")
    p.add_argument("--wait", action="store_true")
    a = p.parse_args()
    task = a2a.send_message(PLANNER_AGENT_URL, [
        a2a.text_part(f"회차 {a.collection_cycle_id} 집계를 검토해 주세요."),
        a2a.data_part({"event": "AGGREGATE_REVIEW_REQUESTED", "collection_cycle_id": a.collection_cycle_id}),
    ], sender="경영기획 담당자")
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
