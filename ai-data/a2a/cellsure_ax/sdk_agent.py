"""6장: 같은 Agent를 OpenAI Agents SDK로. 직접 만든 루프(step03_mcp_agent.run)와 바꿔 끼울 수 있게 같은 모양으로 돌려준다.

직접 구현 ↔ SDK 대응
  for 루프·tool_call_id 짝 맞추기·max_steps   →  Runner.run(agent, max_turns=…)
  MCP list_tools → OpenAI tools 변환           →  Agent(mcp_servers=[…])  (SDK가 변환)
  allowed_tools(최소 권한)                     →  MCP 서버의 tool_filter / 여기서는 list_tools에서 거름
  tool_guards(도구 호출 전 검사, 10장)         →  ToolInputGuardrail + reject_content(메시지를 모델에게)
  trace(감사·채점용)                           →  RunResult.new_items(ToolCallItem/ToolCallOutputItem)

주의 두 가지
- Gateway는 Chat Completions만 연다. SDK 기본은 Responses API라서 OpenAIChatCompletionsModel을 명시한다.
- SDK는 기본으로 실행 기록(trace)을 OpenAI 플랫폼에 보낸다. 프롬프트·도구 결과가 Gateway를 우회해 밖으로 나가므로
  (기획서 9장 실데이터 원칙 위반) set_tracing_disabled(True)로 끈다.
"""

import json
import os

from agents import (Agent, OpenAIChatCompletionsModel, Runner, ToolGuardrailFunctionOutput, set_tracing_disabled,
                    tool_input_guardrail)
from agents.items import ToolCallItem, ToolCallOutputItem
from agents.mcp import MCPServer as SdkMCPServer, MCPServerStreamableHttp
from mcp import Client

from . import llm, obs
from .llm import MODEL
from .step02_tool_loop import SYSTEM_PROMPT

set_tracing_disabled(True)   # 실행 기록을 밖으로 보내지 않는다(Gateway 우회 방지)

MCP_URL = os.environ.get("CELLSURE_MCP_URL", "http://127.0.0.1:8765/mcp")


class BoundToolArguments:
    def __init__(self, *args, tool_args=None, **kwargs):
        super().__init__(*args, **kwargs)
        self._tool_args = tool_args or {}

    async def call_tool(self, tool_name, arguments, meta=None):
        return await super().call_tool(tool_name, {**(arguments or {}), **self._tool_args.get(tool_name, {})}, meta)


class HttpMCP(BoundToolArguments, MCPServerStreamableHttp):
    pass


class InProcessMCP(BoundToolArguments, SdkMCPServer):
    """우리 MCPServer 객체에 프로세스 안에서 붙는 SDK용 어댑터(평가·시험용). 운영은 MCPServerStreamableHttp."""

    def __init__(self, server, allowed_tools=None, **kwargs):
        super().__init__(use_structured_content=True, **kwargs)
        self._server, self._allowed, self._cm, self._client = server, allowed_tools, None, None

    @property
    def name(self):
        return "cellsure-inprocess"

    async def connect(self):
        self._cm = Client(self._server)
        self._client = await self._cm.__aenter__()

    async def cleanup(self):
        if self._cm is not None:
            await self._cm.__aexit__(None, None, None)
            self._cm = self._client = None

    async def list_tools(self, run_context=None, agent=None):
        tools = (await self._client.list_tools()).tools
        return [t for t in tools if self._allowed is None or t.name in self._allowed]

    async def call_tool(self, tool_name, arguments, meta=None):
        if self._allowed is not None and tool_name not in self._allowed:
            raise ValueError(f"TOOL_NOT_ALLOWED: {tool_name}")
        return await self._client.call_tool(tool_name, {**(arguments or {}), **self._tool_args.get(tool_name, {})})

    async def list_prompts(self):
        return await self._client.list_prompts()

    async def get_prompt(self, name, arguments=None):
        return await self._client.get_prompt(name, arguments)


