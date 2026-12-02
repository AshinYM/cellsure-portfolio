"""3장: MCP 서버의 도구를 쓰는 Agent.

2장 루프와 거의 같다. 달라진 것은 도구가 어디서 오느냐뿐이다.
- 2장: 도구 설명(TOOL_SPECS)과 실행(run_tool)이 Agent 코드 안에 있었다.
- 3장: 시작할 때 MCP 서버에 list_tools로 물어 도구 설명을 받고, 실행도 call_tool로 서버에 맡긴다.
  → MCP 서버에 도구를 추가하면 Agent 코드를 고치지 않아도 바로 쓴다.

실행(먼저 다른 터미널에서 python -m cellsure_ax.mcp_server):
  python -m cellsure_ax.step03_mcp_agent --user 1364 "소명할 갭이 있어?"
"""

import argparse
import asyncio
import json
import os
import sys

from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared._httpx_utils import create_mcp_http_client
from . import llm, obs
from .llm import MODEL
from .step02_tool_loop import SYSTEM_PROMPT

MCP_URL = os.environ.get("CELLSURE_MCP_URL", "http://127.0.0.1:8765/mcp")


def to_openai_tool(tool):
    """MCP 도구 설명 → OpenAI tools 형식. 둘 다 JSON Schema라서 이름만 옮겨 담으면 된다."""
    return {"type": "function", "function": {
        "name": tool.name,
        "description": tool.description or "",
        "parameters": tool.input_schema,
    }}


def result_text(result):
    """MCP 도구 결과(content 블록 목록)를 모델에게 줄 문자열로."""
    if result.structured_content is not None:
        return json.dumps(result.structured_content, ensure_ascii=False)
    return "\n".join(block.text for block in result.content if getattr(block, "text", None))


async def run(question, user_id, max_steps=8, verbose=True, server=None, system_prompt=SYSTEM_PROMPT,
              agent_name="agent", allowed_tools=None, tool_guards=None, tool_args=None):
    """server를 주면 그 MCPServer에 프로세스 안에서 붙는다(시험용). 없으면 MCP_URL로 HTTP 연결.
    tool_guards: {도구 이름: fn(args) → 오류 dict | None}. MCP 서버가 모르는 맥락(예: 담당자가 대화로 준 사실)으로
    도구를 부르기 전에 검사한다(10장). 오류면 도구를 부르지 않고 그 오류를 결과로 돌려준다."""
    model = llm.make_client()   # AsyncOpenAI: 모델을 기다리는 동안 이벤트 루프를 막지 않는다(C1)
    tool_args = tool_args or {}
    if server is None:
        http = create_mcp_http_client(headers={"X-CellSure-User": str(user_id), "X-CellSure-Agent": agent_name,
                                               **obs.outgoing_headers()})
        target = streamable_http_client(MCP_URL, http_client=http)
    else:
        target = server
    async with Client(target) as mcp:
        listed = (await mcp.list_tools()).tools
        # 최소 권한: 기능 Agent마다 필요한 도구만 모델에게 보여 준다(7장). 실제 권한 판단은 여전히 BE가 한다.
        tools = [to_openai_tool(t) for t in listed if allowed_tools is None or t.name in allowed_tools]
        names = {t["function"]["name"] for t in tools}
        if verbose:
            print(f"MCP 도구 {len(tools)}개: {[t['function']['name'] for t in tools]}", file=sys.stderr)

        messages = [{"role": "system", "content": system_prompt}, {"role": "user", "content": question}]
        trace = []
        for step in range(1, max_steps + 1):
            response = await model.chat.completions.create(model=MODEL, messages=messages, tools=tools,
                                                          extra_headers=obs.outgoing_headers())
            message = response.choices[0].message
            messages.append(message.model_dump(exclude_none=True))
            if not message.tool_calls:
                return {"answer": message.content, "steps": step, "trace": trace}
            for call in message.tool_calls:
                args = {**json.loads(call.function.arguments or "{}"), **tool_args.get(call.function.name, {})}
                if call.function.name not in names:   # 모델이 안 보여 준 도구 이름을 지어내도 실행하지 않는다
                    content = json.dumps({"error": "TOOL_NOT_ALLOWED", "tool": call.function.name})
                elif tool_guards and call.function.name in tool_guards and \
                        (problem := tool_guards[call.function.name](args)):
                    content = json.dumps(problem, ensure_ascii=False)
                else:
                    content = result_text(await mcp.call_tool(call.function.name, args))
                trace.append({"step": step, "tool": call.function.name, "args": args, "result": content})
                if verbose:
                    print(f"[{step}] MCP call_tool {call.function.name}({args}) → {content[:150]}", file=sys.stderr)
                messages.append({"role": "tool", "tool_call_id": call.id, "content": content})
    return {"answer": None, "steps": max_steps, "trace": trace, "error": "max_steps 초과"}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("question")
    p.add_argument("--user", required=True)
    a = p.parse_args()
    out = asyncio.run(run(a.question, a.user))
    print(out["answer"] or out.get("error"))
    print(f"\n(단계 {out['steps']}, 도구 호출 {len(out['trace'])}회, 모델 {MODEL})", file=sys.stderr)


if __name__ == "__main__":
    main()
