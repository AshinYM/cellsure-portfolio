"""15장: BE 서비스 대리 인증(CELL-198)으로 부르는 클라이언트. BE 없이 보낸 헤더만 본다."""

import io
import json
import os
import unittest
from unittest import mock

from cellsure_ax import mcp_server
from cellsure_ax.cellsure_api import ApiError, CellSureApi


class FakeOpener:
    def __init__(self):
        self.sent = []

    def open(self, request, timeout=None):
        self.sent.append(request)
        return io.BytesIO(json.dumps({"data": {"ok": True}}).encode())


def client(**kw):
    api = CellSureApi("1364", base_url="http://be/api/v1", **kw)
    api._opener = FakeOpener()
    return api


class ServiceDelegationClientTest(unittest.TestCase):

    def test_서비스_키가_있으면_키와_대리_사용자를_보내고_개발용_헤더는_보내지_않는다(self):
        api = client(service_key="svc-key")
        api.get("/me")

        headers = {k.lower(): v for k, v in api._opener.sent[0].header_items()}
        self.assertEqual((headers["x-service-key"], headers["x-on-behalf-of"]), ("svc-key", "1364"))
        self.assertNotIn("x-user-id", headers)

    def test_환경변수로도_켜진다(self):
        with mock.patch.dict(os.environ, {"CELLSURE_SERVICE_KEY": "env-key"}):
            api = client()
        api.get("/me")
        self.assertEqual(dict(api._opener.sent[0].header_items())["X-service-key"], "env-key")

    def test_서비스_계정은_쓰기를_보내기_전에_막는다(self):
        api = client(service_key="svc-key")
        with self.assertRaises(ApiError) as e:
            api.post("/versions/1/reasons", {})
        self.assertEqual((e.exception.status, e.exception.code), (403, "SERVICE_READ_ONLY"))
        self.assertEqual(api._opener.sent, [])

    def test_키가_없으면_개발용_헤더다(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("CELLSURE_SERVICE_KEY", None)
            api = client()
        api.get("/me")
        self.assertEqual(dict(api._opener.sent[0].header_items())["X-user-id"], "1364")

    def test_사내_모드는_서비스_키_없이_시작하지_않는다(self):
        env = {"AX_MCP_LOOKUP_USER_ID": "9000", "AX_MCP_ISSUER": "https://sso", "AX_MCP_AUDIENCE": "https://mcp",
               "AX_MCP_JWKS_URL": "https://sso/jwks"}
        with mock.patch.dict(os.environ, env, clear=True):
            with self.assertRaises(SystemExit) as e:
                mcp_server.configure("oidc")
        self.assertIn("CELLSURE_SERVICE_KEY", str(e.exception))
        self.assertIsNone(mcp_server.AUTH)


if __name__ == "__main__":
    unittest.main()
