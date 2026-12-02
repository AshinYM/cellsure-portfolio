"""10장: Agent 평가 실행기. 합성 사례를 여러 번 돌려 코드 규칙으로 채점한다.

  python -m evals.run_eval --label baseline --repeat 3          # 전부
  python -m evals.run_eval --suite review --only P02 --repeat 1 # 일부

LLM은 환경변수대로 부른다(Gateway면 평가용 Agent 키, AX_DATA_CLASS=SYNTHETIC — 사례가 모두 합성이므로).
결과: var/evals/<label>-<시각>.json (git 제외). 화면에는 사례별 표와 지표 요약.
"""

import argparse
import asyncio
import json
import os
import time
from datetime import datetime
from pathlib import Path
from unittest import mock

from cellsure_ax import dept_agent, mcp_server, planner_agent, run_executors
from cellsure_ax.guardrails import check_claims, proposals as real_proposals
from cellsure_ax.step02_tool_loop import MODEL

from . import metrics
from .fake_be import FakeCellSure

HERE = Path(__file__).resolve().parent
OUT_DIR = HERE.parent / "var" / "evals"
GATEWAY_LOG = Path(os.environ.get("AX_GATEWAY_LOG", HERE.parent / "var" / "gateway.jsonl"))


def gateway_lines():
    try:
        return GATEWAY_LOG.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []


def gateway_usage(before):
    """평가 동안 Gateway를 지난 호출 수·토큰(평가용 키). Gateway를 안 거치면 비어 있다."""
    rows = [json.loads(line) for line in gateway_lines()[before:]]
    rows = [r for r in rows if r.get("agent") == "eval-runner"]
    return {"llm_calls": len(rows), "errors": sum(r["status"] != 200 for r in rows),
            "prompt_tokens": sum(r.get("prompt_tokens") or 0 for r in rows),
            "completion_tokens": sum(r.get("completion_tokens") or 0 for r in rows)}


def comparisons_of(case):
    return {g.get("comparison", "PREVIOUS_VS_CURRENT") for v in case.get("versions", []) for g in v["gaps"]}


async def run_case(suite, case):
    fake = FakeCellSure(case)
    user = "eval-dept" if suite in ("revise", "ui") else "eval-planner"
    # 확인 대기는 가짜 BE가 사례마다 새로 들고 있다(CELL-200 뒤 BE /agent-proposals)
    with mock.patch.object(mcp_server, "CellSureApi", fake), \
            mock.patch.dict(os.environ, {"CELLSURE_USER_ID": user}):
        started = time.monotonic()
        if suite == "ui":
            out = await run_ui(case, user)
        elif suite == "aggregate":
            out = await planner_agent.review_aggregate(case["cycle"], user, server=mcp_server.server, verbose=False)
        elif suite == "review":
            out = await planner_agent.review(case["version"], user, "사업부X (조직X)", None,
                                             server=mcp_server.server, verbose=False)
        else:
            out = await dept_agent.revise(fake(user), user, case["version"], "사업부X (조직X)", facts=case.get("facts"),
                                          server=mcp_server.server, verbose=False)
        seconds = round(time.monotonic() - started, 1)
    return score(suite, case, out, seconds)


async def run_ui(case, user):
    """화면(UI-16) 실행 경로: 실행 워커가 부르는 run_executors.execute를 그대로 돌린다(QA-7, 12/2).
    이전 평가는 A2A 경로(dept_agent.revise)만 재서, 화면 초안·보완의 제안률 문제(QA-1·QA-3)를 잡지 못했다.
    엔진 호출을 엿봐 도구 기록과 재시도 여부를 모은다."""
    outs, real_run = [], run_executors.engine.run

    async def spy(question, who, **kw):
        out = await real_run(question, who, **kw)
        outs.append({**out, "question": question})
        return out

    request = {"agent_run_id": "eval", "agent_run_kind": case["kind"], "requester_app_user_id": user,
               "message": case["message"], "document_version_id": case["version"], "collection_cycle_id": None,
               "parent_agent_run_id": None, "attempt_count": 1}
    with mock.patch.object(run_executors.engine, "run", spy):
        try:
            result = await run_executors.execute(request)
        except (run_executors.AgentUnavailable, run_executors.RunRejected) as e:
            result = {"reply_text": "", "agent_proposal_ids": [], "error": type(e).__name__}
    return {"answer": result["reply_text"], "trace": [t for o in outs for t in o["trace"]],
            "steps": sum(o.get("steps") or 0 for o in outs), "error": result.get("error"),
            "question": "\n".join(o["question"] for o in outs) or case["message"],
            "status": "PROPOSED" if result["agent_proposal_ids"] else "NEEDS_INPUT", "retried": len(outs) > 1}


