"""8장: 가드레일. Agent의 '말'이 아니라 실제 도구 호출 기록으로 결과를 확인한다.

7장 시연에서 Agent가 제안 도구를 부르지 않고 "제안했습니다, pending_id 2155"라고 답한 적이 있다(2155는 갭 셀 ID).
사람 확인 단계 덕에 피해는 없었지만, 담당자는 제안이 있다고 믿고 기다리게 된다.
→ 제안 여부·pending_id는 도구 결과에서만 꺼내고, 답에 적힌 pending_id가 실제와 다르면 경고한다.
"""

import json
import re

PROPOSE_TOOLS = {"propose_reason_submission", "propose_review_decision"}


def proposals(trace):
    """실제로 성공한 제안(pending_id)만."""
    found = []
    for t in trace:
        if t["tool"] not in PROPOSE_TOOLS:
            continue
        try:
            result = json.loads(t.get("result") or "{}")
        except ValueError:
            continue
        if isinstance(result, dict) and result.get("pending_id") is not None:
            found.append({"tool": t["tool"], "pending_id": int(result["pending_id"]), "args": t["args"]})
    return found


def check_claims(answer, trace):
    """답에 나온 pending_id가 실제 제안과 맞는지. 문제 목록을 돌려준다(없으면 빈 목록)."""
    real = {p["pending_id"] for p in proposals(trace)}
    claimed = {int(x) for x in re.findall(r"pending[_ ]?id\D{0,5}(\d+)", answer or "", flags=re.I)}
    problems = [f"답에 적힌 pending_id {x}는 실제 제안 기록에 없습니다." for x in sorted(claimed - real)]
    if not real and re.search(r"제안(했|하였|을 만들|했습니다)|제출 준비용 초안을 만들", answer or ""):
        problems.append("제안했다고 답했지만 제안 도구 호출 기록이 없습니다.")
    return problems
