"""7장: 부서 Agent (A2A 서버). 경영기획 Agent가 보낸 '소명 반려됨'을 받아 소명 보완 Agent를 돌린다(화이트보드 3).

BE 규칙: 반려된 버전에는 소명을 다시 쓸 수 없다. 보완 = 같은 회차에 파일을 다시 올린 새 버전에 소명을 다시 쓰는 것.
그래서 소명 보완 Agent는
  1) 반려 사유·이전 소명·갭을 읽고 반려 사유를 하나씩 메운 보완 초안을 쓴다.
  2) 담당자만 아는 사실이 빠졌으면 지어내지 않고 [확인 필요: …]로 두고 질문을 돌려준다.
  3) 다시 올린 검토 대기 버전이 있고 확인 필요가 없으면 그 버전에 제출을 '제안'한다(담당자 확인 대기).

실행: AX_DEPT_USER_ID=1364 python -m cellsure_ax.dept_agent   (http://127.0.0.1:8791)
"""

import json
import os
import re

import uvicorn

from . import a2a, tools
from .cellsure_api import CellSureApi
from .guardrails import check_claims, proposals as real_proposals
from .step03_mcp_agent import run

PORT = int(os.environ.get("AX_DEPT_PORT", 8791))
URL = f"http://127.0.0.1:{PORT}/"
DEPT_USER = os.environ.get("AX_DEPT_USER_ID", "")

REVISER_NAME = "dept-agent/reason-reviser"
REVISER_TOOLS = {"list_open_submissions", "get_gaps", "get_reasons", "get_review_history", "list_my_pending",
                 "propose_reason_submission"}

REVISER_PROMPT = """너는 CellSure 부서 담당자를 돕는 '소명 보완' Agent다. 경영기획이 소명을 반려했다.
CellSure 규칙: 반려된 버전에는 소명을 다시 쓸 수 없고, 같은 회차에 파일을 다시 올린 새 버전에 소명을 쓴다.

할 일
1. 요청에 반려 사유와 이전 소명이 들어 있다. get_gaps로 갭을 읽는다.
2. 반려 사유를 항목별로 나누고, 각 항목을 메운 보완 초안을 쓴다.
   - 첫 문장: 시트·계정·기간·비교 기준·증감액(천원)·증감률. 숫자는 도구 결과 그대로.
   - 담당자만 아는 사실(구체적 원인, 계약·거래명, 시점, 지속 여부 등)이 이전 소명에 없으면 지어내지 말고
     "[확인 필요: 무엇]"으로 남긴다.
3. list_open_submissions로 같은 원장에 다시 올린 검토 대기(PENDING_REVIEW) 버전이 있는지 본다.
   - 있고 초안에 [확인 필요]가 하나도 없으면: 그 버전의 get_gaps로 갭 ID를 확인해 propose_reason_submission으로 제안한다.
   - 그 밖에는 제안하지 않는다.
4. 마지막 답 형식
   상태: 제안함(pending_id=…) | 정보 필요 | 재업로드 필요
   반려 사유 대응: 항목별 한 줄
   질문: 담당자에게 물을 것(없으면 없음)
   초안: 보완 소명 본문

한국어로 쓴다."""

CARD = a2a.agent_card(
    name="CellSure 부서 Agent",
    description="부서 담당자를 대신해 반려된 소명의 보완 초안을 준비한다. 제출은 담당자가 확정한다.",
    url=URL,
    skills=[{
        "id": "revise_reason",
        "name": "소명 보완",
        "description": "반려 사유를 반영한 보완 소명 초안을 만들고, 필요한 정보를 묻거나 재제출을 제안한다.",
        "tags": ["cellsure", "gap", "reason"],
        "examples": ['{"event": "REASON_REJECTED", "document_version_id": "1500"}'],
    }],
)


def status_of(answer):
    if re.search(r"상태:\s*제안함", answer or ""):
        return "PROPOSED"
    if re.search(r"상태:\s*재업로드", answer or ""):
        return "NEEDS_REUPLOAD"
    return "NEEDS_INPUT"


async def handle(task, msg):
    data = next((p["data"] for p in msg["parts"] if p.get("kind") == "data"), None)
    if not data or data.get("event") != "REASON_REJECTED" or not data.get("document_version_id"):
        a2a.set_state(task, "rejected", "REASON_REJECTED 이벤트와 document_version_id가 필요합니다.")
        return
    if not DEPT_USER:
        a2a.set_state(task, "failed", "AX_DEPT_USER_ID가 설정되지 않았습니다.")
        return

    version = data["document_version_id"]
    # 꼭 필요한 맥락은 Agent가 도구를 부르길 기대하지 않고 코드가 먼저 읽어 넘긴다(8장).
    # 7장 시연에서 Agent가 get_review_history를 부르지 않고 반려 사유 없이 보완했다.
    api = CellSureApi(DEPT_USER)
    rejections = [e for e in tools.get_review_history(api, version) if e["action"] == "REJECT"]
    previous = tools.get_reasons(api, version)
    context = json.dumps({"rejection": rejections[-1] if rejections else None, "previous_reasons": previous},
                         ensure_ascii=False)
    out = await run(f"버전 {version}의 소명이 반려됐다. 반려 사유를 반영해 보완해라.\n반려 정보와 이전 소명: {context}",
                    DEPT_USER,
                    system_prompt=REVISER_PROMPT, agent_name=REVISER_NAME, allowed_tools=REVISER_TOOLS, verbose=True)
    proposals = real_proposals(out["trace"])
    a2a.add_artifact(task, "revision_draft", [
        a2a.text_part(out["answer"] or out.get("error", "")),
        a2a.data_part({"rejected_document_version_id": version,
                       # 상태도 답이 아니라 실제 제안 여부로 정한다
                       "status": "PROPOSED" if proposals else status_of(out["answer"]).replace("PROPOSED", "NEEDS_INPUT"),
                       "proposed_on": proposals[-1]["args"]["document_version_id"] if proposals else None,
                       "pending_id": proposals[-1]["pending_id"] if proposals else None,
                       "warnings": check_claims(out["answer"], out["trace"]),
                       "tool_calls": [t["tool"] for t in out["trace"]]}),
    ])


server = a2a.A2AServer(CARD, handle)


def main():
    print(f"부서 Agent: {URL} (부서 사용자 {DEPT_USER or '미설정'}), 도구 {sorted(REVISER_TOOLS)}")
    uvicorn.run(server.app(), host="127.0.0.1", port=PORT)


if __name__ == "__main__":
    main()
