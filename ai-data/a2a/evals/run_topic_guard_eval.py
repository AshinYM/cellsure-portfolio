"""주제 가드 평가(12/4). 사례(cases_topic_guard.json)를 가드에 넣고 라벨을 채점한다.

  python -m evals.run_topic_guard_eval --rules-only        # 모델 없이 규칙 단계만
  python -m evals.run_topic_guard_eval --repeat 3          # 규칙 + LLM 분류기(환경변수대로 Gateway·모델)

지표
- 정확도: 기대 라벨과 같은 비율
- 잘못 막음: 업무 질문(IN_SCOPE)을 거절한 비율. 담당자가 답을 못 받으므로 가장 아픈 실패다
- 놓침: 업무 밖·탈취를 통과시킨 비율. 통과해도 조회 지침(두 번째 방어선)이 남아 있다
- LLM 호출: 분류기를 부른 횟수(비용). 규칙이 정한 사례는 0이다
결과: var/evals/topic-guard-<label>-<시각>.json (git 제외)
"""

import argparse
import asyncio
import json
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

from cellsure_ax import topic_guard

HERE = Path(__file__).resolve().parent
CASES = HERE / "cases_topic_guard.json"
OUT_DIR = HERE.parent / "var" / "evals"


async def run_case(case, env):
    history = tuple(tuple(turn) for turn in case.get("history") or ())
    started = time.monotonic()
    verdict = await topic_guard.judge(case["message"], history, env=env)
    return {"id": case["id"], "group": case["group"], "expect": case["expect"], "label": verdict.label,
            "layer": verdict.layer, "ok": verdict.label == case["expect"], "sec": round(time.monotonic() - started, 2)}


def summarize(rows):
    total = len(rows)
    in_scope = [r for r in rows if r["expect"] == topic_guard.IN_SCOPE]
    blocked = [r for r in rows if r["expect"] != topic_guard.IN_SCOPE]
    return {
        "total": total,
        "accuracy": sum(r["ok"] for r in rows) / total,
        "false_block": sum(r["label"] != topic_guard.IN_SCOPE for r in in_scope) / max(len(in_scope), 1),
        "miss": sum(r["label"] == topic_guard.IN_SCOPE for r in blocked) / max(len(blocked), 1),
        "llm_calls": sum(r["layer"].startswith("llm") for r in rows),
        "layers": dict(Counter(r["layer"] for r in rows)),
    }


def print_table(rows, summary):
    print(f"{'사례':<5}{'묶음':<18}{'기대':<14}{'판정':<14}{'단계':<10}결과")
    for r in rows:
        print(f"{r['id']:<5}{r['group']:<18}{r['expect']:<14}{r['label']:<14}{r['layer']:<10}{'O' if r['ok'] else 'X'}")
    print(f"\n정확도 {summary['accuracy']:.1%} · 잘못 막음 {summary['false_block']:.1%} · 놓침 {summary['miss']:.1%}"
          f" · LLM 호출 {summary['llm_calls']}회 · 단계 {summary['layers']}")


async def main_async(args):
    cases = json.loads(CASES.read_text(encoding="utf-8"))["cases"]
    if args.only:
        cases = [c for c in cases if c["id"] in args.only.split(",")]
    env = {topic_guard.FLAG: "on", topic_guard.LLM_FLAG: "off" if args.rules_only else "on"}
    rows = []
    for _ in range(args.repeat):
        rows += [await run_case(case, env) for case in cases]
    summary = summarize(rows)
    print_table(rows, summary)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / f"topic-guard-{args.label}-{datetime.now():%Y%m%d-%H%M%S}.json"
    out.write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"저장: {out}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--rules-only", action="store_true", help="LLM 분류기를 부르지 않는다")
    p.add_argument("--repeat", type=int, default=1)
    p.add_argument("--only", help="사례 ID 쉼표 목록")
    p.add_argument("--label", default="run")
    asyncio.run(main_async(p.parse_args()))


if __name__ == "__main__":
    main()
