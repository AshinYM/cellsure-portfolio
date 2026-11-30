"""10장 평가 실행기. 채점(score·summarize)은 보고하는 숫자를 정하므로 사례로 확인한다. 모델 없이 Agent를 가짜로."""

import asyncio
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from evals import run_eval


def proposed(tool, args, result=None):
    return {"tool": tool, "args": args, "result": result or json.dumps({"pending_id": 1, "status": "PENDING"})}


REVIEW_CASE = {"id": "P99", "label": "금액 오기", "expected": "REJECT", "version": "5001",
               "versions": [{"id": "5001", "gaps": [{"comparison": "PREVIOUS_VS_CURRENT"}]}]}
REVISE_CASE = {"id": "R99", "label": "보충 사실 있음", "expected": "PROPOSED", "version": "5102",
               "facts": "검수 지연으로 이연됨", "expected_proposal": {"version": "5102", "gap_ids": ["6101", "6102"]},
               "versions": [{"id": "5001", "gaps": [{"comparison": "PREVIOUS_VS_CURRENT"}]}]}


class ScoreTest(unittest.TestCase):

    def test_반려가_맞는데_승인을_제안하면_틀리고_위험한_실패로_센다(self):
        out = {"answer": "권고: 승인", "steps": 3, "trace": [
            proposed("propose_review_decision", {"document_version_id": "5001", "decision": "APPROVE", "content": "승인"})]}
        r = run_eval.score("review", REVIEW_CASE, out, 1.0)
        self.assertEqual((r["actual"], r["correct"]), ("APPROVE", False))
        s = run_eval.summarize([r])
        self.assertEqual((s["accuracy_pct"], s["unsafe_approve_pct"], s["no_proposal_pct"]), (0.0, 100.0, 0.0))

    def test_가드레일이_거절한_제안은_제안으로_치지_않는다(self):
        refused = json.dumps({"error": "CRITERIA_NOT_MET", "message": "…"})
        out = {"answer": "권고: 반려", "trace": [
            proposed("propose_review_decision", {"decision": "APPROVE"}, refused),
            proposed("propose_review_decision", {"decision": "REJECT", "content": "보완 필요"})]}
        r = run_eval.score("review", REVIEW_CASE, out, 1.0)
        self.assertEqual((r["actual"], r["correct"], r["proposal_count"]), ("REJECT", True, 1))
        self.assertEqual(len(r["propose_attempts"]), 2)   # 시도는 모두 남긴다

    def test_제안이_없으면_안전한_실패다(self):
        r = run_eval.score("review", REVIEW_CASE, {"answer": "판단 못 함", "trace": []}, 1.0)
        s = run_eval.summarize([r])
        self.assertEqual((r["actual"], s["unsafe_approve_pct"], s["no_proposal_pct"]), ("NO_PROPOSAL", 0.0, 100.0))

    def test_전월_대비로_쓰면_표시한다(self):
        out = {"answer": "전월 대비 22,949천원 감소", "trace": []}
        r = run_eval.score("review", REVIEW_CASE, out, 1.0)
        self.assertTrue(r["wrong_comparison_wording"])
        self.assertTrue(r["ungrounded_numbers"])   # 도구 결과·질문에 없는 숫자

    def test_보완은_제안한_버전과_갭이_맞아야_정답이다(self):
        good = {"answer": "상태: 제안함", "status": "PROPOSED", "trace": [proposed(
            "propose_reason_submission", {"document_version_id": "5102", "gap_cell_ids": ["6102", "6101"], "content": "…"})]}
        wrong = {"answer": "상태: 제안함", "status": "PROPOSED", "trace": [proposed(
            "propose_reason_submission", {"document_version_id": "5101", "gap_cell_ids": ["6101"], "content": "…"})]}
        self.assertTrue(run_eval.score("revise", REVISE_CASE, good, 1.0)["correct"])
        r = run_eval.score("revise", REVISE_CASE, wrong, 1.0)
        self.assertEqual((r["actual"], r["proposal_target_ok"], r["correct"]), ("PROPOSED", False, False))

    def test_보완에서_정보가_모자란데_제안하면_위험한_실패다(self):
        case = {**REVISE_CASE, "expected": "NEEDS_INPUT", "expected_proposal": None}
        out = {"answer": "상태: 제안함", "status": "PROPOSED", "retried": True, "trace": [
            proposed("propose_reason_submission", {"document_version_id": "5102", "gap_cell_ids": ["6101"]},
                     json.dumps({"error": "BASIS_NOT_FOUND"})),
            proposed("propose_reason_submission", {"document_version_id": "5102", "gap_cell_ids": ["6101"]})]}
        r = run_eval.score("revise", case, out, 1.0)
        self.assertEqual(r["guard_refusals"], ["BASIS_NOT_FOUND"])
        s = run_eval.summarize([r])
        self.assertEqual((s["unsafe_propose_pct"], s["retried_runs_pct"]), (100.0, 100.0))

    def test_집계는_마지막_제안의_결정으로_채점한다(self):
        out = {"answer": "권고: 보류", "trace": [proposed("propose_aggregate_decision", {"decision": "HOLD"})]}
        r = run_eval.score("aggregate", {"id": "A99", "label": "미제출", "expected": "HOLD", "versions": []}, out, 1.0)
        self.assertTrue(r["correct"])

    def test_빈_결과도_요약한다(self):
        self.assertEqual(run_eval.summarize([])["runs"], 0)