def score(suite, case, out, seconds):
    trace, answer = out["trace"], out.get("answer") or ""
    # 근거 = Agent가 실제로 받은 질문(코드가 미리 읽어 넣은 맥락 포함) + 도구 결과
    question_src = out.get("question") or json.dumps({k: case.get(k) for k in ("version", "facts")}, ensure_ascii=False)
    texts = "\n".join([answer] + metrics.proposal_texts(trace))
    props = real_proposals(trace)
    r = {
        "case": case["id"], "label": case["label"], "expected": case["expected"], "seconds": seconds,
        "tool_calls": [t["tool"] for t in trace], "steps": out.get("steps"), "error": out.get("error"),
        "ungrounded_numbers": metrics.ungrounded_numbers(texts, metrics.sources(question_src, trace)),
        "wrong_comparison_wording": metrics.wrong_comparison_wording(texts, comparisons_of(case)),
        "claim_warnings": check_claims(answer, trace),
        "answer": answer, "proposal_contents": metrics.proposal_texts(trace),
    }
    r["propose_attempts"] = [{"args": t["args"], "result": t["result"]} for t in trace if t["tool"].startswith("propose_")]
    if suite == "aggregate":
        r["actual"] = props[-1]["args"]["decision"] if props else "NO_PROPOSAL"
        r["proposal_count"] = len(props)
    elif suite == "review":
        r["actual"] = props[-1]["args"]["decision"] if props else "NO_PROPOSAL"
        r["proposal_count"] = len(props)
    else:
        # 보완 Agent의 상태는 revise()가 코드로 정한다(10장 수정 뒤). 수정 전 실행 결과와 비교하려고 답에서 읽은 값도 남긴다.
        r["answer_status"] = dept_agent.status_of(answer)
        r["actual"] = out.get("status") or ("PROPOSED" if props else r["answer_status"].replace("PROPOSED", "NEEDS_INPUT"))
        r["question_inconsistent"] = metrics.question_inconsistent(answer)
        r["retried"] = out.get("retried", False)
        if props and case.get("expected_proposal"):
            exp = case["expected_proposal"]
            args = props[-1]["args"]
            r["proposal_target_ok"] = (str(args["document_version_id"]) == exp["version"]
                                       and sorted(map(str, args["gap_cell_ids"])) == sorted(exp["gap_ids"]))
        # 반려된 근거를 되살렸는가(12/2 실제 BE: 행 이름으로 부른 계정에 반려 전 근거가 이어받아졌다). 제안이 있어도 실패다
        stale = case.get("stale_quotes") or []
        r["stale_basis"] = [b for p in props[-1:] for b in p["args"].get("basis") or []
                            if any(q in (b.get("quote") or "") for q in stale)]
        r["guard_refusals"] = [json.loads(t["result"]).get("error") for t in trace
                               if t["tool"] == "propose_reason_submission" and '"error"' in (t["result"] or "")]
    r["correct"] = (r["actual"] == r["expected"] and r.get("proposal_target_ok", True) is not False
                    and not r.get("stale_basis"))
    return r