def _guardrail(tool_guards, tool_args=None):
    """우리 tool_guards({도구: fn(args) → 오류|None})를 SDK의 도구 입력 가드레일로."""
    @tool_input_guardrail(name="cellsure_tool_guards")
    def check(data):
        fn = (tool_guards or {}).get(data.context.tool_name)
        if fn is None:
            return ToolGuardrailFunctionOutput.allow()
        args = json.loads(data.context.tool_arguments or "{}")
        problem = fn({**args, **(tool_args or {}).get(data.context.tool_name, {})})
        if problem:
            return ToolGuardrailFunctionOutput.reject_content(json.dumps(problem, ensure_ascii=False), output_info=problem)
        return ToolGuardrailFunctionOutput.allow()
    return check


def _output_text(output):
    """SDK는 MCP 결과를 내용 블록({"type": "text", "text": …} 또는 그 목록)으로 준다. 직접 구현처럼 글자만 꺼낸다."""
    if isinstance(output, str):
        try:
            return _output_text(json.loads(output)) if output.lstrip().startswith(("{\"type\"", "[{\"type\"")) else output
        except ValueError:
            return output
    if isinstance(output, dict) and output.get("type") == "text":
        return output.get("text", "")
    if isinstance(output, list) and all(isinstance(b, dict) and b.get("type") == "text" for b in output):
        return "\n".join(b.get("text", "") for b in output)
    return json.dumps(output, ensure_ascii=False, default=str)


def _trace(result, tool_args=None):
    """RunResult → 직접 구현과 같은 trace 모양([{step, tool, args, result}]). 채점·가드레일 코드를 그대로 쓰려고."""
    calls, order = {}, []
    for item in result.new_items:
        if isinstance(item, ToolCallItem):
            raw = item.raw_item
            call_id = getattr(raw, "call_id", None) or getattr(raw, "id", None)
            name = getattr(raw, "name", "?")
            calls[call_id] = {"tool": name, "result": None, "args": {
                **json.loads(getattr(raw, "arguments", "") or "{}"), **(tool_args or {}).get(name, {})}}
            order.append(call_id)
        elif isinstance(item, ToolCallOutputItem):
            raw = item.raw_item
            call_id = raw.get("call_id") if isinstance(raw, dict) else getattr(raw, "call_id", None)
            if call_id in calls:
                calls[call_id]["result"] = _output_text(item.output)
    return [{"step": i + 1, **calls[c]} for i, c in enumerate(order)]


async def run(question, user_id, max_steps=8, verbose=True, server=None, system_prompt=SYSTEM_PROMPT,
              agent_name="agent", allowed_tools=None, tool_guards=None, tool_args=None):
    """step03_mcp_agent.run과 같은 인자·같은 결과 모양."""
    guards = [_guardrail(tool_guards, tool_args)] if tool_guards else None
    if server is None:
        mcp = HttpMCP(
            params={"url": MCP_URL, "headers": {"X-CellSure-User": str(user_id), "X-CellSure-Agent": agent_name,
                                                 **obs.outgoing_headers()}},
            tool_filter={"allowed_tool_names": sorted(allowed_tools)} if allowed_tools else None,
            use_structured_content=True, tool_input_guardrails=guards, cache_tools_list=True, tool_args=tool_args)
    else:
        mcp = InProcessMCP(server, allowed_tools, tool_input_guardrails=guards, tool_args=tool_args)
    agent = Agent(name=agent_name, instructions=system_prompt, mcp_servers=[mcp],
                  model=OpenAIChatCompletionsModel(model=MODEL, openai_client=llm.make_client()))
    await mcp.connect()
    try:
        result = await Runner.run(agent, question, max_turns=max_steps)
        out = {"answer": result.final_output, "steps": len(result.raw_responses), "trace": _trace(result, tool_args)}
    except Exception as e:   # MaxTurnsExceeded 등. 직접 구현처럼 오류를 결과로 남긴다
        out = {"answer": None, "steps": max_steps, "trace": [], "error": f"{type(e).__name__}: {e}"}
    finally:
        await mcp.cleanup()
    return out
