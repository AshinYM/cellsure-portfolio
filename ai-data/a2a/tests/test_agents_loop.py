"""경영기획 Agent(A2A 라우팅·최소 권한), 2장 tool calling 루프, 4장 소명 작성 명령, 실행 엔진 고르기.
모델은 가짜다. Agent가 '무엇을 받고 무엇을 하는지'만 본다."""

import asyncio
import contextlib
import io
import json
import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

from cellsure_ax import a2a, engine, mcp_server, planner_agent, step02_tool_loop, step04_dept_agent


def task():
    return {"status": {"state": "working"}, "artifacts": []}


def msg(data):
    return {"parts": [a2a.text_part("…"), a2a.data_part(data)]}


def proposal_trace(tool, args, pending_id=7):
    return [{"tool": "get_gaps", "args": {}, "result": "{}"},
            {"tool": tool, "args": args, "result": json.dumps({"pending_id": pending_id, "status": "PENDING"})}]


class PlannerAgentTest(unittest.TestCase):

    def setUp(self):
        p = mock.patch.object(planner_agent, "PLANNER_USER", "1361")
        p.start()
        self.addCleanup(p.stop)

    def test_소명_검토와_집계_검토는_각자_필요한_도구만_받는다(self):
        seen = []

        async def fake_run(question, user, **kw):
            seen.append((user, kw["agent_name"], set(kw["allowed_tools"])))
            return {"answer": "권고: 반려", "trace": [], "steps": 1}
        with mock.patch.object(planner_agent, "run", fake_run):
            asyncio.run(planner_agent.review("5001", "1361", "사업부X (조직X)", "메모"))
            asyncio.run(planner_agent.review_aggregate("788", "1361"))

        (u1, n1, t1), (u2, n2, t2) = seen
        self.assertEqual(t1, {"get_gaps", "get_reasons", "list_my_pending", "propose_review_decision"})
        self.assertEqual(t2, {"get_cycle_review", "list_my_pending", "propose_aggregate_decision"})
        self.assertNotIn("propose_aggregate_decision", t1)   # 소명 검토가 집계를 제안할 수 없다
        self.assertEqual((n1, n2), (planner_agent.REVIEWER_NAME, planner_agent.AGGREGATOR_NAME))

    def test_제출_알림을_받으면_검토하고_실제_제안을_결과로_낸다(self):
        out = {"answer": "권고: 반려\n지속성 미충족\npending_id 7", "steps": 3,
               "trace": proposal_trace("propose_review_decision", {"document_version_id": "5001", "decision": "REJECT"})}
        t = task()
        with mock.patch.object(planner_agent, "review", mock.AsyncMock(return_value=out)) as review:
            asyncio.run(planner_agent.handle(t, msg({"event": "REASON_SUBMITTED", "document_version_id": "5001",
                                                     "department": "사업부X (조직X)", "note": "메모"})))
        review.assert_awaited_once_with("5001", "1361", "사업부X (조직X)", "메모")
        data = t["artifacts"][0]["parts"][1]["data"]
        self.assertEqual((data["proposed_decision"], data["pending_id"]), ("REJECT", 7))
        self.assertEqual(data["warnings"], [])
        self.assertEqual(t["status"]["state"], "working")   # 실패로 바꾸지 않는다

    def test_제안했다고_말만_하고_제안이_없으면_실패로_알린다(self):
        out = {"answer": "권고: 승인. pending_id 99로 제안했습니다.", "steps": 2,
               "trace": [{"tool": "get_gaps", "args": {}, "result": "{}"}]}
        t = task()
        with mock.patch.object(planner_agent, "review", mock.AsyncMock(return_value=out)):
            asyncio.run(planner_agent.handle(t, msg({"event": "REASON_SUBMITTED", "document_version_id": "5001"})))
        data = t["artifacts"][0]["parts"][1]["data"]
        self.assertIsNone(data["pending_id"])
        self.assertTrue(data["warnings"])            # 지어낸 pending_id를 가드레일이 잡는다(8장)
        self.assertEqual(t["status"]["state"], "failed")
        self.assertTrue(data["retryable"])

    def test_제안_저장_여부가_불확실하면_자동_재전송을_허용하지_않는다(self):
        for out in (
            {"answer": None, "trace": []},
            {"answer": "저장 오류", "trace": [{"tool": "propose_review_decision", "args": {}, "result": ""}]},
        ):
            with self.subTest(out=out):
                t = task()
                with mock.patch.object(planner_agent, "review", mock.AsyncMock(return_value=out)):
                    asyncio.run(planner_agent.handle(t, msg({"event": "REASON_SUBMITTED", "document_version_id": "5001"})))
                self.assertEqual(t["status"]["state"], "failed")
                self.assertFalse(t["artifacts"][0]["parts"][1]["data"]["retryable"])

    def test_이벤트의_비숫자_버전_ID는_검토_전에_거절한다(self):
        t = task()
        with mock.patch.object(planner_agent, "review", mock.AsyncMock()) as review:
            asyncio.run(planner_agent.handle(t, msg({"event": "REASON_SUBMITTED", "document_version_id": "version 8"})))
        review.assert_not_called()
        self.assertEqual(t["status"]["state"], "rejected")

    def test_모델이_보낸_잘못된_ID_대신_검토_이벤트의_버전을_조회한다(self):
        replies = [
            FakeMessage(tool_calls=[
                tool_call("gaps", "get_gaps", {"document_version_id": "R3"}),
                tool_call("reasons", "get_reasons", {"document_version_id": "9999"}),
            ]),
            FakeMessage(content="검토"),
        ]
        create = mock.AsyncMock(side_effect=[SimpleNamespace(choices=[SimpleNamespace(message=m)]) for m in replies])
        client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        with mock.patch.object(engine.llm, "make_client", return_value=client), \
                mock.patch.object(mcp_server.tools, "get_gaps", return_value={"gaps": []}) as gaps, \
                mock.patch.object(mcp_server.tools, "get_reasons", return_value=[]) as reasons, \
                mcp_server.acting_as("1361"):
            out = asyncio.run(planner_agent.review("5001", "1361", server=mcp_server.server, verbose=False))
        self.assertEqual(gaps.call_args.kwargs["document_version_id"], "5001")
        self.assertEqual(reasons.call_args.kwargs["document_version_id"], "5001")
        self.assertEqual([item["args"]["document_version_id"] for item in out["trace"]], ["5001", "5001"])

    def test_집계_검토_요청을_받으면_집계_검토로_보낸다(self):
        out = {"answer": "권고: 보류", "steps": 3,
               "trace": proposal_trace("propose_aggregate_decision", {"collection_cycle_id": "788", "decision": "HOLD"}, 8)}
        t = task()
        with mock.patch.object(planner_agent, "review_aggregate", mock.AsyncMock(return_value=out)) as agg:
            asyncio.run(planner_agent.handle(t, msg({"event": "AGGREGATE_REVIEW_REQUESTED", "collection_cycle_id": 788})))
        agg.assert_awaited_once_with("788", "1361")
        self.assertEqual(t["artifacts"][0]["name"], "aggregate_opinion")
        self.assertEqual(t["artifacts"][0]["parts"][1]["data"]["proposed_decision"], "HOLD")

    def test_집계_제안이_없으면_실패로_알린다(self):
        t = task()
        with mock.patch.object(planner_agent, "review_aggregate",
                               mock.AsyncMock(return_value={"answer": None, "error": "max_steps 초과", "trace": []})):
            asyncio.run(planner_agent.handle(t, msg({"event": "AGGREGATE_REVIEW_REQUESTED", "collection_cycle_id": "1"})))
        self.assertEqual(t["status"]["state"], "failed")
        self.assertEqual(t["artifacts"][0]["parts"][0]["text"], "max_steps 초과")

    def test_모르는_이벤트나_빠진_값은_받지_않는다(self):
        for data in ({"event": "HELLO"}, {"event": "REASON_SUBMITTED"}, {"event": "AGGREGATE_REVIEW_REQUESTED"}):
            t = task()
            asyncio.run(planner_agent.handle(t, msg(data)))
            self.assertEqual(t["status"]["state"], "rejected", data)

    def test_경영기획_사용자가_없으면_검토를_시작하지_않는다(self):
        with mock.patch.object(planner_agent, "PLANNER_USER", ""):
            for data in ({"event": "REASON_SUBMITTED", "document_version_id": "1"},
                         {"event": "AGGREGATE_REVIEW_REQUESTED", "collection_cycle_id": "1"}):
                t = task()
                asyncio.run(planner_agent.handle(t, msg(data)))
                self.assertEqual(t["status"]["state"], "failed")
        self.assertEqual({s["id"] for s in planner_agent.CARD["skills"]}, {"review_reason", "review_aggregate"})