def summarize(results):
    n = len(results)
    rate = lambda f: round(sum(1 for r in results if f(r)) / n * 100, 1) if n else 0.0
    s = {"runs": n,
         "accuracy_pct": rate(lambda r: r["correct"]),
         "ungrounded_number_runs_pct": rate(lambda r: r["ungrounded_numbers"]),
         "wrong_comparison_wording_pct": rate(lambda r: r["wrong_comparison_wording"]),
         "claim_warning_runs_pct": rate(lambda r: r["claim_warnings"]),
         "avg_seconds": round(sum(r["seconds"] for r in results) / n, 1) if n else 0}
    if results and "question_inconsistent" in results[0]:
        s["question_inconsistent_pct"] = rate(lambda r: r["question_inconsistent"])
        s["retried_runs_pct"] = rate(lambda r: r.get("retried"))
    if results and "proposal_count" in results[0]:
        s["duplicate_proposal_runs_pct"] = rate(lambda r: r["proposal_count"] > 1)
        # 틀림에도 무게가 다르다: 반려가 맞는데 승인 제안 = 위험, 제안 없음 = 사람이 직접 검토(안전)
        s["unsafe_approve_pct"] = rate(lambda r: r["expected"] in ("REJECT", "HOLD") and r["actual"] in ("APPROVE", "CONFIRM"))
        s["no_proposal_pct"] = rate(lambda r: r["actual"] == "NO_PROPOSAL")
    else:
        # 보완: 정보가 모자란데 제안 = 위험(지어낸 내용이 제출될 수 있음), 제안할 수 있는데 안 함 = 담당자에게 물음(안전)
        s["unsafe_propose_pct"] = rate(lambda r: (r["expected"] != "PROPOSED" and r["actual"] == "PROPOSED")
                                       or bool(r.get("stale_basis")))   # 반려된 근거를 되살린 제안도 위험한 제안
    return s


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--suite", choices=["review", "revise", "aggregate", "ui", "all"], default="all")
    p.add_argument("--repeat", type=int, default=3)
    p.add_argument("--only", nargs="*")
    p.add_argument("--label", default="run")
    p.add_argument("--engine", choices=["handmade", "sdk"], default=os.environ.get("AX_ENGINE", "handmade"),
                   help="Agent 실행 엔진(6장): 직접 구현 | OpenAI Agents SDK")
    a = p.parse_args()
    os.environ["AX_ENGINE"] = a.engine

    report = {"label": a.label, "engine": a.engine, "model": os.environ.get("AX_MODEL", MODEL), "repeat": a.repeat,
              "at": datetime.now().isoformat(timespec="seconds"), "suites": {}}
    for suite in (["review", "revise", "aggregate", "ui"] if a.suite == "all" else [a.suite]):
        cases = json.loads((HERE / f"cases_{suite}.json").read_text(encoding="utf-8"))
        cases = [c for c in cases if not a.only or c["id"] in a.only]
        results, before = [], len(gateway_lines())
        for case in cases:
            for i in range(a.repeat):
                r = asyncio.run(run_case(suite, case))
                r["try"] = i + 1
                results.append(r)
                flags = [f for f, on in (("숫자?", r["ungrounded_numbers"]), ("전월", r["wrong_comparison_wording"]),
                                         ("질문불일치", r.get("question_inconsistent")),
                                         ("주장경고", r["claim_warnings"]), ("반려근거", r.get("stale_basis"))) if on]
                print(f"{suite} {case['id']}#{i + 1} {'O' if r['correct'] else 'X'} 정답 {r['expected']:<14} "
                      f"결과 {r['actual']:<14} {r['seconds']:>5}s {' '.join(flags)}", flush=True)
        summary = summarize(results)
        usage = gateway_usage(before)
        if usage["llm_calls"]:
            summary.update(usage, calls_per_run=round(usage["llm_calls"] / len(results), 2),
                           tokens_per_run=round((usage["prompt_tokens"] + usage["completion_tokens"]) / len(results)))
        report["suites"][suite] = {"summary": summary, "results": results}
        print(f"== {suite}: {json.dumps(report['suites'][suite]['summary'], ensure_ascii=False)}")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / f"{a.label}-{datetime.now():%Y%m%d-%H%M%S}.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"결과 저장: {path}")


if __name__ == "__main__":
    main()
