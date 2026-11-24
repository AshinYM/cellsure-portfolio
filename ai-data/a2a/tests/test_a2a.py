"""A2A 최소 구현 시험. 가짜 handler로 Agent Card·message/send·tasks/get·상태 전이를 본다(모델·BE 없이)."""

import time
import unittest

from starlette.testclient import TestClient

from cellsure_ax import a2a, planner_agent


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


if __name__ == "__main__":
    unittest.main()