# ---- 2장 루프 -----------------------------------------------------------------

def tool_call(call_id, name, args):
    return SimpleNamespace(id=call_id, function=SimpleNamespace(name=name, arguments=json.dumps(args)))


class FakeMessage:
    def __init__(self, content=None, tool_calls=None):
        self.content, self.tool_calls = content, tool_calls

    def model_dump(self, exclude_none=True):
        d = {"role": "assistant", "content": self.content}
        if self.tool_calls:
            d["tool_calls"] = [{"id": c.id, "type": "function",
                                "function": {"name": c.function.name, "arguments": c.function.arguments}}
                               for c in self.tool_calls]
        return d


class FakeOpenAI:
    """정해 둔 답을 차례로 돌려주고, 받은 대화를 남긴다."""

    def __init__(self, replies):
        self.replies, self.requests = list(replies), []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, model, messages, tools):
        self.requests.append(json.loads(json.dumps(messages, default=str)))
        reply = self.replies.pop(0) if self.replies else FakeMessage(tool_calls=[tool_call("again", "get_gaps", {})])
        return SimpleNamespace(choices=[SimpleNamespace(message=reply)], usage={"total_tokens": 1})


class ToolLoopTest(unittest.TestCase):

    def run_loop(self, replies, max_steps=8):
        fake = FakeOpenAI(replies)
        calls = []
        with mock.patch.object(step02_tool_loop, "OpenAI", lambda: fake), \
                mock.patch.object(step02_tool_loop, "run_tool", lambda api, name, args: calls.append((name, args)) or {"ok": name}):
            out = step02_tool_loop.run("갭 있어?", "1364", max_steps=max_steps, verbose=False)
        return out, fake, calls

    def test_도구를_부르고_결과를_같은_id로_붙인_뒤_답한다(self):
        out, fake, calls = self.run_loop([
            FakeMessage(tool_calls=[tool_call("c1", "list_open_submissions", {}),
                                    tool_call("c2", "get_gaps", {"document_version_id": "5001"})]),
            FakeMessage(content="갭 2건입니다."),
        ])
        self.assertEqual(out["answer"], "갭 2건입니다.")
        self.assertEqual(calls, [("list_open_submissions", {}), ("get_gaps", {"document_version_id": "5001"})])
        tool_msgs = [m for m in fake.requests[1] if m["role"] == "tool"]
        self.assertEqual([m["tool_call_id"] for m in tool_msgs], ["c1", "c2"])   # 어느 요청의 결과인지 짝
        self.assertEqual(fake.requests[1][2]["tool_calls"][0]["id"], "c1")      # 모델의 요청도 대화에 남긴다
        self.assertEqual(out["steps"], 2)

    def test_도구를_끝없이_부르면_멈춘다(self):
        out, _, calls = self.run_loop([], max_steps=3)
        self.assertEqual((out["answer"], out["error"], len(calls)), (None, "max_steps 초과", 3))

    def test_명령은_답과_단계를_보여_준다(self):
        with mock.patch.object(step02_tool_loop, "run", return_value={"answer": "없습니다.", "steps": 1, "trace": []}), \
                mock.patch.object(sys, "argv", ["x", "--user", "1364", "갭 있어?"]):
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                step02_tool_loop.main()
        self.assertIn("없습니다.", out.getvalue())


