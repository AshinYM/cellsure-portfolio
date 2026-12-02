"""F1: 실행 요청 종류별 Agent 실행. 모델은 가짜(engine.run 대체), BE·MCP는 건드리지 않는다."""

import asyncio
import json
import unittest
from unittest import mock

from cellsure_ax import mcp_server, planner_agent, run_executors as rx


def proposal_trace(tool, args, pending_id=7):
    return [{"step": 1, "tool": tool, "args": args, "result": json.dumps({"pending_id": pending_id, "status": "PENDING"})}]


class FakeEngine:
    """engine.run 대신. 부른 인자를 모으고, 그때 acting_as가 정한 사용자도 기록한다."""

    def __init__(self, answer="답", trace=None, error=None):
        self.calls, self.answer, self.trace, self.error = [], answer, trace or [], error

    async def __call__(self, question, user, **kw):
        self.calls.append({"question": question, "user": user, "acting": mcp_server._ACTING_USER.get(), **kw})
        out = {"answer": self.answer, "steps": 2, "trace": self.trace}
        if self.error:
            out["error"] = self.error
        return out


class NoReasonsApi:
    """소명이 하나도 없는 BE. 실행기가 이미 쓴 소명을 읽을 때(QA-3) 진짜 BE를 부르지 않게 한다."""

    def __init__(self, user_id):
        self.user_id = user_id

    def get(self, path):
        if path.endswith("/reasons"):
            return []
        if path.endswith("/gaps"):
            return {"version": {"ledger_id": "1", "previous_document_version_id": None}}
        return {"versions": []}


def run_with(fake, run, history=(), api=NoReasonsApi):
    with mock.patch.object(rx.engine, "run", fake), mock.patch.object(mcp_server, "CellSureApi", api):
        return asyncio.run(rx.execute(run, history))


def req(kind, message="요청", **over):
    return {"agent_run_id": "9", "agent_run_kind": kind, "requester_app_user_id": "8", "message": message,
            "document_version_id": None, "collection_cycle_id": None, "parent_agent_run_id": None,
            "attempt_count": 1, **over}


