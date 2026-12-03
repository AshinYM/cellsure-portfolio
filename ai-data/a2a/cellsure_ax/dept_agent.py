"""7·9장: 부서 Agent들 (A2A 서버). 경영기획 Agent가 보낸 '소명 반려됨'을 받아 소명 보완 Agent를 돌린다(화이트보드 3).

부서마다 Agent가 하나씩 있다(9장). 한 프로세스가 등록부(var/departments.json)의 부서마다
  /dept/<조직 ID>/.well-known/agent-card.json   그 부서 Agent의 Card(이름 = 엑셀 조직코드의 사업부명)
  /dept/<조직 ID>/                             그 부서 Agent의 JSON-RPC
  /dept/                                       부서 Agent 목록(A2A 표준 아님 — 찾기 편하게 둔 색인)
를 연다. 각 Agent는 자기 부서 담당자 권한으로만 BE를 부르고, 다른 부서 버전의 요청은 거절한다.

BE 규칙: 반려된 버전에는 소명을 다시 쓸 수 없다. 보완 = 같은 회차에 파일을 다시 올린 새 버전에 소명을 다시 쓰는 것.
그래서 소명 보완 Agent는
  1) 반려 사유·이전 소명·갭을 읽고 반려 사유를 하나씩 메운 보완 초안을 쓴다.
  2) 담당자만 아는 사실이 빠졌으면 지어내지 않고 [확인 필요: …]로 두고 질문을 돌려준다.
  3) 다시 올린 검토 대기 버전이 있고 확인 필요가 없으면 그 버전에 제출을 '제안'한다(담당자 확인 대기).

실행: python -m cellsure_ax.departments <첨부1 엑셀>   # 등록부 만들기
      python -m cellsure_ax.dept_agent                    # http://127.0.0.1:8791/dept/
"""

import json
import os
import re

import uvicorn

from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route

from . import a2a, departments, obs, store, tools
from .cellsure_api import ApiError, CellSureApi
from .guardrails import check_claims, check_reason_basis, proposals as real_proposals
from .engine import run

PORT = int(os.environ.get("AX_DEPT_PORT", 8791))
BASE_URL = os.environ.get("AX_DEPT_BASE_URL", f"http://127.0.0.1:{PORT}")

# 보류 알림을 받는 쪽은 부서 담당자다. /aggregates·/validation은 경영기획 전용 화면(PlanningOnly)이라 부서가 열 수 없다.
# 부서가 할 일(파일 올리기·재제출)은 제출 현황 화면에서 한다(design-fe App.tsx). 옛 /cycles/{id}는 FE에 없는 라우트였다.
HOLD_NOTICE_PATH = "/submissions"

REVISER_TOOLS = {"list_open_submissions", "get_gaps", "get_reasons", "get_review_history", "list_my_pending",
                 "propose_reason_submission"}

