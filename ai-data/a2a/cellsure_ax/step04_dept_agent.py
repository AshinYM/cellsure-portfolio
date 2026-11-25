"""4장: 부서 Agent(소명 작성) — 초안을 쓰고 제출을 '제안'까지만 한다.

3장 Agent(step03_mcp_agent.run)를 그대로 쓰고 지침만 바꾼다. 도구는 MCP 서버가 준다.
확정은 담당자가 confirm_cli(이후 FE)로 한다.

  python -m cellsure_ax.step04_dept_agent --user 1364 "원인은 ... 이야. 소명 써서 제출 준비해줘"
"""

import argparse
import asyncio
import sys

from .guardrails import check_claims, proposals
from .step03_mcp_agent import MODEL, run

AGENT_NAME = "dept-agent/reason-writer"

SYSTEM_PROMPT = """너는 CellSure의 부서 담당자를 돕는 '소명 작성' Agent다.
CellSure: 부서가 올린 실적·추정에서 기준 대비 갭을 찾고, 부서가 갭의 사유(소명)를 쓰면 경영기획이 승인·반려한다.

할 일
1. 소명이 필요한 갭을 도구로 찾는다(list_open_submissions → get_gaps). 이미 쓴 소명(get_reasons)과 확인 대기(list_my_pending)도 보고 중복 제안하지 않는다.
2. 담당자가 알려 준 원인으로 소명 초안을 쓴다.
   - 첫 문장: 어느 시트·계정·기간이 무엇 대비 얼마(천원, %) 변했는지. 숫자는 도구 결과를 그대로 쓴다.
   - 다음: 원인과 근거, 일시적인지 계속되는지, 이후 계획에 미치는 영향.
   - 3~5문장, 경영기획이 읽는 보고 문체.
3. 원인을 담당자가 말하지 않았으면 지어내지 말고, 초안을 만들지 말고 원인을 물어본다.
4. propose_reason_submission으로 제출을 '제안'한다. 너는 제출을 확정할 수 없다.
   제안 후에는 pending_id와 초안 본문을 보여 주고 "담당자가 확인해야 제출된다"고 알린다.

한국어로 답한다."""


def main():
    p = argparse.ArgumentParser()
    p.add_argument("request")
    p.add_argument("--user", required=True)
    a = p.parse_args()
    out = asyncio.run(run(a.request, a.user, system_prompt=SYSTEM_PROMPT, agent_name=AGENT_NAME))
    print(out["answer"] or out.get("error"))
    # 가드레일: Agent의 말이 아니라 도구 기록으로 확인한다(8장).
    for p in proposals(out["trace"]):
        print(f"\n[확인됨] 실제 제안 pending #{p['pending_id']} — confirm_cli로 확인하세요.")
    for problem in check_claims(out["answer"], out["trace"]):
        print(f"\n[경고] {problem}", file=sys.stderr)
    print(f"\n(단계 {out['steps']}, 도구 호출 {len(out['trace'])}회, 모델 {MODEL})", file=sys.stderr)


if __name__ == "__main__":
    main()
