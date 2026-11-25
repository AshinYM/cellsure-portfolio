"""A2A 최소 구현 시험. 가짜 handler로 Agent Card·message/send·tasks/get·상태 전이를 본다(모델·BE 없이)."""

import asyncio
import time
import unittest
from unittest import mock

from starlette.testclient import TestClient

from cellsure_ax import a2a, dept_agent, planner_agent

DEPT_X = {"slug": "9001", "organization_id": "9001", "organization_key": "X01", "organization_name": "조직X",
          "division_name": "사업부가", "headquarters": ["실본부가", "실본부나"], "team_count": 5,
          "user_id": "8001", "ledger_ids": ["7001"]}
DEPT_Y = {"slug": "9002", "organization_id": "9002", "organization_key": "X02", "organization_name": "조직Y",
          "division_name": None, "headquarters": [], "team_count": 0, "user_id": None, "ledger_ids": ["7002"]}


def rpc(client, method, params):
    return client.post("/", json={"jsonrpc": "2.0", "id": "1", "method": method, "params": params}).json()


def wait(client, task_id):
    for _ in range(50):
        task = rpc(client, "tasks/get", {"id": task_id})["result"]
        if task["status"]["state"] in a2a.TERMINAL:
            return task
        time.sleep(0.02)
    raise AssertionError("Task가 끝나지 않음")


CARD = a2a.agent_card("테스트", "설명", "http://x/", [{"id": "s", "name": "s", "description": "d", "tags": []}])