REVISER_PROMPT = """너는 CellSure {dept} 부서 담당자를 돕는 '소명 보완' Agent다. 경영기획이 소명을 반려했다.
CellSure 규칙: 반려된 버전에는 소명을 다시 쓸 수 없고, 같은 회차에 파일을 다시 올린 새 버전에 소명을 쓴다.

할 일
1. 요청에 반려 사유·이전 소명·다시 올린 버전(갭 포함)이 들어 있다. 필요하면 get_gaps로 더 읽는다.
2. 반려 사유를 항목별로 나누고, 각 항목을 메운 보완 초안을 쓴다.
   - 첫 문장: 시트·계정·기간·비교 기준·증감액(천원)·증감률. 숫자는 도구 결과 그대로.
   - 요청에 "담당자가 보충한 사실"이 있으면 그 사실을 쓴다.
   - 담당자만 아는 사실(구체적 원인, 계약·거래명, 시점, 지속 여부 등)이 이전 소명·보충 사실에 없으면 지어내지 말고
     "[확인 필요: 무엇]"으로 남긴다.
   - 반려 사유 항목마다 근거가 이전 소명이나 보충 사실에 있어야 한다. 없으면 추정해서 쓰지 말고("영향은 크지 않을 것으로
     보입니다" 같은 짐작 금지) [확인 필요]로 남긴다. 보충 사실로 충분한 항목에는 추가 근거를 요구하지 않는다.
3. 다시 올린 버전(resubmitted_version)은 요청에 들어 있다.
   - null이면 제안하지 않는다(상태: 재업로드 필요).
   - 있고 초안에 [확인 필요]가 하나도 없으면: 그 버전의 gap_cell_id(이전 버전 ID가 아님)로 propose_reason_submission을 부른다.
     basis에 원인(cause)·지속성(persistence)·계획 영향(plan_impact)마다 근거 구절을 담당자 보충 사실이나 이전 소명에서
     그대로 옮긴다. 갭이 여럿이면 계정마다 따로 넣고 계정은 account 칸에 쓴다(quote 앞에 붙이지 않는다). 근거 구절이 없는 항목이 있으면 그 항목은 [확인 필요]로 남기고 제안하지 않는다.
     quote는 원문 글자 그대로다(본문처럼 다듬거나 어미를 바꾸지 않는다). 도구가 BASIS_NOT_FOUND를 돌려주면
     보충 사실·이전 소명에서 구절을 다시 복사해 한 번 더 부른다.
   - 그 밖에는 제안하지 않는다.
4. 마지막 답 형식
   상태: 제안함(pending_id=…) | 정보 필요 | 재업로드 필요
   반려 사유 대응: 항목별 한 줄
   질문: 담당자에게 물을 것(없으면 없음)
   초안: 보완 소명 본문

한국어로 쓴다."""


def status_of(answer):
    if re.search(r"상태:\s*제안함", answer or ""):
        return "PROPOSED"
    if re.search(r"상태:\s*재업로드", answer or ""):
        return "NEEDS_REUPLOAD"
    return "NEEDS_INPUT"


async def revise(api, user, version, department, facts=None, agent_name="dept-agent/reason-reviser",
                 server=None, verbose=True):
    """소명 보완 기능 Agent 한 번 실행. A2A handler와 평가(10장)가 같은 함수를 쓴다.
    facts: 담당자가 보충한 사실(선택). 없으면 Agent는 담당자만 아는 사실을 [확인 필요]로 남긴다."""
    # 10장: 다시 올린 검토 대기 버전이 있는지도 코드가 정한다. 평가에서 Agent가 이 판단을 자주 틀렸다.
    found = resubmission_state(api, version)
    if found["state"] == "RESOLVED":
        # 다시 올린 버전이 이미 승인됐다. 보완할 것이 없으니 LLM을 부르지 않는다(필요한 곳에만 LLM).
        return {"answer": f"상태: 해결됨\n반려 뒤 다시 올린 버전 {found['version']}가 이미 승인돼 보완할 것이 없습니다.",
                # 답의 버전 번호가 어디서 왔는지 남긴다(평가의 '근거 없는 숫자' 지표가 출처로 본다)
                "trace": [], "steps": 0, "retried": False, "resubmitted_version": None,
                "question": f"버전 {version}의 소명이 반려됐다. (코드 확인: 반려 뒤 다시 올린 버전 {found['version']}가 승인됨)",
                "approved_version": found["version"], "status": "ALREADY_RESOLVED"}
    resubmission = found["version"]
    # 꼭 필요한 맥락은 Agent가 도구를 부르길 기대하지 않고 코드가 먼저 읽어 넘긴다(8장).
    rejections = [e for e in tools.get_review_history(api, version) if e["action"] == "REJECT"]
    previous = tools.get_reasons(api, version)
    context = json.dumps({"rejection": rejections[-1] if rejections else None, "previous_reasons": previous,
                          "resubmitted_version": resubmission and tools.limit_gaps(tools.get_gaps(api, resubmission))},
                         ensure_ascii=False)
    question = f"버전 {version}의 소명이 반려됐다. 반려 사유를 반영해 보완해라.\n반려 정보·이전 소명·다시 올린 버전: {context}"
    if facts:
        question += f"\n담당자가 보충한 사실: {facts}"
    # 근거가 될 수 있는 원문 = 담당자 보충 사실 + 이전 소명. 그 밖(갭 숫자, Agent 자신의 추론)은 근거가 아니다.
    sources = [facts or ""] + [r.get("content") or "" for r in previous]
    guards = {"propose_reason_submission": lambda args: check_reason_basis(args.get("basis"), sources)}
    ask = lambda q: run(q, user, system_prompt=REVISER_PROMPT.format(dept=department), agent_name=agent_name,
                        allowed_tools=REVISER_TOOLS, verbose=verbose, server=server, tool_guards=guards)
    out = await ask(question)
    out["retried"] = False
    if needs_retry(out, resubmission):
        # 10장 평가(R07): 다시 올린 버전이 맥락에 있는데도 "재업로드 필요"라고 답하고 제안하지 않았다.
        # 코드가 모순을 알아채면 사실을 짚어 주고 한 번만 다시 돌린다(무한 반복 없음).
        # 10장 평가: "제안해라"로 다시 물으면 Agent가 근거 검사를 꼼수로 통과했다(원인 구절을 지속성 근거로 재사용).
        # 그래서 두 갈래를 같은 무게로 준다.
        question += (f"\n주의(코드 확인): 다시 올린 검토 대기 버전 {resubmission}이 있다. 원인·지속성·계획 영향이 모두 "
                     f"보충 사실·이전 소명에 적혀 있으면 그 버전에 제안하고, 하나라도 없으면 그 항목을 [확인 필요]로 남겨라.")
        out = await ask(question)
        out["retried"] = True
    out["question"] = question   # 평가가 '입력에 있던 숫자'를 판단할 근거
    out["resubmitted_version"] = resubmission
    out["status"] = final_status(out)
    return out