class DispatchTest(unittest.TestCase):

    def test_소명_작성은_부서_도구만_요청자_권한으로_프로세스_안_서버에_붙는다(self):
        fake = FakeEngine("상태: 정보 필요\n질문: 원인\n초안: …")
        out = run_with(fake, req("DRAFT_REASON", "원인은 계약 이연", document_version_id="5001"))

        call = fake.calls[0]
        self.assertEqual((call["user"], call["acting"]), ("8", "8"))
        self.assertIs(call["server"], mcp_server.server)
        self.assertEqual(set(call["allowed_tools"]), rx.DRAFTER_TOOLS)
        self.assertIn("propose_reason_submission", rx.DRAFTER_TOOLS)
        self.assertNotIn("propose_review_decision", rx.DRAFTER_TOOLS)   # 부서 Agent는 승인·반려를 제안하지 못한다
        self.assertIn("5001", call["question"])
        self.assertIn("원인은 계약 이연", call["question"])
        self.assertEqual(out["reply_text"], "상태: 정보 필요\n질문: 원인\n초안: …")
        self.assertEqual(out["agent_proposal_ids"], [])

    def test_소명_수정도_같은_부서_Agent가_기존_소명을_고친다(self):
        fake = FakeEngine()
        run_with(fake, req("REVISE_REASON", "지속성 문장 추가", document_version_id="5001"))
        self.assertEqual(set(fake.calls[0]["allowed_tools"]), rx.DRAFTER_TOOLS)
        self.assertIn("수정", fake.calls[0]["question"])

    def test_제안이_만들어졌으면_제안_ID를_결과에_담는다(self):
        trace = proposal_trace("propose_reason_submission", {"document_version_id": "5001"}, pending_id=41)
        out = run_with(FakeEngine("상태: 제안함(pending_id=41)", trace), req("DRAFT_REASON", document_version_id="5001"))
        self.assertEqual(out["agent_proposal_ids"], [41])

    def test_제안했다고_말만_하면_경고를_답에_붙인다(self):
        out = run_with(FakeEngine("pending_id 99로 제안했습니다"), req("DRAFT_REASON", document_version_id="5001"))
        self.assertEqual(out["agent_proposal_ids"], [])
        self.assertIn("점검", out["reply_text"])

    def test_첫_초안이_제안없이_끝나면_제안_또는_질문을_한번_더_요청한다(self):
        trace = proposal_trace("propose_reason_submission", {"document_version_id": "5001"}, 41)
        engine = mock.AsyncMock(side_effect=[
            {"answer": "상태: 제안함(pending_id=없음)\n질문: 없음", "trace": []},
            {"answer": "초안을 작성했습니다.", "trace": trace},
        ])
        out = run_with(engine, req("DRAFT_REASON", document_version_id="5001"))
        self.assertEqual(engine.await_count, 2)
        self.assertEqual(out["agent_proposal_ids"], [41])
        self.assertTrue(out["reply_text"].startswith("상태: 제안함(pending_id=41)"))

    def test_두번_모두_제안이_없으면_실제_상태를_표시한다(self):
        engine = FakeEngine("상태: 제안함(pending_id=없음)\n질문: 없음\n초안: 임시 초안")
        out = run_with(engine, req("DRAFT_REASON", document_version_id="5001"))
        self.assertEqual(len(engine.calls), 2)
        self.assertEqual(out["agent_proposal_ids"], [])
        self.assertIn("상태: 제안 미생성", out["reply_text"])
        self.assertNotIn("제안함", out["reply_text"])
        self.assertIn("임시 초안", out["reply_text"])

    def test_마크다운으로_꾸민_거짓_상태도_실제_상태로_교체한다(self):
        engine = FakeEngine("**상태:** 제안함(pending_id=없음)\n질문: 없음\n초안: 임시 초안")
        out = run_with(engine, req("DRAFT_REASON", document_version_id="5001"))
        self.assertIn("상태: 제안 미생성", out["reply_text"])
        self.assertNotIn("제안함", out["reply_text"])

    def test_정보가_필요하거나_제안_호출의_결과가_불명확하면_다시_호출하지_않는다(self):
        cases = [
            FakeEngine("상태: 정보 필요\n질문: 어떤 원인인가요?"),
            FakeEngine("상태: 제안함(pending_id=없음)", [
                {"tool": "propose_reason_submission", "args": {}, "result": "서버 응답 없음"},
            ]),
        ]
        for engine in cases:
            with self.subTest(answer=engine.answer):
                out = run_with(engine, req("DRAFT_REASON", document_version_id="5001"))
                self.assertEqual(len(engine.calls), 1)
                self.assertNotIn("제안함", out["reply_text"])

    def test_근거_문구를_다시_달라거나_질문이_없는_정보_필요는_한번_더_시킨다(self):
        """QA-1(12/2): 근거는 요청 원문에 다 있는데 모델이 basis 문구를 담당자에게 되묻고 끝냈다(화면 초안 제안 2/7)."""
        blocked = [{"tool": "propose_reason_submission", "args": {},
                    "result": json.dumps({"error": "BASIS_NOT_FOUND", "message": "원문에 없음"})}]
        for engine in (FakeEngine("상태: 정보 필요\n질문: 아래 원인 근거를 문장 그대로 다시 주십시오.\n초안: …"),
                       FakeEngine("상태: 정보 필요\n질문: 없음\n초안: …"),
                       FakeEngine("상태: 정보 필요\n질문: 근거 문구를 주시면 제안하겠습니다.\n초안: …", blocked)):
            with self.subTest(answer=engine.answer[:30]):
                run_with(engine, req("DRAFT_REASON", "원인은 계약 이연, 일시적, 연간 영향 없음. 제출 준비해줘",
                                     document_version_id="5001"))
                self.assertEqual(len(engine.calls), 2)
                self.assertIn("근거 문구를 다시 달라고 하지 마세요", engine.calls[1]["question"])

    def test_빈칸이_남았거나_기존_제안이_있으면_다시_시키지_않는다(self):
        for answer in ("상태: 정보 필요\n질문: 없음\n초안: [확인 필요: 지속성]", "상태: 기존 제안 확인 필요\n질문: 없음"):
            engine = FakeEngine(answer)
            with self.subTest(answer=answer):
                run_with(engine, req("DRAFT_REASON", document_version_id="5001"))
                self.assertEqual(len(engine.calls), 1)

    def test_재업로드한_버전의_보완은_앞_버전_소명을_맥락과_근거로_쓴다(self):
        """QA-3(12/2): 화면 보완의 근거 원문에 기존 소명이 빠져, 새 사실만 준 보완이 나머지 갭 근거를 다시 묻고 멈췄다(0/3)."""
        from evals.fake_be import FakeCellSure
        case = {"versions": [
            {"id": 5101, "status": "REJECTED", "gaps": [{"id": 1, "account": "A1000", "delta": -500, "rate": -0.1}],
             "reasons": [{"content": "A사 계약 이연으로 감소했다. 일시적이다. 연간 계획 영향은 없다.", "gaps": [1]}]},
            {"id": 5102, "status": "PENDING_REVIEW", "gaps": [{"id": 2, "account": "A1000", "delta": -500, "rate": -0.1}]}]}
        fake = FakeEngine()
        run_with(fake, req("REVISE_REASON", "B사 공문(SYN-1)으로 이연을 확인했어. 제출 준비해줘", document_version_id="5102"),
                 api=FakeCellSure(case))

        call = fake.calls[0]
        self.assertIn("<이전_소명>", call["question"])
        self.assertIn("A사 계약 이연", call["question"])
        guard = call["tool_guards"]["propose_reason_submission"]
        basis = [{"item": "cause", "quote": "B사 공문(SYN-1)으로 이연을 확인했어"},
                 {"item": "persistence", "quote": "일시적이다"}, {"item": "plan_impact", "quote": "연간 계획 영향은 없다"}]
        self.assertIsNone(guard({"basis": basis}))   # 지속성·계획 영향은 앞 버전 소명에서 인용

    def test_붙여_넣을_근거_문장을_줄_단위로_준다(self):
        """QA-1(12/2): 모델이 인용 어미를 다듬어('통보했어'→'통보했으며') 근거 검사에 막혔다. 원문을 문장 단위로 준다."""
        fake = FakeEngine()
        run_with(fake, req("DRAFT_REASON", "(1) A1000: 계약 이연으로 줄었어. 일시적이야.\n(2) A2000: 증설로 늘었어.",
                           document_version_id="5001"))
        question = fake.calls[0]["question"]
        self.assertIn("<근거_문장>", question)
        for line in ("S1: (1) A1000: 계약 이연으로 줄었어.", "S2: 일시적이야.", "S3: (2) A2000: 증설로 늘었어."):
            self.assertIn(line, question)

    def test_근거는_문장_번호로_받아_원문으로_바꿔_넣고_검사한다(self):
        fake = FakeEngine()
        run_with(fake, req("DRAFT_REASON", "원인은 A사 계약 이연이야. 일시적이야. 연간 계획 영향은 없어.", document_version_id="5001"))
        guard = fake.calls[0]["tool_guards"]["propose_reason_submission"]
        args = {"basis": [{"item": "cause", "quote": "S1"}, {"item": "persistence", "quote": "S2"},
                          {"item": "plan_impact", "quote": "S3"}]}
        self.assertIsNone(guard(args))
        self.assertEqual([b["quote"] for b in args["basis"]], ["원인은 A사 계약 이연이야.", "일시적이야.", "연간 계획 영향은 없어."])
        several = {"basis": [{"item": "cause", "quote": "S1, S2"}, {"item": "persistence", "quote": "S2"},
                             {"item": "plan_impact", "quote": "S3"}]}
        self.assertIsNone(guard(several))
        self.assertEqual(len(several["basis"]), 4)
        self.assertEqual(guard({"basis": [{"item": "cause", "quote": "S9"}, {"item": "persistence", "quote": "S2"},
                                          {"item": "plan_impact", "quote": "S3"}]})["error"], "BASIS_NOT_FOUND")

    def test_근거_인용은_담당자_말과_이전_소명_이전_대화에서만_인정한다(self):
        fake = FakeEngine()
        history = [("원인은 A사 계약 이연이다", "초안 …")]
        run_with(fake, req("DRAFT_REASON", "일시적이고 연간 영향 없음", document_version_id="5001"), history)
        guard = fake.calls[0]["tool_guards"]["propose_reason_submission"]
        basis = [{"item": "cause", "quote": "A사 계약 이연"}, {"item": "persistence", "quote": "일시적이고"},
                 {"item": "plan_impact", "quote": "연간 영향 없음"}]
        self.assertIsNone(guard({"basis": basis}))
        made_up = [{"item": "cause", "quote": "원재료 가격이 올랐다"}] + basis[1:]
        self.assertEqual(guard({"basis": made_up})["error"], "BASIS_NOT_FOUND")

    def test_소명_검토는_경영기획_도구로_제안만_한다(self):
        trace = proposal_trace("propose_review_decision", {"document_version_id": "5001", "decision": "REJECT"}, 12)
        fake = FakeEngine("권고: 반려", trace)
        out = run_with(fake, req("REVIEW_REASONS", "지속성 위주로 봐줘", document_version_id="5001"))

        call = fake.calls[0]
        self.assertEqual(set(call["allowed_tools"]), planner_agent.REVIEWER_TOOLS)
        self.assertEqual(call["agent_name"], planner_agent.REVIEWER_NAME)
        self.assertIn("지속성 위주로 봐줘", call["question"])
        self.assertEqual(out["agent_proposal_ids"], [12])

    def test_집계_검토는_회차로_집계_도구만_쓴다(self):
        trace = proposal_trace("propose_aggregate_decision", {"collection_cycle_id": "788", "decision": "HOLD"}, 13)
        fake = FakeEngine("권고: 보류", trace)
        out = run_with(fake, req("REVIEW_AGGREGATE", "집계 검토", collection_cycle_id="788"))
        self.assertEqual(set(fake.calls[0]["allowed_tools"]), planner_agent.AGGREGATOR_TOOLS)
        self.assertIn("788", fake.calls[0]["question"])
        self.assertEqual(out["agent_proposal_ids"], [13])

    def test_조회_대화는_읽기_도구만_쓰고_이전_대화를_맥락으로_준다(self):
        fake = FakeEngine("열린 회차는 1건입니다.")
        out = run_with(fake, req("ASK", "그 중 소명 안 한 건?", collection_cycle_id="788"),
                       [("열린 회차 알려줘", "회차 788이 열려 있습니다.")])

        call = fake.calls[0]
        self.assertEqual(set(call["allowed_tools"]), rx.ASK_TOOLS)
        self.assertFalse({t for t in call["allowed_tools"] if t.startswith("propose_")})
        self.assertIn("열린 회차 알려줘", call["question"])
        self.assertIn("회차 788이 열려 있습니다.", call["question"])
        self.assertIn("그 중 소명 안 한 건?", call["question"])
        self.assertEqual(out["agent_proposal_ids"], [])