class A2ATest(unittest.TestCase):

    def test_Agent_Card를_공개한다(self):
        with TestClient(a2a.A2AServer(CARD, None).app()) as c:
            card = c.get("/.well-known/agent-card.json").json()
        self.assertEqual((card["name"], card["skills"][0]["id"]), ("테스트", "s"))

    def test_메시지를_받으면_Task를_바로_돌려주고_끝나면_결과를_붙인다(self):
        async def handler(task, msg):
            a2a.add_artifact(task, "echo", [a2a.data_part(msg["parts"][0]["data"])])

        with TestClient(a2a.A2AServer(CARD, handler).app()) as c:
            first = rpc(c, "message/send", {"message": a2a.message([a2a.data_part({"x": 1})])})["result"]
            done = wait(c, first["id"])

        self.assertIn(first["status"]["state"], {"submitted", "working"})
        self.assertEqual(done["status"]["state"], "completed")
        self.assertEqual(done["artifacts"][0]["parts"][0]["data"], {"x": 1})

    def test_handler가_실패하면_failed와_원인을_남긴다(self):
        async def handler(task, msg):
            raise RuntimeError("모델 호출 실패")

        with TestClient(a2a.A2AServer(CARD, handler).app()) as c:
            task = rpc(c, "message/send", {"message": a2a.message([a2a.text_part("hi")])})["result"]
            done = wait(c, task["id"])

        self.assertEqual(done["status"]["state"], "failed")
        self.assertIn("모델 호출 실패", done["status"]["message"]["parts"][0]["text"])

    def test_없는_메서드와_Task는_JSON_RPC_오류다(self):
        with TestClient(a2a.A2AServer(CARD, None).app()) as c:
            self.assertEqual(rpc(c, "tasks/cancel", {})["error"]["code"], -32601)
            self.assertEqual(rpc(c, "tasks/get", {"id": "없음"})["error"]["code"], -32001)

    def test_경영기획_Agent는_소명_제출_이벤트가_아니면_거절한다(self):
        with TestClient(planner_agent.server.app()) as c:
            task = rpc(c, "message/send", {"message": a2a.message([a2a.text_part("아무 말")])})["result"]
            done = wait(c, task["id"])
        self.assertEqual(done["status"]["state"], "rejected")

    def test_경영기획_소명_검토_Agent는_필요한_도구만_쓴다(self):
        self.assertEqual(planner_agent.REVIEWER_TOOLS,
                         {"get_gaps", "get_reasons", "list_my_pending", "propose_review_decision"})
        self.assertNotIn("propose_reason_submission", planner_agent.REVIEWER_TOOLS)


    def test_부서_Agent는_반려_이벤트가_아니면_거절한다(self):
        with TestClient(dept_agent.create_app([DEPT_X], "http://t")) as c:
            msg = a2a.message([a2a.data_part({"event": "REASON_SUBMITTED", "document_version_id": "1"})])
            res = c.post("/dept/9001/", json={"jsonrpc": "2.0", "id": "1", "method": "message/send",
                                              "params": {"message": msg}}).json()["result"]
            for _ in range(50):
                done = c.post("/dept/9001/", json={"jsonrpc": "2.0", "id": "2", "method": "tasks/get",
                                                   "params": {"id": res["id"]}}).json()["result"]
                if done["status"]["state"] in a2a.TERMINAL:
                    break
        self.assertEqual(done["status"]["state"], "rejected")

    def test_부서마다_Agent_Card가_따로_있다(self):
        with TestClient(dept_agent.create_app([DEPT_X, DEPT_Y], "http://t")) as c:
            x = c.get("/dept/9001/.well-known/agent-card.json").json()
            y = c.get("/dept/9002/.well-known/agent-card.json").json()
            index = c.get("/dept/").json()
        self.assertEqual(x["name"], "CellSure 부서 Agent · 사업부가 (조직X)")
        self.assertIn("실본부 2개·팀 5개", x["description"])
        self.assertEqual(x["url"], "http://t/dept/9001/")
        self.assertEqual(y["name"], "CellSure 부서 Agent · 조직Y")   # 엑셀에 없는 조직은 BE 이름만
        self.assertEqual([a["url"] for a in index], ["http://t/dept/9001/", "http://t/dept/9002/"])

    def test_부서_Agent는_다른_부서_원장의_버전을_거절한다(self):
        class FakeApi:
            def __init__(self, user): self.user = user
            def get(self, path): return {"version": {"ledger_id": "7002"}}
        agent = dept_agent.DeptAgent(DEPT_X, "http://t", api_factory=FakeApi)
        task = {"status": {}}
        msg = a2a.message([a2a.data_part({"event": "REASON_REJECTED", "document_version_id": "55"})])
        asyncio.run(agent.handle(task, msg))
        self.assertEqual(task["status"]["state"], "rejected")
        self.assertIn("원장이 아닙니다", task["status"]["message"]["parts"][0]["text"])

    def test_소명_보완_Agent는_결정_도구를_쓰지_못한다(self):
        self.assertIn("get_review_history", dept_agent.REVISER_TOOLS)
        self.assertNotIn("propose_review_decision", dept_agent.REVISER_TOOLS)

    def test_보완_상태는_코드가_정한다(self):
        proposed = {"trace": [{"tool": "propose_reason_submission", "args": {}, "result": '{"pending_id": 1}'}],
                    "resubmitted_version": "2"}
        self.assertEqual(dept_agent.final_status(proposed), "PROPOSED")
        self.assertEqual(dept_agent.final_status({"trace": [], "resubmitted_version": None}), "NEEDS_REUPLOAD")
        self.assertEqual(dept_agent.final_status({"trace": [], "resubmitted_version": "2"}), "NEEDS_INPUT")

    def test_다시_올린_버전은_반려된_버전이_아닌_검토_대기_버전이다(self):
        with mock.patch.object(dept_agent.tools, "list_open_submissions", return_value=[
                {"latest_document_version_id": "5", "latest_status": "PENDING_REVIEW"}]):
            self.assertEqual(dept_agent.resubmitted_version(None, "4"), "5")
            self.assertIsNone(dept_agent.resubmitted_version(None, "5"))
        with mock.patch.object(dept_agent.tools, "list_open_submissions", return_value=[
                {"latest_document_version_id": "4", "latest_status": "REJECTED"}]):
            self.assertIsNone(dept_agent.resubmitted_version(None, "4"))

    def test_다시_올린_버전이_있는데_빈칸도_제안도_없으면_다시_돌린다(self):
        none = {"trace": [], "answer": "상태: 재업로드 필요\n초안: 완성본"}
        self.assertTrue(dept_agent.needs_retry(none, "5"))
        self.assertFalse(dept_agent.needs_retry(none, None))                                   # 정말 재업로드 필요
        self.assertFalse(dept_agent.needs_retry({**none, "answer": "초안: [확인 필요: 원인]"}, "5"))  # 정보 필요가 맞음

    def test_확인_필요_항목은_코드가_질문으로_뽑는다(self):
        answer = "질문: 없음\n초안: [확인 필요: 계약명] 때문이며 [확인 필요: 지속 여부]이고 [확인 필요: 계약명]"
        self.assertEqual(dept_agent.placeholder_questions(answer), ["계약명", "지속 여부"])

    def test_보완_결과_상태를_답에서_읽는다(self):
        self.assertEqual(dept_agent.status_of("상태: 제안함(pending_id=3)"), "PROPOSED")
        self.assertEqual(dept_agent.status_of("상태: 재업로드 필요"), "NEEDS_REUPLOAD")
        self.assertEqual(dept_agent.status_of("상태: 정보 필요"), "NEEDS_INPUT")


if __name__ == "__main__":
    unittest.main()