def resubmission_state(api, rejected_version):
    """반려된 버전 뒤에 같은 원장·같은 회차로 무엇이 올라왔나. 코드가 정한다(10장).
    - RESUBMITTED: 검토 대기 버전이 있다 → 그 버전에 보완 초안
    - RESOLVED: 뒤에 올린 버전이 이미 승인됐다 → 보완할 것이 없다
    - NONE: 아무것도 없다 → 다시 올려야 한다
    16장 실제 흐름: 예전에는 '열린 회차 어디든 최신이 검토 대기인가'만 봐서, 다시 올려 승인까지 끝난 부서에
    "다시 올려 주세요"라고 알렸다. 다른 원장의 검토 대기 버전을 다시 올린 버전으로 볼 수도 있었다."""
    rejected = str(rejected_version)
    for cycle in api.get("/cycles"):
        if cycle["collection_cycle_status"] != "OPEN":
            continue
        for sub in api.get(f"/submissions?collection_cycle_id={cycle['collection_cycle_id']}"):
            versions = sorted(sub["versions"], key=lambda v: v["document_version_version_no"])
            no = next((v["document_version_version_no"] for v in versions if str(v["document_version_id"]) == rejected), None)
            if no is None:
                continue   # 다른 원장·회차
            later = [v for v in versions if v["document_version_version_no"] > no
                     and v["document_version_workflow_status"] != "SUPERSEDED"]
            pending = [v for v in later if v["document_version_workflow_status"] == "PENDING_REVIEW"]
            if pending:
                return {"state": "RESUBMITTED", "version": str(pending[-1]["document_version_id"])}
            approved = [v for v in later if v["document_version_workflow_status"] == "APPROVED"]
            if approved:
                return {"state": "RESOLVED", "version": str(approved[-1]["document_version_id"])}
            return {"state": "NONE", "version": None}
    return {"state": "NONE", "version": None}


