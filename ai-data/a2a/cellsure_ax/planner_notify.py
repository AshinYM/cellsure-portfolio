"""7장: 경영기획 → 부서 Agent A2A 알림(반려). dept_notify의 반대 방향.

경영기획 담당자가 반려를 확정하면(confirm_cli) 부서 Agent에 '소명 반려됨'을 보낸다.
부서 Agent는 부서마다 하나다(9장). 반려된 버전 → 원장 → 조직으로 따라가 등록부에서 그 부서 Agent 주소를 찾는다.

  python -m cellsure_ax.planner_notify 1500 [--wait]
"""

import argparse
import json
import os

from . import a2a, departments
from .cellsure_api import CellSureApi

DEPT_BASE_URL = os.environ.get("AX_DEPT_BASE_URL", "http://127.0.0.1:8791")
PLANNER_USER = os.environ.get("AX_PLANNER_USER_ID", "1361")
PLANNER_AGENT_NAME = "CellSure 경영기획 Agent"   # planner_agent.CARD 이름과 같다(대화 기록의 보낸 쪽, 20장)


def dept_agent_url(document_version_id, depts=None, api=None):
    """반려된 버전의 부서 Agent 주소. 등록부에 없으면 보낼 곳을 추측하지 않고 오류."""
    depts = depts if depts is not None else departments.load()
    dept = departments.for_version(api or CellSureApi(PLANNER_USER), depts, document_version_id)
    if dept is None:
        raise LookupError(f"버전 {document_version_id}의 원장이 부서 등록부에 없습니다.")
    return f"{DEPT_BASE_URL}/dept/{dept['slug']}", dept


def notify_reason_rejected(document_version_id):
    url, dept = dept_agent_url(document_version_id)
    task = a2a.send_message(url, [
        a2a.text_part(f"버전 {document_version_id}의 소명이 반려됐습니다. 반려 사유를 보고 보완해 주세요."),
        a2a.data_part({"event": "REASON_REJECTED", "document_version_id": str(document_version_id)}),
    ], sender=PLANNER_AGENT_NAME)
    task["_agent_url"] = url   # 기다릴 때 같은 부서 Agent에 묻기 위해(전송 데이터 아님)
    print(f"  → {departments.display_name(dept)} 부서 Agent")
    return task


def main():
    p = argparse.ArgumentParser()
    p.add_argument("document_version_id")
    p.add_argument("--wait", action="store_true")
    a = p.parse_args()
    task = notify_reason_rejected(a.document_version_id)
    print(f"Task {task['id'][:8]} 상태 {task['status']['state']}")
    if a.wait:
        task = a2a.wait_task(task["_agent_url"], task["id"])
        print(f"Task {task['id'][:8]} 상태 {task['status']['state']}")
        for art in task["artifacts"]:
            for part in art["parts"]:
                print(part["text"] if part["kind"] == "text" else json.dumps(part["data"], ensure_ascii=False))
        if task["status"].get("message"):
            print(task["status"]["message"]["parts"][0]["text"])


if __name__ == "__main__":
    main()


def notify_aggregate_hold(collection_cycle_id, blockers, depts=None):
    """집계 보류가 확정되면 막는 대상 원장의 부서 Agent마다 알린다(화이트보드 4). 등록부에 없는 원장은 건너뛰고 알려 준다."""
    depts = depts if depts is not None else departments.load()
    sent, skipped = [], []
    for ledger_id in sorted({str(b["ledger_id"]) for b in blockers}):
        dept = departments.for_ledger(depts, ledger_id)
        if dept is None:
            skipped.append(ledger_id)
            continue
        url = f"{DEPT_BASE_URL}/dept/{dept['slug']}"
        task = a2a.send_message(url, [
            a2a.text_part(f"회차 {collection_cycle_id} 집계가 보류됐습니다. 귀 부서 원장의 남은 일을 확인해 주세요."),
            a2a.data_part({"event": "AGGREGATE_HOLD", "collection_cycle_id": str(collection_cycle_id),
                           "blockers": [b for b in blockers if str(b["ledger_id"]) == ledger_id]}),
        ], sender=PLANNER_AGENT_NAME)
        sent.append({"department": departments.display_name(dept), "task_id": task["id"], "url": url})
    return sent, skipped
