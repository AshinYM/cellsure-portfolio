"""C2·C7·C9: A2A 입구 인증, 작업 영속화, 헬스체크."""

import hashlib
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from starlette.testclient import TestClient

from cellsure_ax import a2a, store

TOKEN = "s3rvice-token-for-test"
SHA = hashlib.sha256(TOKEN.encode()).hexdigest()
CARD = a2a.agent_card("테스트", "설명", "http://x/", [{"id": "s", "name": "s", "description": "d", "tags": []}])


def rpc(client, method, params, headers=None):
    return client.post("/", json={"jsonrpc": "2.0", "id": "1", "method": method, "params": params}, headers=headers or {})


def send(client, headers=None):
    return rpc(client, "message/send", {"message": a2a.message([a2a.text_part("hi")])}, headers)


async def echo_handler(task, msg):
    a2a.add_artifact(task, "echo", [a2a.text_part("ok")])


def wait(client, task_id, headers=None):
    for _ in range(100):
        task = rpc(client, "tasks/get", {"id": task_id}, headers).json()["result"]
        if task["status"]["state"] in a2a.TERMINAL:
            return task
        time.sleep(0.02)
    raise AssertionError("끝나지 않음")


class AuthTest(unittest.TestCase):

    def server(self, hashes=(SHA,)):
        return a2a.A2AServer(CARD, echo_handler, auth=a2a.TokenAuth(hashes))

    def test_토큰이_없거나_틀리면_401이고_Task를_만들지_않는다(self):
        srv = self.server()
        with TestClient(srv.app()) as c:
            none = send(c)
            wrong = send(c, {"Authorization": "Bearer wrong-token"})
            basic = send(c, {"Authorization": f"Basic {TOKEN}"})
        self.assertEqual((none.status_code, wrong.status_code, basic.status_code), (401, 401, 401))
        self.assertIn("Bearer", none.headers["www-authenticate"])
        self.assertEqual(srv.tasks.interrupt_unfinished("x"), 0)   # 만들어진 Task 없음

    def test_맞는_토큰이면_받아서_끝낸다(self):
        h = {"Authorization": f"Bearer {TOKEN}"}
        with TestClient(self.server().app()) as c:
            task = send(c, h).json()["result"]
            self.assertEqual(wait(c, task["id"], h)["status"]["state"], "completed")

    def test_tasks_get도_인증이_필요하다(self):
        with TestClient(self.server().app()) as c:
            self.assertEqual(rpc(c, "tasks/get", {"id": "x"}).status_code, 401)

    def test_토큰을_바꾸는_동안_옛_것과_새_것을_함께_받는다(self):
        new = "new-token"
        srv = self.server((SHA, hashlib.sha256(new.encode()).hexdigest()))
        with TestClient(srv.app()) as c:
            self.assertEqual(send(c, {"Authorization": f"Bearer {new}"}).status_code, 200)
            self.assertEqual(send(c, {"Authorization": f"Bearer {TOKEN}"}).status_code, 200)

    def test_Agent_Card는_인증_방식을_선언하고_카드와_헬스체크는_공개다(self):
        with TestClient(self.server().app()) as c:
            card = c.get("/.well-known/agent-card.json").json()
            self.assertEqual(c.get("/healthz").status_code, 200)
            self.assertEqual(c.get("/readyz").status_code, 200)
        self.assertEqual(card["securitySchemes"], {"serviceToken": {"type": "http", "scheme": "bearer"}})
        self.assertEqual(card["security"], [{"serviceToken": []}])

    def test_인증이_꺼진_서버의_카드에는_스킴이_없다(self):
        with TestClient(a2a.A2AServer(CARD, echo_handler).app()) as c:
            self.assertNotIn("securitySchemes", c.get("/.well-known/agent-card.json").json())

    def test_환경변수에서_해시를_읽고_없으면_인증을_끈다(self):
        self.assertIsNone(a2a.TokenAuth.from_env({}))
        auth = a2a.TokenAuth.from_env({"AX_A2A_TOKEN_SHA256": f" {SHA} , {'0' * 64} "})
        self.assertTrue(auth.ok(TOKEN))
        self.assertFalse(auth.ok(""))

    def test_해시_형식이_틀리면_시작을_거부한다(self):
        with self.assertRaises(SystemExit):
            a2a.TokenAuth.from_env({"AX_A2A_TOKEN_SHA256": "평문토큰"})

    def test_루프백_밖에_열려면_인증이_있어야_한다(self):
        a2a.check_bind("127.0.0.1", None)
        a2a.check_bind("0.0.0.0", a2a.TokenAuth((SHA,)))
        with self.assertRaises(SystemExit) as e:
            a2a.check_bind("0.0.0.0", None)
        self.assertIn("AX_A2A_TOKEN_SHA256", str(e.exception))

    def test_바인드_주소는_설정이고_기본은_루프백이다(self):
        self.assertEqual(a2a.bind_host({}), "127.0.0.1")
        self.assertEqual(a2a.bind_host({"AX_A2A_HOST": "0.0.0.0"}), "0.0.0.0")

    def test_클라이언트는_토큰과_trace_id를_헤더로_보낸다(self):
        seen = {}

        class R:
            def __enter__(s): return s
            def __exit__(s, *a): return False
            def read(s): return b'{"result": {"id": "t"}}'

        def fake_open(req, timeout):
            seen.update({k.lower(): v for k, v in req.header_items()})
            return R()
        from cellsure_ax import obs
        with mock.patch.object(a2a, "urlopen", fake_open), mock.patch.dict("os.environ", {"AX_A2A_TOKEN": TOKEN}), \
                obs.trace("trace-9"):
            a2a._rpc("http://x/", "tasks/get", {"id": "t"})
        self.assertEqual(seen["authorization"], f"Bearer {TOKEN}")
        self.assertEqual(seen["x-trace-id"], "trace-9")


class PersistenceTest(unittest.TestCase):

    def test_재시작한_서버가_이전_Task를_조회한다(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = store.Db(str(Path(tmp) / "ax.db"))
            first = a2a.A2AServer(CARD, echo_handler, db=db)
            with TestClient(first.app()) as c:
                task = send(c).json()["result"]
                wait(c, task["id"])
            second = a2a.A2AServer(CARD, echo_handler, db=db)   # 새 프로세스
            with TestClient(second.app()) as c:
                again = rpc(c, "tasks/get", {"id": task["id"]}).json()["result"]
        self.assertEqual(again["status"]["state"], "completed")
        self.assertEqual(again["artifacts"][0]["parts"][0]["text"], "ok")

    def test_재시작하면_끝내지_못한_Task는_failed로_닫힌다(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = store.Db(str(Path(tmp) / "ax.db"))
            ts = store.TaskStore(db, CARD["url"])
            ts.put({"kind": "task", "id": "stuck", "status": {"state": "working"}, "artifacts": [], "history": []})
            srv = a2a.A2AServer(CARD, echo_handler, db=db)
            srv.recover()
            with TestClient(srv.app()) as c:
                task = rpc(c, "tasks/get", {"id": "stuck"}).json()["result"]
        self.assertEqual(task["status"]["state"], "failed")

    def test_저장소가_망가지면_readyz가_503이다(self):
        class Broken:
            def ping(self): raise RuntimeError("db down")
        srv = a2a.A2AServer(CARD, echo_handler)
        srv.tasks.ping = Broken().ping
        with TestClient(srv.app()) as c:
            self.assertEqual(c.get("/readyz").status_code, 503)


if __name__ == "__main__":
    unittest.main()