def resubmitted_version(api, rejected_version):
    """같은 원장·회차에 다시 올린 검토 대기 버전 ID(없으면 None)."""
    found = resubmission_state(api, rejected_version)
    return found["version"] if found["state"] == "RESUBMITTED" else None


def placeholder_questions(answer):
    """초안의 [확인 필요: …]를 담당자 질문 목록으로. Agent가 '질문: 없음'이라고 해도 코드가 질문을 만든다(10장)."""
    seen = []
    for q in re.findall(r"\[확인 필요[:：]?\s*([^\]]+)\]", answer or ""):
        q = q.strip()
        if q and q not in seen:
            seen.append(q)
    return seen


def needs_retry(out, resubmission):
    """다시 올린 버전이 있고, 초안에 빈칸도 없는데, 제안하지 않았으면 모순이다."""
    return bool(resubmission) and not real_proposals(out["trace"]) and not placeholder_questions(out.get("answer"))


def final_status(out):
    """상태는 코드가 정한다: 실제 제안 있음 → PROPOSED, 다시 올린 버전 없음 → NEEDS_REUPLOAD, 그 밖 → NEEDS_INPUT."""
    if real_proposals(out["trace"]):
        return "PROPOSED"
    return "NEEDS_REUPLOAD" if out.get("resubmitted_version") is None else "NEEDS_INPUT"


def card_for(dept, base_url=BASE_URL):
    name = departments.display_name(dept)
    scope = f" 실본부 {len(dept['headquarters'])}개·팀 {dept['team_count']}개." if dept.get("team_count") else ""
    return a2a.agent_card(
        name=f"CellSure 부서 Agent · {name}",
        description=f"{name} 담당자를 대신해 반려된 소명의 보완 초안을 준비한다.{scope} 제출은 담당자가 확정한다.",
        url=f"{base_url}/dept/{dept['slug']}/",
        skills=[{
            "id": "revise_reason",
            "name": "소명 보완",
            "description": "반려 사유를 반영한 보완 소명 초안을 만들고, 필요한 정보를 묻거나 재제출을 제안한다(담당자 확인 필요).",
            "tags": ["cellsure", "gap", "reason"],
            "examples": ['{"event": "REASON_REJECTED", "document_version_id": "<반려된 버전>"}'],
        }],
    )


HOLD_ACTIONS = {
    "NOT_SUBMITTED": "이 회차 파일을 올려 주세요.",
    "REJECTED_NOT_RESUBMITTED": "반려 사유를 반영해 같은 회차에 다시 올려 주세요.",
    "PENDING_REVIEW": "경영기획 검토 중입니다. 부서가 할 일은 없습니다.",
    "APPROVED_WITH_NEWER_PENDING": "승인본 뒤에 올린 새 버전을 경영기획이 검토 중입니다. 새 버전이 맞는지 확인해 주세요.",
}


# 반려 → 보완 초안이 실제로 만들어졌을 때만 담당자에게 알린다(16장, 11/26 PM). 반려 사실은 BE REJECTED 알림 하나로
# 보낸다(알림 중계기 CELL-205). 그래서 초안 없이 끝난 결과(사실 요청·다시 올리기)는 따로 알리지 않는다.
# 문구는 코드가 정한다. 보완 Agent의 답에는 금액이 있어 그대로 보내지 않는다.
DRAFT_READY_NOTICE = ("보완 초안 준비됨", "반려 사유를 반영한 소명 보완 초안을 Agent가 만들었습니다(확인 대기 #{pending}). "
                                         "CellSure에서 초안을 확인하고 제출해 주세요.")


class McpNotifier:
    """16장: 사내 알림 MCP(notify_mcp)의 notify_person을 부른다. 부서 Agent는 Teams·메일을 직접 모른다."""

    def __init__(self, url, agent_name):
        self.url, self.agent_name = url, agent_name

    async def notify(self, *, meta=None, **args):
        from mcp import Client
        from mcp.client.streamable_http import streamable_http_client
        from mcp.shared._httpx_utils import create_mcp_http_client
        async with create_mcp_http_client(headers={"X-CellSure-Agent": self.agent_name}) as http:
            async with Client(streamable_http_client(self.url, http_client=http)) as c:
                result = await c.call_tool("notify_person", args, meta=meta)
        return json.loads(result.content[0].text)


