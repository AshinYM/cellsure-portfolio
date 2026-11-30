"""13장 사내 MCP 시험. 가짜 사내 IdP 키로 JWT를 서명하고, MCP 서버를 실제 HTTP로 띄워 끝까지 확인한다.
BE는 부르지 않는다(사용자 목록·조회 도구는 가짜)."""

import asyncio
import json
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import httpx2
import jwt
import uvicorn
from cryptography.hazmat.primitives.asymmetric import rsa
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from cellsure_ax import intranet_auth, mcp_server
from cellsure_ax import audit_sink

_audit_tmp = tempfile.TemporaryDirectory()


def setUpModule():
    # 감사 기록이 개발자의 var/audit.db에 쌓이지 않게 임시 저장소를 쓴다
    audit_sink._store = audit_sink.AuditStore(Path(_audit_tmp.name) / "audit.db")


def tearDownModule():
    audit_sink._store = None
    _audit_tmp.cleanup()

ISSUER = "https://sso.intra.example/realms/corp"
USERS = [
    {"app_user_id": 1364, "app_user_email": "dept.a@corp.example", "app_user_active": True},
    {"app_user_id": 1361, "app_user_email": "planner@corp.example", "app_user_active": True},
    {"app_user_id": 1999, "app_user_email": "left@corp.example", "app_user_active": False},
]


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def new_key(kid):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    return key, {**jwk, "kid": kid, "use": "sig", "alg": "RS256"}


class FakeApi:
    def __init__(self, user_id):
        self.user_id = str(user_id)

    def get(self, path):
        assert path == "/users"
        # BE 실제 모양(IdentityResponse): 사용자와 배정이 함께 온다
        return [{"user": u, "memberships": []} for u in USERS]


class IntranetMcpTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.key, jwk = new_key("k1")
        cls.other_key, _ = new_key("k1")      # 같은 kid, 다른 키(위조)
        cls.port = free_port()
        cls.url = f"http://127.0.0.1:{cls.port}/mcp"
        cfg = intranet_auth.OidcConfig(issuer=ISSUER, audience=cls.url, jwks={"keys": [jwk]})
        cls.lookups = []
        directory = intranet_auth.UserDirectory("9000", api_factory=lambda uid: cls.lookups.append(uid) or FakeApi(uid))
        cls.auth = intranet_auth.IntranetAuth(cfg, directory)

        cls.tmp = tempfile.TemporaryDirectory()
        cls.audit_path = Path(cls.tmp.name) / "audit.jsonl"
        cls.patches = [
            mock.patch.object(intranet_auth, "AUDIT_PATH", cls.audit_path),
            mock.patch.object(mcp_server, "AUTH", cls.auth),
            mock.patch.object(mcp_server, "AUDIT", True),
            # 조회 도구 대신: 누구 권한으로 불렸는지만 돌려준다
            mock.patch.object(mcp_server.tools, "list_open_submissions", lambda api: [{"called_as": api.user_id}]),
        ]
        for p in cls.patches:
            p.start()
        cls.saved = (mcp_server.server.settings.auth, mcp_server.server._token_verifier)
        intranet_auth.enable(mcp_server.server, cls.auth)

        app = mcp_server.server.streamable_http_app()
        cls.uv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=cls.port, log_level="warning"))
        cls.thread = threading.Thread(target=cls.uv.run, daemon=True)
        cls.thread.start()
        while not cls.uv.started:
            time.sleep(0.02)

    @classmethod
    def tearDownClass(cls):
        cls.uv.should_exit = True
        cls.thread.join(5)
        mcp_server.server.settings.auth, mcp_server.server._token_verifier = cls.saved
        for p in reversed(cls.patches):
            p.stop()
        cls.tmp.cleanup()

    def token(self, email="dept.a@corp.example", key=None, **over):
        claims = {"iss": ISSUER, "aud": self.url, "sub": "emp-001", "azp": "corp-ai-assistant",
                  "scope": "openid cellsure.mcp", "email": email, "exp": int(time.time()) + 300, **over}
        return jwt.encode({k: v for k, v in claims.items() if v is not None}, key or self.key,
                          algorithm="RS256", headers={"kid": "k1"})

    def call(self, token, extra_headers=None):
        async def go():
            headers = {"Authorization": f"Bearer {token}", **(extra_headers or {})}
            async with httpx2.AsyncClient(headers=headers) as http:
                async with Client(streamable_http_client(self.url, http_client=http)) as c:
                    return await c.call_tool("list_open_submissions", {})
        return asyncio.run(go())

    def raw(self, token=None):
        headers = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        body = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}}
        return httpx2.post(self.url, json=body, headers=headers)

    # ---- 입구 ----------------------------------------------------------------
    def test_토큰이_없으면_401이고_보호_자원_메타데이터_위치를_알려준다(self):
        r = self.raw()
        self.assertEqual(r.status_code, 401)
        self.assertIn("resource_metadata=", r.headers["www-authenticate"])

        meta = httpx2.get(f"http://127.0.0.1:{self.port}/.well-known/oauth-protected-resource/mcp").json()
        self.assertEqual(meta["authorization_servers"], [ISSUER])
        self.assertIn("cellsure.mcp", meta["scopes_supported"])

    def test_서명_대상_발급자_만료가_틀린_토큰은_401(self):
        bad = {
            "위조 서명": self.token(key=self.other_key),
            "다른 대상": self.token(aud="https://other.intra.example/mcp"),
            "다른 발급자": self.token(iss="https://evil.example"),
            "만료": self.token(exp=int(time.time()) - 120),
            "sub 없음": self.token(sub=None),
        }
        for name, t in bad.items():
            self.assertEqual(self.raw(t).status_code, 401, name)

    def test_scope가_없으면_403(self):
        r = self.raw(self.token(scope="openid"))
        self.assertEqual(r.status_code, 403)
        self.assertIn("insufficient_scope", r.headers["www-authenticate"])

    # ---- 사용자 --------------------------------------------------------------
    def test_토큰의_사람으로_불리고_헤더의_사용자는_무시한다(self):
        result = self.call(self.token(), {"X-CellSure-User": "1361", "X-CellSure-Agent": "planner-agent"})

        self.assertFalse(result.is_error)
        self.assertIn('"called_as": "1364"', result.content[0].text)   # 헤더의 1361(경영기획)이 아니다

    def test_대소문자가_달라도_같은_이메일이다(self):
        result = self.call(self.token(email="Dept.A@Corp.Example"))
        self.assertIn('"called_as": "1364"', result.content[0].text)

    def test_비활성_사용자와_모르는_사람은_도구를_쓸_수_없다(self):
        for email in ("left@corp.example", "stranger@corp.example", None):
            result = self.call(self.token(email=email))
            self.assertTrue(result.is_error, email)
            self.assertIn("활성 사용자가 아닙니다", result.content[0].text)

    # ---- 감사 기록 -----------------------------------------------------------
    def test_감사_기록에는_누가_무엇을_불렀는지만_남는다(self):
        self.audit_path.write_text("")
        self.call(self.token())
        self.call(self.token(email="left@corp.example"))

        rows = [json.loads(line) for line in self.audit_path.read_text().splitlines()]
        self.assertEqual([(r["user_id"], r["client"], r["tool"], r["outcome"]) for r in rows], [
            ("1364", "client:corp-ai-assistant", "list_open_submissions", "ok"),
            (None, "client:corp-ai-assistant", "list_open_submissions", "REFUSED"),
        ])
        text = self.audit_path.read_text()
        self.assertNotIn("corp.example", text)      # 이메일(개인정보)·토큰은 남기지 않는다
        self.assertNotIn("called_as", text)         # 결과 내용도 남기지 않는다


class StartupGuardTest(unittest.TestCase):

    def test_개발_모드로는_사내망에_열_수_없다(self):
        with self.assertRaises(SystemExit):
            intranet_auth.check_bind("0.0.0.0", "dev")
        intranet_auth.check_bind("127.0.0.1", "dev")
        intranet_auth.check_bind("0.0.0.0", "oidc")

    def test_사내_모드인데_IdP_설정이_없으면_시작하지_않는다(self):
        with mock.patch.dict("os.environ", {"AX_MCP_LOOKUP_USER_ID": "9000"}, clear=True):
            with self.assertRaises(SystemExit):
                mcp_server.configure("oidc")
        self.assertIsNone(mcp_server.AUTH)


class UserDirectoryTest(unittest.TestCase):

    def test_캐시는_잠시_쓰고_모르는_이메일이면_다시_읽는다(self):
        now, reads = [0.0], []
        d = intranet_auth.UserDirectory("9000", api_factory=lambda uid: reads.append(uid) or FakeApi(uid),
                                        ttl=300, clock=lambda: now[0])
        d.resolve("dept.a@corp.example")
        d.resolve("planner@corp.example")
        d.resolve("stranger@corp.example")        # 모르는 사람이 바로 와도 다시 읽지 않는다
        self.assertEqual(len(reads), 1)
        now[0] = 31
        d.resolve("new.person@corp.example")      # 조금 지나면 새로 등록됐을 수 있어 다시 읽는다
        self.assertEqual(len(reads), 2)
        now[0] = 31 + 301
        d.resolve("dept.a@corp.example")
        self.assertEqual(len(reads), 3)


if __name__ == "__main__":
    unittest.main()