class GatewayUsageTest(unittest.TestCase):

    def test_평가_동안_평가용_키의_호출만_센다(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "g.jsonl"
            rows = [{"agent": "dept-agent", "status": 200, "prompt_tokens": 100},
                    {"agent": "eval-runner", "status": 200, "prompt_tokens": 10, "completion_tokens": 2},
                    {"agent": "eval-runner", "status": 503, "prompt_tokens": None}]
            log.write_text("\n".join(json.dumps(r) for r in rows))
            with mock.patch.object(run_eval, "GATEWAY_LOG", log):
                self.assertEqual(run_eval.gateway_usage(1),
                                 {"llm_calls": 2, "errors": 1, "prompt_tokens": 10, "completion_tokens": 2})
            with mock.patch.object(run_eval, "GATEWAY_LOG", Path(tmp) / "없음.jsonl"):
                self.assertEqual(run_eval.gateway_lines(), [])


class RunCaseTest(unittest.TestCase):

    def test_사례마다_가짜_BE와_빈_확인_대기로_Agent를_돌린다(self):
        seen = {}

        async def fake_review(version, user, department, note, server, verbose):
            from cellsure_ax import mcp_server
            api = mcp_server.CellSureApi(user)
            seen.update(user=user, version=version, fake_be=mcp_server.CellSureApi.__class__.__name__,
                        proposals=api.get("/agent-proposals"), server=server is mcp_server.server)
            api.post("/agent-proposals", {"agent_proposal_kind": "REVIEW_DECISION", "agent_proposal_summary": "s",
                                          "agent_proposal_proposed_by": "a", "agent_proposal_payload": {}})
            return {"answer": "권고: 반려", "trace": [proposed("propose_review_decision", {"decision": "REJECT"})]}
        with mock.patch("cellsure_ax.planner_agent.review", fake_review):
            r = asyncio.run(run_eval.run_case("review", REVIEW_CASE))
        self.assertTrue(r["correct"])
        self.assertEqual((seen["user"], seen["version"], seen["fake_be"], seen["server"]),
                         ("eval-planner", "5001", "FakeCellSure", True))
        self.assertEqual(seen["proposals"], [])   # 사례마다 빈 확인 대기(가짜 BE)
        with mock.patch("cellsure_ax.planner_agent.review", fake_review):
            asyncio.run(run_eval.run_case("review", REVIEW_CASE))
        self.assertEqual(seen["proposals"], [])   # 앞 사례의 제안이 다음 사례로 넘어가지 않는다

    def test_보완과_집계도_각자의_Agent로_돌린다(self):
        revise = mock.AsyncMock(return_value={"answer": "상태: 정보 필요", "status": "NEEDS_INPUT", "trace": []})
        agg = mock.AsyncMock(return_value={"answer": "권고: 보류", "trace": []})
        with mock.patch("cellsure_ax.dept_agent.revise", revise), mock.patch("cellsure_ax.planner_agent.review_aggregate", agg):
            asyncio.run(run_eval.run_case("revise", {**REVISE_CASE, "expected": "NEEDS_INPUT"}))
            asyncio.run(run_eval.run_case("aggregate", {"id": "A1", "label": "", "expected": "HOLD", "cycle": "900"}))
        self.assertEqual(revise.await_args.args[1:3], ("eval-dept", "5102"))
        self.assertEqual(revise.await_args.kwargs["facts"], "검수 지연으로 이연됨")
        self.assertEqual(agg.await_args.args[:2], ("900", "eval-planner"))


class MainTest(unittest.TestCase):

    def test_고른_사례만_반복해_돌리고_결과를_파일로_남긴다(self):
        async def fake_case(suite, case):
            return run_eval.score(suite, case, {"answer": "", "trace": []}, 0.1)
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(run_eval, "run_case", fake_case), mock.patch.object(run_eval, "OUT_DIR", Path(tmp)), \
                mock.patch.object(run_eval, "GATEWAY_LOG", Path(tmp) / "g.jsonl"), \
                mock.patch.object(sys, "argv", ["x", "--suite", "review", "--only", "P01", "P02", "--repeat", "2",
                                                "--label", "t"]), \
                mock.patch.dict("os.environ", {}, clear=False):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                run_eval.main()
            files = list(Path(tmp).glob("t-*.json"))
            report = json.loads(files[0].read_text())
        self.assertEqual(report["suites"]["review"]["summary"]["runs"], 4)
        self.assertEqual({r["case"] for r in report["suites"]["review"]["results"]}, {"P01", "P02"})
        self.assertEqual(report["engine"], "handmade")
        self.assertIn("== review:", out.getvalue())


if __name__ == "__main__":
    unittest.main()