class DeptAgent:
    """부서 하나 = 부서 Agent 하나. 담당자·원장·Card가 부서마다 다르다."""

    def __init__(self, dept, base_url=BASE_URL, api_factory=CellSureApi, notifier=None, auth=None, db=None):
        self.dept = dept
        self.notifier = notifier
        self.card = card_for(dept, base_url)
        self.api_factory = api_factory
        self.server = a2a.A2AServer(self.card, self.handle, auth=auth, db=db)

    def handle_hold(self, task, data):
        """화이트보드 4 → 부서: 집계 보류 알림. 판단할 것이 없어 LLM 없이 코드로 답한다(필요한 곳에만 LLM)."""
        mine = [b for b in data.get("blockers") or [] if str(b.get("ledger_id")) in self.dept["ledger_ids"]]
        if not mine:
            a2a.set_state(task, "rejected", f"{departments.display_name(self.dept)} 원장은 이 보류의 대상이 아닙니다.")
            return
        todo = [{"ledger_name": b["ledger_name"], "state": b["state"], "action": HOLD_ACTIONS.get(b["state"], "담당자 확인")}
                for b in mine]
        a2a.add_artifact(task, "hold_ack", [
            a2a.text_part("\n".join(f"{t['ledger_name']}: {t['action']}" for t in todo)),
            a2a.data_part({"department": departments.display_name(self.dept),
                           "collection_cycle_id": data.get("collection_cycle_id"), "todo": todo}),
        ])
        return todo

    async def _notify_person(self, task, **notice):
        """부서 담당자(사람)에게 알린다. 실패해도 A2A 응답은 그대로 둔다(알림은 부가 기능)."""
        user = self.dept.get("user_id")
        if not (self.notifier and user):
            return None
        try:
            out = await self.notifier.notify(recipient_user_id=str(user), **notice)
        except Exception as e:
            out = {"error": "NOTIFY_FAILED", "message": type(e).__name__}
        a2a.add_artifact(task, "person_notice", [a2a.data_part(out)])
        return out

    async def notify_hold(self, task, data, todo):
        """보류가 확정됐으니 부서 담당자에게도 알린다. 할 일이 있는 원장만, 숫자 없이 링크로."""
        todo = [t for t in todo if t["state"] != "PENDING_REVIEW"]   # 경영기획 검토 중이면 부서가 할 일이 없다
        cycle = data.get("collection_cycle_id")
        if not (todo and cycle):
            return None
        return await self._notify_person(
            task, kind="AGGREGATE_HOLD", title=f"회차 {cycle} 집계 보류 — 할 일 {len(todo)}건",
            message="\n".join(f"{t['ledger_name']}: {t['action']}" for t in todo), link_path=HOLD_NOTICE_PATH)

    async def notify_draft_ready(self, task, version, status, pending_id=None, proposed_on=None):
        """보완 초안이 확인 대기에 올라갔을 때만 담당자에게 알린다. 초안이 있는 버전으로 안내한다."""
        if status != "PROPOSED":
            return None
        title, message = DRAFT_READY_NOTICE
        draft_on = proposed_on or version
        return await self._notify_person(
            task, kind="REVISION_DRAFT_READY", title=f"버전 {draft_on} {title}",
            message=message.format(pending=pending_id), link_path=f"/versions/{draft_on}")

    async def handle(self, task, msg):
        data = next((p["data"] for p in msg["parts"] if p.get("kind") == "data"), None)
        if data and data.get("event") == "AGGREGATE_HOLD":
            todo = self.handle_hold(task, data)
            if todo:
                await self.notify_hold(task, data, todo)
            return
        if not data or data.get("event") != "REASON_REJECTED" or not data.get("document_version_id"):
            a2a.set_state(task, "rejected", "REASON_REJECTED 이벤트와 document_version_id가 필요합니다.")
            return
        user = self.dept.get("user_id")
        if not user:
            a2a.set_state(task, "failed", f"{departments.display_name(self.dept)}에 부서 담당자(PRIMARY)가 없습니다.")
            return

        version = data["document_version_id"]
        api = self.api_factory(user)
        # 자기 부서 원장의 버전만 받는다. 잘못 온 알림을 다른 부서 담당자 권한으로 처리하지 않게.
        try:
            ledger_id = api.get(f"/versions/{version}/gaps")["version"]["ledger_id"]
        except ApiError as e:   # 다른 부서 버전이면 BE가 권한 오류를 낸다
            ledger_id = f"조회 불가({e.status})"
        if str(ledger_id) not in self.dept["ledger_ids"]:
            a2a.set_state(task, "rejected", f"버전 {version}은 {departments.display_name(self.dept)} 원장이 아닙니다.")
            return

        out = await revise(api, user, version, departments.display_name(self.dept), facts=data.get("facts"),
                           agent_name=f"dept-agent/{self.dept['slug']}/reason-reviser")
        proposals = real_proposals(out["trace"])
        a2a.add_artifact(task, "revision_draft", [
            a2a.text_part(out["answer"] or out.get("error", "")),
            a2a.data_part({"department": departments.display_name(self.dept),
                           "rejected_document_version_id": version,
                           # 상태도 답이 아니라 실제 제안 여부로 정한다
                           "status": out["status"],
                           "questions": placeholder_questions(out["answer"]),
                           "proposed_on": proposals[-1]["args"]["document_version_id"] if proposals else None,
                           "pending_id": proposals[-1]["pending_id"] if proposals else None,
                           "warnings": check_claims(out["answer"], out["trace"]),
                           "tool_calls": [t["tool"] for t in out["trace"]]}),
        ])
        await self.notify_draft_ready(task, version, out["status"],
                                   pending_id=proposals[-1]["pending_id"] if proposals else None,
                                   proposed_on=proposals[-1]["args"]["document_version_id"] if proposals else None)


