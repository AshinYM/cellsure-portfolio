"""AI Gateway 시험. 실제 모델 대신 가짜 forward로 어느 경로로 보냈는지만 본다."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from starlette.testclient import TestClient

from cellsure_ax import gateway as gw

EXTERNAL = gw.Upstream("EXTERNAL", "https://api.openai.com/v1", "sk-real", "gpt-5.4-mini")
LOCAL = gw.Upstream("LOCAL", "http://127.0.0.1:11434/v1", "local", "qwen2.5:7b")
KEYS = {"k-dept": {"agent": "dept-agent", "rpm": 2}}
BODY = {"model": "ax-default", "messages": [{"role": "user", "content": "조직B 2월 실적 382,485천원"}]}


class GatewayTest(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.log = Path(tmp.name) / "g.jsonl"
        patcher = mock.patch.object(gw, "LOG_PATH", self.log)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.sent = []

    def client(self, data_class="SYNTHETIC", local=LOCAL, clock=None):
        async def forward(upstream, payload):
            self.sent.append((upstream.name, payload["model"]))
            return 200, {"model": payload["model"], "choices": [], "usage": {"prompt_tokens": 5, "completion_tokens": 3}}
        g = gw.Gateway(KEYS, data_class, EXTERNAL, local, forward=forward, **({"clock": clock} if clock else {}))
        return TestClient(gw.create_app(g))

    def post(self, client, key="k-dept", headers=None, body=BODY):
        return client.post("/v1/chat/completions", json=body,
                           headers={"Authorization": f"Bearer {key}", **(headers or {})})

    def test_합성_데이터는_외부로_가고_별칭으로_돌려준다(self):
        r = self.post(self.client("SYNTHETIC"))

        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.sent, [("EXTERNAL", "gpt-5.4-mini")])
        self.assertEqual(r.json()["model"], "ax-default")

    def test_실데이터는_로컬로만_간다(self):
        self.post(self.client("REAL"))

        self.assertEqual(self.sent, [("LOCAL", "qwen2.5:7b")])

    def test_실데이터인데_로컬이_없으면_거절하고_외부로_보내지_않는다(self):
        r = self.post(self.client("REAL", local=None))

        self.assertEqual((r.status_code, r.json()["error"]["code"]), (503, "local_model_unavailable"))
        self.assertEqual(r.headers["x-should-retry"], "false")   # 클라이언트가 같은 거절을 다시 받지 않게
        self.assertEqual(self.sent, [])

    def test_요청으로_등급을_올릴_수는_있지만_낮출_수는_없다(self):
        self.post(self.client("SYNTHETIC"), headers={"X-Data-Class": "REAL"})
        self.post(self.client("REAL"), headers={"X-Data-Class": "SYNTHETIC"})

        self.assertEqual([route for route, _ in self.sent], ["LOCAL", "LOCAL"])

    def test_키가_틀리면_401이고_모델_이름은_별칭만_받는다(self):
        c = self.client()
        self.assertEqual(self.post(c, key="sk-real").status_code, 401)
        self.assertEqual(self.post(c, body={**BODY, "model": "gpt-5.4"}).json()["error"]["code"], "model_not_allowed")
        self.assertEqual(self.sent, [])

    def test_분당_한도를_넘으면_429(self):
        c = self.client(clock=lambda: 100.0)
        codes = [self.post(c).status_code for _ in range(3)]

        self.assertEqual(codes, [200, 200, 429])

    def test_기록에는_토큰과_경로가_남고_프롬프트는_남지_않는다(self):
        self.post(self.client("SYNTHETIC"))

        text = self.log.read_text(encoding="utf-8")
        entry = json.loads(text.splitlines()[-1])
        self.assertEqual((entry["agent"], entry["route"], entry["prompt_tokens"]), ("dept-agent", "EXTERNAL", 5))
        self.assertNotIn("382,485", text)


if __name__ == "__main__":
    unittest.main()
