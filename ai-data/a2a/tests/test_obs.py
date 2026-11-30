"""C9: 구조화 JSON 로그, trace_id 전파, /healthz·/readyz."""

import io
import json
import unittest
from contextlib import redirect_stdout

from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from cellsure_ax import obs


def app(checks=None):
    async def echo(request):
        return JSONResponse({"trace": obs.current_trace_id()})
    return obs.wrap(Starlette(routes=[Route("/echo", echo), *obs.health_routes("test-svc", checks or {})]), "test-svc")


class ObsTest(unittest.TestCase):

    def test_로그는_한_줄_JSON이고_service와_trace_id를_넣는다(self):
        buf = io.StringIO()
        with redirect_stdout(buf), obs.trace("abc123"):
            obs.log("test-svc", "event_done", count=2)
        entry = json.loads(buf.getvalue())
        self.assertEqual((entry["service"], entry["event"], entry["trace_id"], entry["count"], entry["level"]),
                         ("test-svc", "event_done", "abc123", 2, "info"))
        self.assertIn("at", entry)

    def test_요청의_X_Trace_Id를_이어받고_응답에_돌려준다(self):
        r = TestClient(app()).get("/echo", headers={"X-Trace-Id": "t-1"})
        self.assertEqual((r.json()["trace"], r.headers["x-trace-id"]), ("t-1", "t-1"))

    def test_W3C_traceparent에서_trace_id를_꺼낸다(self):
        tp = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"
        r = TestClient(app()).get("/echo", headers={"traceparent": tp})
        self.assertEqual(r.json()["trace"], "4bf92f3577b34da6a3ce929d0e0e4736")

    def test_없으면_새로_만들고_이상한_값은_버린다(self):
        r = TestClient(app()).get("/echo", headers={"X-Trace-Id": "x\ny" * 50})
        self.assertRegex(r.json()["trace"], r"^[0-9a-f]{32}$")

    def test_나가는_호출_헤더에_현재_trace_id를_싣는다(self):
        with obs.trace("zz9"):
            self.assertEqual(obs.outgoing_headers(), {"X-Trace-Id": "zz9"})
        self.assertEqual(obs.outgoing_headers(), {})

    def test_healthz는_항상_200이고_readyz는_의존성을_확인한다(self):
        c = TestClient(app({"db": lambda: None}))
        self.assertEqual(c.get("/healthz").json(), {"status": "ok", "service": "test-svc"})
        self.assertEqual(c.get("/readyz").status_code, 200)

        def broken():
            raise RuntimeError("연결 거부 비밀=sk-xxx")
        r = TestClient(app({"db": broken, "ok": lambda: None})).get("/readyz")
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.json()["checks"], {"db": "fail", "ok": "ok"})
        self.assertNotIn("sk-xxx", r.text)   # 오류 내용은 응답에 싣지 않는다

    def test_probe_경로는_trace_로그를_남기지_않는다(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            TestClient(app()).get("/healthz")
        self.assertEqual(buf.getvalue(), "")


class McpAndTcpTest(unittest.TestCase):

    def test_MCP_서버에도_healthz와_readyz가_붙는다(self):
        from mcp.server.mcpserver import MCPServer
        srv = MCPServer(name="t")
        app = obs.mcp_app(srv, "t-mcp", {"be": lambda: None})
        c = TestClient(app)
        self.assertEqual(c.get("/healthz").json()["service"], "t-mcp")
        self.assertEqual(c.get("/readyz").json()["checks"], {"be": "ok"})
        self.assertIn("x-trace-id", c.get("/healthz", headers={"X-Trace-Id": "q1"}).headers)

    def test_tcp_확인은_열린_포트만_통과한다(self):
        import socket
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        port = listener.getsockname()[1]
        obs.tcp_check(f"http://127.0.0.1:{port}/api/v1")()          # 예외 없음
        listener.close()
        with self.assertRaises(OSError):
            obs.tcp_check(f"http://127.0.0.1:{port}/api/v1", timeout=0.2)()

    def test_trace_id_검증(self):
        self.assertEqual(obs.clean_trace_id("ok-1"), "ok-1")
        self.assertIsNone(obs.clean_trace_id("나쁜 값\n"))
        self.assertIsNone(obs.clean_trace_id(None))


if __name__ == "__main__":
    unittest.main()
