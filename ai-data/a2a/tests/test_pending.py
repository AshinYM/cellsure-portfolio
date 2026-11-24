"""사람 확인 대기(HITL) 시험. 임시 SQLite 파일과 가짜 BE로 돈다."""

import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from mcp import Client

from cellsure_ax import mcp_server, pending
from cellsure_ax.cellsure_api import ApiError

PROPOSAL = {"document_version_id": "1499", "gap_cell_ids": ["1242"], "content": "2월 외주비 계약 해지로 감소했습니다."}


class PendingTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        patcher = mock.patch.object(pending, "DB_PATH", Path(self.tmp.name) / "p.sqlite")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def propose(self):
        return pending.propose("SUBMIT_REASON", "1364", "dept-agent", "요약", PROPOSAL)

    def test_제안은_확인_대기로_쌓이고_BE를_부르지_않는다(self):
        executor = mock.Mock()
        with mock.patch.dict(pending.EXECUTORS, {"SUBMIT_REASON": executor}):
            action = self.propose()

        self.assertEqual(action["status"], "PENDING")
        executor.assert_not_called()
        self.assertEqual([a["pending_id"] for a in pending.list_for("1364")], [action["pending_id"]])

    def test_본인이_고쳐서_확정하면_고친_내용으로_실행하고_둘_다_남긴다(self):
        executor = mock.Mock(return_value={"review_event_id": 9})
        action = self.propose()

        with mock.patch.dict(pending.EXECUTORS, {"SUBMIT_REASON": executor}):
            done = pending.confirm(action["pending_id"], "1364", edited_content="고친 본문입니다.")

        api, final = executor.call_args.args
        self.assertEqual((api.user_id, final["content"]), ("1364", "고친 본문입니다."))
        self.assertEqual(done["status"], "CONFIRMED")
        self.assertEqual(done["payload"]["content"], PROPOSAL["content"])     # Agent 원안
        self.assertEqual(done["final_payload"]["content"], "고친 본문입니다.")  # 사람이 확정한 내용
        self.assertEqual((done["decided_by"], done["result"]), ("1364", {"review_event_id": 9}))

    def test_다른_사람은_확정할_수_없고_두_번_확정할_수도_없다(self):
        action = self.propose()
        with self.assertRaises(PermissionError):
            pending.confirm(action["pending_id"], "1363")

        pending.discard(action["pending_id"], "1364")
        with self.assertRaises(ValueError):
            pending.confirm(action["pending_id"], "1364")

    def test_BE가_거절하면_FAILED로_오류를_남긴다(self):
        action = self.propose()
        failing = mock.Mock(side_effect=ApiError(409, "CONFLICT", "검토 대기 중인 버전에만 소명을 쓸 수 있습니다."))

        with mock.patch.dict(pending.EXECUTORS, {"SUBMIT_REASON": failing}):
            done = pending.confirm(action["pending_id"], "1364")

        self.assertEqual((done["status"], done["result"]["error"]), ("FAILED", "CONFLICT"))

    def test_MCP_제안_도구는_확인_대기만_만든다(self):
        async def call():
            with mock.patch.dict(os.environ, {"CELLSURE_USER_ID": "1364"}), \
                    mock.patch.object(mcp_server, "_check_reason_proposal", return_value=None):
                async with Client(mcp_server.server) as c:
                    return await c.call_tool("propose_reason_submission", PROPOSAL)

        result = asyncio.run(call())
        body = json.loads("\n".join(b.text for b in result.content if getattr(b, "text", None)))

        self.assertEqual(body["status"], "PENDING")
        self.assertEqual(pending.get(body["pending_id"])["owner_user_id"], "1364")


if __name__ == "__main__":
    unittest.main()
