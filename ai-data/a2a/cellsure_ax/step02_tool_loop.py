"""2장: 프레임워크 없이 만든 tool calling 루프.

Agent의 본질은 아래 while 문 하나다.
  1. 대화(messages)와 도구 설명(tools)을 모델에 보낸다.
  2. 모델이 tool_calls를 돌려주면 → 우리가 실행하고 결과를 role=tool 메시지로 붙인 뒤 1로.
  3. tool_calls 없이 글만 돌려주면 → 그게 최종 답. 끝.
max_steps는 모델이 도구를 끝없이 부르는 사고를 막는 안전장치다.

실행: python -m cellsure_ax.step02_tool_loop --user 1364 "소명해야 할 갭이 있어?"
"""

import argparse
import json
import os
import sys

from openai import OpenAI

from .cellsure_api import CellSureApi
from .tools import TOOL_SPECS, run_tool

MODEL = os.environ.get("AX_MODEL", "gpt-5.4-mini")

SYSTEM_PROMPT = """너는 CellSure의 부서 담당자를 돕는 Agent다.
- CellSure: 부서가 올린 실적·추정 엑셀에서 기준 대비 갭을 찾고, 부서가 갭의 사유(소명)를 쓰면 경영기획이 승인·반려한다.
- 도구로 조회한 사실만 말한다. 숫자는 도구 결과를 그대로 옮기고 직접 계산하거나 지어내지 않는다.
- 금액 단위는 천원이다. 답에 쓴 숫자마다 어느 버전·시트·계정·기간에서 왔는지 밝힌다.
- 너는 조회만 할 수 있다. 소명 제출·승인 같은 변경은 하지 말고 필요하면 사용자에게 안내한다.
- 한국어로 짧게 답한다."""


def run(question, user_id, max_steps=8, verbose=True):
    client = OpenAI()  # OPENAI_API_KEY 환경변수를 읽는다.
    api = CellSureApi(user_id)
    messages = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": question}]
    trace = []

    for step in range(1, max_steps + 1):
        response = client.chat.completions.create(model=MODEL, messages=messages, tools=TOOL_SPECS)
        message = response.choices[0].message
        messages.append(message.model_dump(exclude_none=True))  # 모델의 tool_calls 요청도 대화에 남겨야 한다.

        if not message.tool_calls:
            return {"answer": message.content, "steps": step, "trace": trace, "usage": response.usage}

        for call in message.tool_calls:
            args = json.loads(call.function.arguments or "{}")
            result = run_tool(api, call.function.name, args)
            trace.append({"step": step, "tool": call.function.name, "args": args})
            if verbose:
                print(f"[{step}] 도구 호출 {call.function.name}({args}) → {json.dumps(result, ensure_ascii=False)[:160]}",
                      file=sys.stderr)
            # tool_call_id로 "어느 요청에 대한 결과인지" 짝을 맞춘다.
            messages.append({"role": "tool", "tool_call_id": call.id,
                             "content": json.dumps(result, ensure_ascii=False)})

    return {"answer": None, "steps": max_steps, "trace": trace, "error": "max_steps 초과"}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("question")
    p.add_argument("--user", required=True, help="부서 담당자 app_user_id")
    a = p.parse_args()
    out = run(a.question, a.user)
    print(out["answer"] or out.get("error"))
    print(f"\n(단계 {out['steps']}, 도구 호출 {len(out['trace'])}회, 모델 {MODEL})", file=sys.stderr)


if __name__ == "__main__":
    main()
