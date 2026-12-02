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


def run_with(fake, run, history=()):
    with mock.patch.object(rx.engine, "run", fake):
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


class AnalysisQnaTest(unittest.TestCase):
    """CELL-191: 플래그를 켜면 ASK를 분석 QnA로 보낸다. 분석 코드는 가짜(_analysis_answer 대체)."""

    def ask(self, message="9월 매출 갭 원인은?", answer="분석 답", flag="1", **over):
        analysis = mock.Mock(side_effect=answer) if isinstance(answer, Exception) else mock.Mock(return_value=answer)
        fake = FakeEngine("기존 답")
        with mock.patch.dict(rx.os.environ, {rx.ANALYSIS_QNA_FLAG: flag}), \
                mock.patch.object(rx, "_analysis_answer", analysis):
            out = run_with(fake, req("ASK", message, **over), [("이전 질문", "이전 답")])
        return out, analysis, fake

    def test_플래그를_켜면_분석_QnA가_요청자_권한과_이전_대화로_답한다(self):
        out, analysis, fake = self.ask(collection_cycle_id="788")
        analysis.assert_called_once_with("9월 매출 갭 원인은?", [("이전 질문", "이전 답")], "8", "788")
        self.assertEqual(out, {"reply_text": "분석 답", "agent_proposal_ids": []})
        self.assertEqual(fake.calls, [])

    def test_플래그가_꺼져_있으면_기존_조회_대화가_답한다(self):
        out, analysis, _ = self.ask(flag="0")
        analysis.assert_not_called()
        self.assertEqual(out["reply_text"], "기존 답")

    def test_리포트_초안_요청은_플래그와_상관없이_기존_경로로_간다(self):
        out, analysis, _ = self.ask(message=f"{rx.REPORT_HEADER} 월간 | 2026-09")
        analysis.assert_not_called()
        self.assertEqual(out["reply_text"], "기존 답")

    def test_집계_권한이_없으면_403_조직_담당자는_기존_조회_대화로_넘긴다(self):
        out, _, fake = self.ask(answer=rx.ApiError(403, "FORBIDDEN", "권한 없음"))
        self.assertEqual(out["reply_text"], "기존 답")
        self.assertEqual(len(fake.calls), 1)

    def test_403이_아닌_BE_오류는_그대로_올려_워커가_처리한다(self):
        with self.assertRaises(rx.ApiError):
            self.ask(answer=rx.ApiError(500, "INTERNAL", "오류"))

    def test_분석_답도_길면_자른다(self):
        out, _, _ = self.ask(answer="가" * (rx.MAX_REPLY_CHARS + 50))
        self.assertEqual(len(out["reply_text"]), rx.MAX_REPLY_CHARS)


if __name__ == "__main__":
    unittest.main()