class DeptWriterCliTest(unittest.TestCase):

    def run_cli(self, result):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(step04_dept_agent, "run", mock.AsyncMock(return_value=result)) as run, \
                mock.patch.object(sys, "argv", ["x", "--user", "1364", "원인은 이연이야"]), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            step04_dept_agent.main()
        return run, out.getvalue(), err.getvalue()

    def test_실제_제안만_확인됨으로_보여_준다(self):
        result = {"answer": "pending_id 7로 제안했습니다.", "steps": 3,
                  "trace": proposal_trace("propose_reason_submission", {"document_version_id": "5001"})}
        run, out, err = self.run_cli(result)
        self.assertEqual(run.await_args.kwargs["agent_name"], step04_dept_agent.AGENT_NAME)
        self.assertIn("[확인됨] 실제 제안 pending #7", out)
        self.assertNotIn("[경고]", err)

    def test_제안했다는_말만_있으면_경고한다(self):
        _, out, err = self.run_cli({"answer": "pending_id 42로 제출을 제안했습니다.", "steps": 1, "trace": []})
        self.assertNotIn("[확인됨]", out)
        self.assertIn("[경고]", err)


class EngineTest(unittest.TestCase):

    def test_환경변수로_실행_엔진을_고른다(self):
        handmade, sdk = mock.AsyncMock(return_value="handmade"), mock.AsyncMock(return_value="sdk")
        with mock.patch("cellsure_ax.step03_mcp_agent.run", handmade), mock.patch("cellsure_ax.sdk_agent.run", sdk):
            with mock.patch.dict(os.environ, {"AX_ENGINE": "sdk"}):
                self.assertEqual(asyncio.run(engine.run("q", "u", agent_name="a")), "sdk")
            with mock.patch.dict(os.environ, {"AX_ENGINE": "handmade"}):
                self.assertEqual(asyncio.run(engine.run("q", "u", agent_name="a")), "handmade")
        sdk.assert_awaited_once_with("q", "u", agent_name="a")


if __name__ == "__main__":
    unittest.main()
