"""C1: async 경로는 이벤트 루프를 막지 않는 AsyncOpenAI만 쓴다. 엔진·모델 기본값은 한 곳(llm.py)."""

import ast
import asyncio
import json
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from cellsure_ax import engine, llm, step03_mcp_agent

PKG = Path(__file__).resolve().parent.parent / "cellsure_ax"
ASYNC_MODULES = ["step03_mcp_agent", "sdk_agent", "engine", "llm", "planner_agent", "dept_agent"]


class SlowModel:
    """응답에 0.1초 걸리는 가짜 모델. await로 기다리므로 루프가 살아 있어야 한다."""

    def __init__(self, delay=0.1):
        self.delay, self.calls = delay, 0
        outer = self

        async def create(**kw):
            outer.calls += 1
            await asyncio.sleep(outer.delay)
            msg = SimpleNamespace(content="끝", tool_calls=None,
                                  model_dump=lambda **k: {"role": "assistant", "content": "끝"})
            return SimpleNamespace(choices=[SimpleNamespace(message=msg)])
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=create))


class FakeMcp:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def list_tools(self):
        return SimpleNamespace(tools=[])


class EventLoopTest(unittest.TestCase):

    def test_동시에_여러_Agent를_돌려도_이벤트_루프가_멈추지_않는다(self):
        gaps, model = [], SlowModel(0.2)

        async def heartbeat():
            last = time.monotonic()
            while True:
                await asyncio.sleep(0.01)
                now = time.monotonic()
                gaps.append(now - last)
                last = now

        async def main():
            beat = asyncio.create_task(heartbeat())
            started = time.monotonic()
            with mock.patch.object(llm, "make_client", lambda: model), \
                    mock.patch.object(step03_mcp_agent, "Client", lambda target: FakeMcp()):
                outs = await asyncio.gather(*[step03_mcp_agent.run(f"q{i}", "u", verbose=False, server=object())
                                              for i in range(5)])
            elapsed = time.monotonic() - started
            beat.cancel()
            return outs, elapsed

        outs, elapsed = asyncio.run(main())
        self.assertEqual([o["answer"] for o in outs], ["끝"] * 5)
        self.assertLess(elapsed, 0.6)           # 5건이 겹쳐 돈다(직렬이면 1초). 동기 호출이면 여기서 5배 걸린다
        self.assertLess(max(gaps), 0.1)         # 모델을 기다리는 동안에도 루프가 돌았다

    def test_async_경로_모듈은_동기_OpenAI를_쓰지_않는다(self):
        for name in ASYNC_MODULES:
            tree = ast.parse((PKG / f"{name}.py").read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                used = (isinstance(node, ast.Name) and node.id == "OpenAI") or \
                       (isinstance(node, ast.alias) and node.name == "OpenAI")
                self.assertFalse(used, f"{name}.py가 동기 OpenAI를 쓴다")

    def test_make_client는_비동기_클라이언트를_준다(self):
        client = llm.make_client({"OPENAI_API_KEY": "k"})
        from openai import AsyncOpenAI
        self.assertIsInstance(client, AsyncOpenAI)

    def test_모델_호출에_trace_id를_실어_보낸다(self):
        seen = {}

        class Model(SlowModel):
            def __init__(s):
                super().__init__(0)
                inner = s.chat.completions.create

                async def create(**kw):
                    seen.update(kw)
                    return await inner(**kw)
                s.chat = SimpleNamespace(completions=SimpleNamespace(create=create))

        from cellsure_ax import obs

        async def go():
            with obs.trace("t-77"), mock.patch.object(llm, "make_client", lambda: Model()), \
                    mock.patch.object(step03_mcp_agent, "Client", lambda target: FakeMcp()):
                await step03_mcp_agent.run("q", "u", verbose=False, server=object())
        asyncio.run(go())
        self.assertEqual(seen["extra_headers"], {"X-Trace-Id": "t-77"})


class DefaultsTest(unittest.TestCase):

    def test_엔진_기본값은_직접구현_하나이고_sdk는_설정으로만_고른다(self):
        self.assertEqual(llm.engine_name({}), "handmade")
        self.assertEqual(llm.engine_name({"AX_ENGINE": "sdk"}), "sdk")
        with self.assertRaises(SystemExit):
            llm.engine_name({"AX_ENGINE": "magic"})

    def test_엔진_선택은_llm_기본값을_따른다(self):
        calls = []

        async def fake(*a, **k):
            calls.append("handmade")
        with mock.patch("cellsure_ax.step03_mcp_agent.run", fake):
            asyncio.run(engine.run("q", "u"))
        self.assertEqual(calls, ["handmade"])

    def test_모델_기본값은_Gateway를_쓰면_별칭_아니면_직접_모델(self):
        self.assertEqual(llm.model_name({"OPENAI_BASE_URL": "http://gw:8780/v1"}), "ax-default")
        self.assertEqual(llm.model_name({}), "gpt-5.4-mini")
        self.assertEqual(llm.model_name({"AX_MODEL": "x", "OPENAI_BASE_URL": "http://gw"}), "x")

    def test_Gateway_필수_설정이면_직접_OpenAI_주소로는_시작하지_않는다(self):
        strict = {"AX_REQUIRE_GATEWAY": "true", "OPENAI_API_KEY": "k"}
        with self.assertRaises(SystemExit):
            llm.make_client(strict)
        with self.assertRaises(SystemExit):
            llm.make_client({**strict, "OPENAI_BASE_URL": "https://api.openai.com/v1"})
        client = llm.make_client({**strict, "OPENAI_BASE_URL": "http://gw:8780/v1"})
        self.assertEqual(str(client.base_url), "http://gw:8780/v1/")

    def test_AX_GATEWAY_URL도_Gateway_주소로_본다(self):
        client = llm.make_client({"AX_GATEWAY_URL": "http://gw:8780/v1", "OPENAI_API_KEY": "k"})
        self.assertEqual(str(client.base_url), "http://gw:8780/v1/")


if __name__ == "__main__":
    unittest.main()
