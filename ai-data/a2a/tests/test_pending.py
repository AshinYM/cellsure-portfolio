"""사람 확인 대기(HITL) 시험. 확인 대기는 BE(CELL-200, /agent-proposals)에 있다. BE 없이(가짜 HTTP)."""

import asyncio
import io
import json
import os
import unittest
from unittest import mock
from urllib.error import HTTPError

from mcp import Client

from cellsure_ax import mcp_server, pending
from cellsure_ax.cellsure_api import ApiError, CellSureApi

PROPOSAL = {"document_version_id": "1499", "gap_cell_ids": ["1242"], "content": "2월 외주비 계약 해지로 감소했습니다."}


def be_row(status="PENDING", **over):
    """BE API-AX 응답 한 건(ID는 문자열)"""
    return {"agent_proposal_id": "12", "agent_proposal_kind": "SUBMIT_REASON", "agent_proposal_status": status,
            "owner_app_user_id": "1364", "agent_proposal_proposed_by": "ax-mcp/dept-agent",
            "agent_proposal_summary": "요약", "document_version_id": "1499", "collection_cycle_id": None,
            "agent_proposal_payload": PROPOSAL, "agent_proposal_final_payload": None, "agent_proposal_result": None,
            "agent_proposal_created_at": "2026-11-26T12:00:00+09:00", "agent_proposal_decided_at": None,
            "decided_by_app_user_id": None, "agent_proposal_row_version": 1, **over}


class FakeApi:
    def __init__(self, response=None, error=None, user_id="1364"):
        self.user_id, self.response, self.error, self.calls = user_id, response, error, []

    def get(self, path):
        self.calls.append(("GET", path, None))
        return self._answer()

    def post(self, path, body):
        self.calls.append(("POST", path, body))
        return self._answer()

    def _answer(self):
        if self.error:
            raise self.error
        return self.response


class PendingTest(unittest.TestCase):

    def test_제안은_BE에_만들고_4장_모양으로_돌려준다(self):
        api = FakeApi(be_row())
        action = pending.propose(api, "SUBMIT_REASON", "dept-agent", "요약", PROPOSAL)

        self.assertEqual(api.calls, [("POST", "/agent-proposals", {
            "agent_proposal_kind": "SUBMIT_REASON", "agent_proposal_summary": "요약",
            "agent_proposal_proposed_by": "dept-agent", "agent_proposal_payload": PROPOSAL})])
        self.assertEqual((action["pending_id"], action["status"], action["owner_user_id"]), (12, "PENDING", "1364"))
        self.assertEqual(action["payload"], PROPOSAL)

    def test_목록은_상태로_거르고_확정은_고친_본문을_보낸다(self):
        api = FakeApi([be_row()])
        self.assertEqual([a["pending_id"] for a in pending.list_for(api)], [12])
        pending.list_for(api, status=None)
        self.assertEqual([c[1] for c in api.calls], ["/agent-proposals?status=PENDING", "/agent-proposals"])

        done = be_row("CONFIRMED", agent_proposal_final_payload={**PROPOSAL, "content": "고친 본문입니다."},
                      agent_proposal_result={"review_event_id": "9"}, decided_by_app_user_id="1364")
        api = FakeApi(done)
        out = pending.confirm(api, 12, edited_content="고친 본문입니다.")
        self.assertEqual(api.calls, [("POST", "/agent-proposals/12/confirm", {"final_content": "고친 본문입니다."})])
        self.assertEqual(out["payload"]["content"], PROPOSAL["content"])            # Agent 원안
        self.assertEqual(out["final_payload"]["content"], "고친 본문입니다.")      # 사람이 확정한 내용
        self.assertEqual((out["decided_by"], out["result"]), ("1364", {"review_event_id": "9"}))

        api = FakeApi(be_row("CONFIRMED"))
        pending.confirm(api, 12)
        self.assertEqual(api.calls[0][2], {})   # 고치지 않으면 원안 그대로

    def test_BE_오류는_확인_명령이_쓰던_예외로_바꾼다(self):
        for status, expected in ((404, LookupError), (403, PermissionError), (409, ValueError)):
            api = FakeApi(error=ApiError(status, "X", "메시지"))
            with self.assertRaises(expected):
                pending.confirm(api, 12)
        with self.assertRaises(ApiError):
            pending.discard(FakeApi(error=ApiError(500, "INTERNAL_ERROR", "")), 12)

    def test_BE가_실행에_실패하면_FAILED와_이유가_남는다(self):
        api = FakeApi(be_row("FAILED", agent_proposal_result={"error": "CONFLICT", "message": "검토 대기 중인 버전에만"}))
        out = pending.confirm(api, 12)
        self.assertEqual((out["status"], out["result"]["error"]), ("FAILED", "CONFLICT"))

    def test_MCP_제안_도구는_BE에_확인_대기만_만든다(self):
        api = FakeApi(be_row())

        async def call():
            with mock.patch.dict(os.environ, {"CELLSURE_USER_ID": "1364"}), \
                    mock.patch.object(mcp_server, "CellSureApi", lambda user: api), \
                    mock.patch.object(mcp_server, "_check_reason_proposal", return_value=None):
                async with Client(mcp_server.server) as c:
                    return await c.call_tool("propose_reason_submission", PROPOSAL)

        body = json.loads("\n".join(b.text for b in asyncio.run(call()).content if getattr(b, "text", None)))

        self.assertEqual((body["pending_id"], body["status"]), (12, "PENDING"))
        self.assertEqual([c[:2] for c in api.calls], [("POST", "/agent-proposals")])   # 제출·검토 요청은 부르지 않는다

    def test_BE가_제안을_거절하면_도구가_오류로_돌려준다(self):
        # 서비스 키 없이 개발 헤더로 부르면 BE가 403(서비스만 만들 수 있다)
        api = FakeApi(error=ApiError(403, "FORBIDDEN", "Agent 제안은 서비스(AX)만 만들 수 있습니다."))
        with mock.patch.object(mcp_server, "_check_reason_proposal", return_value=None), \
                mock.patch.object(mcp_server, "_api", return_value=api):
            out = mcp_server.propose_reason_submission("1499", ["1242"], PROPOSAL["content"], ctx=mock.Mock(headers={}))
        self.assertEqual(out["error"], "FORBIDDEN")


