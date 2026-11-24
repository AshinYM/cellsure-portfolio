"""MCP 서버 시험. 서버에 프로세스 안에서 붙고 BE 호출은 가짜로 바꾼다(BE·모델 없이)."""

import asyncio
import json
import os
import unittest
from unittest import mock

from mcp import Client

from cellsure_ax import mcp_server
from cellsure_ax.cellsure_api import ApiError


def run(coro):
    return asyncio.run(coro)


async def call(name, args, env_user="1364"):
    with mock.patch.dict(os.environ, {"CELLSURE_USER_ID": env_user} if env_user else {}, clear=False):
        if not env_user:
            os.environ.pop("CELLSURE_USER_ID", None)
        async with Client(mcp_server.server) as c:
            return await c.call_tool(name, args)


def text(result):
    return "\n".join(b.text for b in result.content if getattr(b, "text", None))


class McpServerTest(unittest.TestCase):

    def test_조회_도구는_읽기_전용이고_확정_도구는_없다(self):
        async def tools():
            async with Client(mcp_server.server) as c:
                return (await c.list_tools()).tools
        listed = {t.name: t for t in run(tools())}

        self.assertEqual(set(listed), {"list_open_submissions", "get_gaps", "get_reasons",
                                       "list_my_pending", "propose_reason_submission", "propose_review_decision"})
        for name in ("list_open_submissions", "get_gaps", "get_reasons", "list_my_pending"):
            self.assertTrue(listed[name].annotations.read_only_hint, name)
        for name in ("propose_reason_submission", "propose_review_decision"):
            propose = listed[name].annotations
            self.assertEqual((propose.read_only_hint, propose.destructive_hint), (False, False), name)
        self.assertEqual(listed["propose_review_decision"].input_schema["properties"]["decision"]["enum"],
                         ["APPROVE", "REJECT"])
        self.assertEqual(listed["get_gaps"].input_schema["required"], ["document_version_id"])

    def test_요청한_사용자로_BE를_부른다(self):
        seen = {}

        def fake(api, document_version_id):
            seen["user"], seen["version"] = api.user_id, document_version_id
            return {"gaps": []}

        with mock.patch.object(mcp_server.tools, "get_gaps", fake):
            result = run(call("get_gaps", {"document_version_id": "7"}))

        self.assertEqual(seen, {"user": "1364", "version": "7"})
        self.assertEqual(json.loads(text(result)), {"gaps": []})

    def test_BE_권한_오류는_결과로_돌려준다(self):
        def forbidden(api, document_version_id):
            raise ApiError(403, "FORBIDDEN", "접근 권한이 없습니다.")

        with mock.patch.object(mcp_server.tools, "get_gaps", forbidden):
            result = run(call("get_gaps", {"document_version_id": "9"}))

        self.assertEqual(json.loads(text(result))["error"], "FORBIDDEN")

    def test_사용자를_모르면_도구_오류다(self):
        result = run(call("list_open_submissions", {}, env_user=None))

        self.assertTrue(result.is_error)
        self.assertIn("사용자를 알 수 없습니다", text(result))


if __name__ == "__main__":
    unittest.main()