class RejectionTest(unittest.TestCase):

    def test_필수_대상이_없으면_모델을_부르지_않고_거절한다(self):
        for kind in ("DRAFT_REASON", "REVISE_REASON", "REVIEW_REASONS", "REVIEW_AGGREGATE"):
            fake = FakeEngine()
            with self.assertRaises(rx.RunRejected, msg=kind) as e:
                run_with(fake, req(kind))
            self.assertEqual(e.exception.code, "INVALID_RUN")
            self.assertEqual(fake.calls, [], kind)

    def test_모르는_종류는_거절한다(self):
        with self.assertRaises(rx.RunRejected) as e:
            run_with(FakeEngine(), req("DELETE_EVERYTHING"))
        self.assertEqual(e.exception.code, "UNSUPPORTED_KIND")

    def test_답이_없으면_다시_시도할_수_있는_오류(self):
        with self.assertRaises(rx.AgentUnavailable):
            run_with(FakeEngine(answer=None, error="max_steps 초과"), req("ASK"))

    def test_답이_너무_길면_자른다(self):
        out = run_with(FakeEngine("가" * (rx.MAX_REPLY_CHARS + 50)), req("ASK"))
        self.assertEqual(len(out["reply_text"]), rx.MAX_REPLY_CHARS)


if __name__ == "__main__":
    unittest.main()