def create_app(depts, base_url=BASE_URL, api_factory=CellSureApi, notify_url=None, auth=None, db=None):
    notify_url = notify_url or os.environ.get("AX_NOTIFY_URL")   # 예: http://127.0.0.1:8767/mcp (16장)
    agents = [DeptAgent(d, base_url, api_factory,
                        McpNotifier(notify_url, f"dept-agent/{d['slug']}") if notify_url else None,
                        auth=auth, db=db) for d in depts]
    index = lambda r: JSONResponse([a.card for a in agents])
    # 부서마다 Agent가 따로 있어도 프로세스는 하나다. 헬스체크는 프로세스에 한 번(첫 부서의 저장소를 본다)
    checks = {"task-store": agents[0].server.tasks.ping} if agents else {}
    app = Starlette(routes=[Route("/dept/", index), *obs.health_routes("dept-agent", checks)] +
                    [Mount(f"/dept/{a.dept['slug']}", app=a.server.app()) for a in agents])
    app.agents = agents
    return app


def main():
    depts = departments.load()
    auth, host = a2a.TokenAuth.from_env(), a2a.bind_host()
    a2a.check_bind(host, auth)
    app = create_app(depts, auth=auth, db=store.open_default())
    recovered = sum(a.server.recover() for a in app.agents)
    print(f"부서 Agent {len(depts)}개: {BASE_URL}/dept/ (바인드 {host}, 입구 인증 {'켬' if auth else '끔'}, "
          f"재시작으로 닫은 작업 {recovered}건)")
    for d in depts:
        print(f"  /dept/{d['slug']}/  {departments.display_name(d)}  담당자 {d['user_id'] or '없음'}  원장 {d['ledger_ids']}")
    uvicorn.run(obs.wrap(app, "dept-agent"), host=host, port=PORT)


if __name__ == "__main__":
    main()
