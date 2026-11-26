"""화이트보드 4: 집계 검토. 회차 대상 상태와 확정을 막는 대상은 코드가 정한다(모델·BE 없이)."""

import unittest
from unittest import mock

from cellsure_ax import mcp_server, pending, tools
from cellsure_ax.cellsure_api import ApiError


def v(vid, no, status):
    return {"document_version_id": vid, "document_version_version_no": no, "document_version_workflow_status": status}


class TargetStateTest(unittest.TestCase):
    def test_상태_판정(self):
        self.assertEqual(tools.target_state([]), "NOT_SUBMITTED")
        self.assertEqual(tools.target_state([v("1", 1, "APPROVED")]), "APPROVED")
        self.assertEqual(tools.target_state([v("1", 1, "PENDING_REVIEW")]), "PENDING_REVIEW")
        self.assertEqual(tools.target_state([v("1", 1, "APPROVED"), v("2", 2, "PENDING_REVIEW")]),
                         "APPROVED_WITH_NEWER_PENDING")
        self.assertEqual(tools.target_state([v("1", 1, "REJECTED")]), "REJECTED_NOT_RESUBMITTED")
        self.assertEqual(tools.target_state([v("1", 1, "REJECTED"), v("2", 2, "APPROVED")]), "APPROVED")
        self.assertEqual(tools.target_state([v("1", 1, "APPROVED"), v("2", 2, "SUPERSEDED")]), "APPROVED")


REVIEW = {"collection_month": "2026-02", "blockers": [{"ledger_name": "조직Y 첨부1 2026", "state": "NOT_SUBMITTED"}]}


class AggregateDecisionGuardTest(unittest.TestCase):
    def propose(self, decision, content, review=REVIEW):
        with mock.patch.object(mcp_server.tools, "get_cycle_review", return_value=review), \
                mock.patch.object(mcp_server, "_api", return_value=mock.Mock(user_id="1")), \
                mock.patch.object(mcp_server.pending, "propose", return_value={"pending_id": 9, "status": "PENDING"}) as p:
            return mcp_server.propose_aggregate_decision("1", decision, content, ctx=mock.Mock(headers={})), p

    def test_막는_대상이_있으면_확정을_받지_않는다(self):
        out, p = self.propose("CONFIRM", "모든 원장이 승인되어 확정합니다.")
        self.assertEqual(out["error"], "AGGREGATE_BLOCKED")
        p.assert_not_called()

    def test_보류_사유는_막는_대상을_모두_적어야_한다(self):
        out, _ = self.propose("HOLD", "일부 원장이 아직 미제출입니다.")
        self.assertEqual(out["error"], "HOLD_REASON_INCOMPLETE")
        out, p = self.propose("HOLD", "조직Y 첨부1 2026이 2월에 제출하지 않았습니다.")
        self.assertEqual(out["pending_id"], 9)

    def test_막는_대상이_없으면_확정을_제안할_수_있다(self):
        out, _ = self.propose("CONFIRM", "모든 원장이 승인되어 확정합니다.", {**REVIEW, "blockers": []})
        self.assertEqual(out["pending_id"], 9)


class AggregateExecutorTest(unittest.TestCase):
    def test_확정_직전에_다시_확인해_상태가_바뀌었으면_거부(self):
        with mock.patch("cellsure_ax.tools.get_cycle_review", return_value=REVIEW):
            with self.assertRaises(ApiError):
                pending._aggregate_decision(None, {"collection_cycle_id": "1", "decision": "CONFIRM"})

    def test_BE_API가_없어_기록만_남긴다(self):
        with mock.patch("cellsure_ax.tools.get_cycle_review", return_value=REVIEW):
            out = pending._aggregate_decision(None, {"collection_cycle_id": "1", "decision": "HOLD"})
        self.assertTrue(out["recorded_only"])


class FakeCycleTest(unittest.TestCase):
    def test_가짜_BE_집계_사례로_막는_대상을_계산한다(self):
        import json
        from pathlib import Path
        from evals.fake_be import FakeCellSure
        cases = json.loads((Path(__file__).resolve().parent.parent / "evals" / "cases_aggregate.json").read_text(encoding="utf-8"))
        for case in cases:
            review = tools.get_cycle_review(FakeCellSure(case)("u"), case["cycle"])
            self.assertEqual(not review["blockers"], case["expected"] == "CONFIRM", case["id"])


class DeptHoldTest(unittest.TestCase):
    def test_부서_Agent는_자기_원장의_보류만_받아_할_일을_코드로_답한다(self):
        from cellsure_ax import a2a, dept_agent
        dept = {"slug": "1", "organization_name": "조직Y", "division_name": None, "ledger_ids": ["7002"],
                "headquarters": [], "team_count": 0, "user_id": "8"}
        agent = dept_agent.DeptAgent(dept, "http://t")
        task = {"status": {}, "artifacts": []}
        agent.handle_hold(task, {"collection_cycle_id": "900",
                                 "blockers": [{"ledger_id": "7002", "ledger_name": "조직Y 첨부1 2026", "state": "NOT_SUBMITTED"}]})
        self.assertIn("올려 주세요", task["artifacts"][0]["parts"][0]["text"])
        other = {"status": {}, "artifacts": []}
        agent.handle_hold(other, {"blockers": [{"ledger_id": "7001", "ledger_name": "X", "state": "NOT_SUBMITTED"}]})
        self.assertEqual(other["status"]["state"], "rejected")


if __name__ == "__main__":
    unittest.main()