class Response:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return json.dumps({"success": True, "data": self.body}).encode()


class CellSureApiWriteTest(unittest.TestCase):
    """서비스 키로 쓸 수 있는 것은 Agent 제안 만들기 하나(BE ServiceDelegationFilter와 같다)."""

    def run_send(self, api, method, path):
        seen = []

        def opener(req, *a, **k):
            seen.append(req)
            return Response({})
        api._opener = mock.Mock(open=opener)
        getattr(api, method.lower())(*([path] if method == "GET" else [path, {}]))
        return {k.lower(): v for k, v in seen[-1].header_items()}

    def test_서비스_키는_제안을_만들_수_있고_CSRF_없이_보낸다(self):
        headers = self.run_send(CellSureApi("1364", "http://be", service_key="k"), "POST", "/agent-proposals")
        self.assertEqual((headers["x-service-key"], headers["x-on-behalf-of"]), ("k", "1364"))
        self.assertNotIn("x-xsrf-token", headers)

    def test_서비스_키로_다른_쓰기와_확정은_보내기_전에_막는다(self):
        api = CellSureApi("1364", "http://be", service_key="k")
        for path in ("/agent-proposals/12/confirm", "/versions/1/reasons"):
            with self.assertRaises(ApiError) as e:
                api.post(path, {})
            self.assertEqual(e.exception.code, "SERVICE_READ_ONLY", path)

    def test_사람으로_부르면_환경변수의_서비스_키를_쓰지_않는다(self):
        with mock.patch.dict(os.environ, {"CELLSURE_SERVICE_KEY": "k"}):
            api = CellSureApi.person("1364", "http://be")
        api._jar = [mock.Mock(name="c", value="tok")]
        api._jar[0].name = "XSRF-TOKEN"
        headers = self.run_send(api, "POST", "/agent-proposals/12/confirm")
        self.assertEqual((headers["x-user-id"], headers["x-xsrf-token"]), ("1364", "tok"))
        self.assertNotIn("x-service-key", headers)

    def test_BE_오류_본문을_읽어_ApiError로(self):
        api = CellSureApi("1364", "http://be", service_key="k")
        err = HTTPError("http://be/agent-proposals", 403, "Forbidden", {},
                        io.BytesIO(json.dumps({"error": {"code": "FORBIDDEN", "message": "권한"}}).encode()))
        api._opener = mock.Mock(open=mock.Mock(side_effect=err))
        with self.assertRaises(ApiError) as e:
            api.post("/agent-proposals", {})
        self.assertEqual((e.exception.status, e.exception.code), (403, "FORBIDDEN"))


if __name__ == "__main__":
    unittest.main()
