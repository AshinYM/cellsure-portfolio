"""운영 모델 비교 측정: P1 개발셋 20건의 월간 태깅을 같은 입력으로 모델별로 돌려 비교한다(담당 B).

- 목적: 운영 분석 서버(8088)는 Gateway 별칭 `ax-default` → `gpt-5.4-mini`로 가는데, P1 확정 모델은 `gpt-4o`다.
  같은 입력으로 `gpt-4o`·`gpt-4o-mini`·`gpt-5.4-mini`를 비교해 모델 유지·교체 근거를 남긴다.
- 운영 월간 경로(`monthly_causes.build_monthly_causes`)와 같게 `run_tagging_and_clustering(use_embeddings=False)`,
  `LLM_MAX_TOKENS=3000`(운영 deployment 값)으로 부른다. 채점은 `eval_p1_models.score_run`을 그대로 쓴다.
- 기본은 드라이런(API 0회). `--execute`일 때만 실호출한다. 모델당 ceil(20/10)=2회 × 반복 횟수.
- 비교는 개발셋에서만 한다. 개발셋은 P1 프롬프트를 `gpt-4o`로 다듬을 때 본 세트라 4o에 유리할 수 있다(한계).
- `--holdout`: 12/2 결정 조합(`gpt-5.4-mini` + 임베딩 켬)을 새 확인 세트(`p1_eval_holdout_v2`)에서 1회만 돌린다.
  사전 고정(`HOLDOUT_REGISTRATION`)과 지금 코드·환경·세트 해시가 다르거나 결과 파일이 이미 있으면 호출 전에 멈춘다.
  결과는 공식 경로(`HOLDOUT_OUTPUT_PATH`)에만 쓰고(`--output` 거절), API 오류로 채점 전에 멈춘 실행은 쓰지 않는다.
- Gateway 경로가 아니다(합성 데이터, OpenAI 직접 호출). Gateway가 하는 `max_tokens` → `max_completion_tokens`
  변환은 여기서도 똑같이 하고, 가명화는 하지 않는다.
- `gpt-5.4-mini`는 공용 래퍼 단가표에 없어 래퍼의 비용 상한이 0으로 추정된다. 그래서 실행 단위마다 호출 상한을 걸고,
  비용은 아래 단가로 따로 계산한다. 공용 단가표 추가는 `llm_client.py`가 A·B 공동 합의 파일이라 따로 제안한다.
- `--with-embeddings`: 운영 월간 경로를 임베딩 켬(`text-embedding-3-large`, P1 확정 설정)으로 돌리고, **같은 태깅**을
  임베딩 끔(태그 원-핫) 방식으로도 다시 묶어 채점한다. 태깅이 같으니 두 점수 차이는 묶는 방식 차이다(추가 호출 0회).
- 프롬프트·응답 본문은 남기지 않는다. 결과에는 지표, 문서별 태그 열거형 이름, 토큰·지연만 남는다.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import subprocess
import time
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Sequence

from contracts import ExplanationDoc
from eval_p1_models import EVAL_DIR, load_eval_dataset, score_run, verify_eval_dir_hashes
from llm_client import (
    DEFAULT_EMBEDDING_MODEL,
    DEFAULT_MAX_LLM_RETRIES,
    DEFAULT_TIMEOUT_SECONDS,
    DRY_RUN_CONFIRM_THRESHOLD,
    MODEL_PRICING_PER_1M_USD,
    LLMClient,
)
from reason_tagger_cluster import (
    DEFAULT_DISTANCE_THRESHOLD,
    DEFAULT_MEAN_CENTER,
    TITLED_TAGGING_SYSTEM_PROMPT,
    cluster_reasons,
    run_tagging_and_clustering,
    tag_vectors,
)

MODELS: tuple[str, ...] = ("gpt-4o", "gpt-4o-mini", "gpt-5.4-mini")
# 운영 분석 서버 deployment의 LLM_MAX_TOKENS(12/2 AI/Data 확정)
OPERATING_MAX_TOKENS = 3000
TAGGING_BATCH_SIZE = 10
# 월간 요청은 최대 3회 연속 호출이고 BE 제한은 90초다(12/2 Infra 회신)
MONTHLY_MAX_SERIAL_CALLS = 3
BE_TIMEOUT_SECONDS = 90
# gpt-5.4-mini 단가: infra/k8s/product/ax/production/campus-config.yaml(OpenAI 공개 단가, 백만 토큰당 USD)
PRICES_PER_1M_USD: dict[str, dict[str, Decimal]] = {
    **MODEL_PRICING_PER_1M_USD,
    "gpt-5.4-mini": {"input": Decimal("0.75"), "output": Decimal("4.50")},
}
OUTPUT_PATH = EVAL_DIR / "recorded_runs_model_compare.json"
EMBEDDINGS_OUTPUT_PATH = EVAL_DIR / "recorded_runs_model_compare_embeddings.json"
HOLDOUT_DIR = EVAL_DIR.parent / "p1_eval_holdout_v2"
HOLDOUT_OUTPUT_PATH = HOLDOUT_DIR / "recorded_runs_holdout.json"
# 사전 고정(12/3): 12/2 Infra·AI/Data 결정 조합이다. 세트를 만들기 전에 정했고, 결과를 본 뒤 바꾸면 이 세트는 소진된다.
# 프롬프트 해시는 12/2 비교 측정(recorded_runs_model_compare*.json)과 같다.
HOLDOUT_REGISTRATION: dict[str, Any] = {
    "model": "gpt-5.4-mini",
    "embedding_model": "text-embedding-3-large",
    "max_tokens": 3000,
    "prompt_sha256": "ae8e5e647110f38c4bf02e50a3147410a644e699f36cebafc735b8379944a7ee",
    "distance_threshold": 0.45,
    "mean_center": False,
    "pass_criteria": "공통 F1 >= 0.90, 오탐(FP) == 0, 오병합 == 0",
    "failure_policy": (
        "불합격이면 운영 임베딩 스위치를 켜지 않고, 이 세트는 소진된 것으로 본다. 불합격 원인은 태깅 실패"
        "(정답 그룹 문서의 태그 오류, primary_tag_misses)인지 묶기 실패(태그는 맞는데 오탐·오병합, "
        "common_groups_doc_ids)인지 구분해 결과 PR에 적는다"
    ),
    "error_policy": "API 오류로 채점 전에 멈춘 실행은 결과 파일을 쓰지 않으며 소진으로 보지 않는다(원인 확인 후 재실행)",
    "files_sha256": {
        "monthly_pnl.json": "6cf5b033b0bee3ce2a416abc5dd23ab431369dd557158c4662de76c7af982044",
        "explanations.json": "f2f669f30854500755ac5404159dafb879662398ecfb5ddbe20075ca79a438c9",
        "expected.json": "e6846a9b829dfb16a8f59d51dba1069bb352fb812cce22591b4b21270e0f7b2c",
        "expected_groups.json": "195cee2c6b0c37aed29133abd4a4698b7b77c0205a59cfb9a663b68f782a9e68",
    },
}


class GatewayLikeClient:
    """Gateway처럼 `max_tokens`를 `max_completion_tokens`로 옮겨 보내고, 호출별 지연·추론 토큰을 잰다.

    gpt-5 계열은 `max_tokens`를 받지 않는다(`gateway.py` 같은 변환). 4o 계열도 새 이름을 받으므로 모든 모델에 똑같이 한다.
    """

    def __init__(self, client: Any) -> None:
        self._client = client
        self.calls: list[dict[str, Any]] = []
        self.embedding_tokens = 0
        self.beta = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(parse=self._parse)))
        self.embeddings = SimpleNamespace(create=self._embed)

    def _embed(self, **kwargs: Any) -> Any:
        response = self._client.embeddings.create(**kwargs)
        self.embedding_tokens += int(response.usage.prompt_tokens)
        return response

    def _parse(self, **kwargs: Any) -> Any:
        kwargs["max_completion_tokens"] = kwargs.pop("max_tokens")
        started = time.perf_counter()
        response = self._client.beta.chat.completions.parse(**kwargs)
        usage = response.usage
        details = getattr(usage, "completion_tokens_details", None)
        self.calls.append({
            "seconds": round(time.perf_counter() - started, 2),
            "prompt_tokens": int(usage.prompt_tokens),
            "completion_tokens": int(usage.completion_tokens),
            "reasoning_tokens": int(getattr(details, "reasoning_tokens", 0) or 0),
            "finish_reason": response.choices[0].finish_reason,
        })
        return response


def expected_calls_per_run(doc_count: int, use_embeddings: bool = False) -> int:
    return math.ceil(doc_count / TAGGING_BATCH_SIZE) + (1 if use_embeddings else 0)


def cost_usd(model: str, calls: Sequence[dict[str, Any]], embedding_tokens: int = 0) -> Decimal:
    price = PRICES_PER_1M_USD[model]
    total = sum(
        Decimal(c["prompt_tokens"]) * price["input"] + Decimal(c["completion_tokens"]) * price["output"] for c in calls
    ) + Decimal(embedding_tokens) * PRICES_PER_1M_USD[DEFAULT_EMBEDDING_MODEL]["input"]
    return (total / Decimal(1_000_000)).quantize(Decimal("0.000001"))


def _error_record(exc: Exception) -> dict[str, Any]:
    # 검증 오류 메시지에는 응답 본문이 들어갈 수 있어 종류·상태 코드·파라미터만 남긴다(AGENTS.md 2장 7항)
    return {
        "type": type(exc).__name__,
        "status_code": getattr(exc, "status_code", None),
        "code": getattr(exc, "code", None),
        "param": getattr(exc, "param", None),
    }


def _timing(calls: Sequence[dict[str, Any]]) -> dict[str, Any]:
    max_seconds = max((c["seconds"] for c in calls), default=0.0)
    serial_estimate = round(max_seconds * MONTHLY_MAX_SERIAL_CALLS, 2)
    return {
        "max_call_seconds": max_seconds,
        "run_seconds": round(sum(c["seconds"] for c in calls), 2),
        "monthly_worst_case_seconds": serial_estimate,
        "within_be_timeout": serial_estimate < BE_TIMEOUT_SECONDS,
        "max_completion_tokens_used": max((c["completion_tokens"] for c in calls), default=0),
        "max_reasoning_tokens": max((c["reasoning_tokens"] for c in calls), default=0),
        "truncated_calls": sum(1 for c in calls if c["finish_reason"] == "length"),
    }


def tag_only_groups(docs: Sequence[ExplanationDoc], taggings: Sequence[Any]) -> list[Any]:
    """운영 임베딩 끔 경로(`run_tagging_and_clustering(use_embeddings=False)`)와 같은 묶기. 추가 호출 0회."""
    return cluster_reasons(docs, taggings, tag_vectors(taggings), mean_center=False)


def run_model(
    model: str, docs: Sequence[ExplanationDoc], expected: Sequence[dict[str, Any]], raw_client: Any,
    *, use_embeddings: bool = False,
) -> dict[str, Any]:
    """한 모델로 운영과 같은 월간 태깅·묶기를 1회 돌려 채점한다. 실패는 기록하고 다음 모델로 넘어간다.

    `use_embeddings=True`면 같은 태깅을 임베딩 끔 방식으로도 묶어 `score_tag_only_same_tags`에 남긴다.
    """
    wrapped = GatewayLikeClient(raw_client)
    client = LLMClient(
        llm_model=model,
        max_tokens=OPERATING_MAX_TOKENS,
        max_calls=expected_calls_per_run(len(docs), use_embeddings) * (1 + DEFAULT_MAX_LLM_RETRIES),
        openai_client=wrapped,
    )
    record: dict[str, Any] = {"model": model, "use_embeddings": use_embeddings}
    try:
        # 기록하는 prompt_sha256(_prompt_sha256)과 같은 프롬프트로 재도록 월간 상위 사건 지시는 끈다.
        taggings, groups = run_tagging_and_clustering(docs, client, use_embeddings=use_embeddings, event_hint=False)
    except Exception as exc:  # 모델별 실패(파라미터 거절·길이 초과·스키마 불일치)도 비교 결과다
        taggings, groups = None, None
        record["error"] = _error_record(exc)
    if taggings is not None:
        expected_by_id = {row["doc_id"]: row for row in expected}
        record["score"] = score_run(docs, expected, taggings, groups)
        if use_embeddings:
            record["score_tag_only_same_tags"] = score_run(docs, expected, taggings, tag_only_groups(docs, taggings))
        record["primary_tag_misses"] = sorted(
            t.doc_id for t in taggings if t.primary_tag.name != expected_by_id[t.doc_id]["expected_primary_tag"]
        )
        record["tags"] = {
            t.doc_id: [t.primary_tag.name, t.impact_nature.name, t.needs_followup] for t in taggings
        }
    record.update(
        calls=wrapped.calls, embedding_tokens=wrapped.embedding_tokens, timing=_timing(wrapped.calls),
        estimated_cost_usd=str(cost_usd(model, wrapped.calls, wrapped.embedding_tokens)),
    )
    return record


def _prompt_sha256() -> str:
    return hashlib.sha256(TITLED_TAGGING_SYSTEM_PROMPT.encode("utf-8")).hexdigest()


def check_holdout_registration(output: Path) -> None:
    """확인 세트 1회 실행 전 검사: 아직 실행하지 않았고, 사전 고정 설정·세트 해시가 그대로인지 본다."""
    if output.exists():
        raise ValueError(f"확인 세트 결과가 이미 있습니다(1회만 실행): {output}")
    current = {
        "embedding_model": os.getenv("OPENAI_EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL),
        "max_tokens": OPERATING_MAX_TOKENS,
        "prompt_sha256": _prompt_sha256(),
        "distance_threshold": DEFAULT_DISTANCE_THRESHOLD,
        "mean_center": DEFAULT_MEAN_CENTER,
    }
    changed = sorted(key for key, value in current.items() if HOLDOUT_REGISTRATION[key] != value)
    if changed:
        raise ValueError(f"사전 고정과 달라 확인 세트를 돌리지 않습니다: {changed}")
    verify_eval_dir_hashes(HOLDOUT_DIR, HOLDOUT_REGISTRATION["files_sha256"])


def _git_state() -> dict[str, Any]:
    """결과를 만든 코드 위치: 커밋 SHA와 `ai-data/analysis` 미커밋 변경 여부."""
    def git(*args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=Path(__file__).resolve().parent, capture_output=True, text=True, check=True,
        ).stdout.strip()

    return {"commit": git("rev-parse", "HEAD"), "analysis_dirty": bool(git("status", "--porcelain", "--", "."))}


def dry_run_plan(doc_count: int, models: Sequence[str], repeat: int, use_embeddings: bool = False) -> dict[str, Any]:
    per_run = expected_calls_per_run(doc_count, use_embeddings)
    total = per_run * len(models) * repeat
    return {
        "input_count": doc_count,
        "models": list(models),
        "repeat": repeat,
        "use_embeddings": use_embeddings,
        "expected_calls_per_run": per_run,
        "expected_calls_total": total,
        "requires_confirmation": total > DRY_RUN_CONFIRM_THRESHOLD,
        "max_tokens": OPERATING_MAX_TOKENS,
        "prompt_sha256": _prompt_sha256(),
    }


def _cluster_text(s: dict[str, Any]) -> str:
    return f"공통F1 {s['common_f1']:.2f} 오탐 {s['false_positives']} 오병합 {s['false_merges']} ARI {s['clustering_ari']:.2f}"


def _summary_line(run: dict[str, Any]) -> str:
    if "error" in run:
        return f"{run['model']:<13} 실패 {run['error']['type']} status={run['error']['status_code']}"
    s, t = run["score"], run["timing"]
    line = (
        f"{run['model']:<13} 태그 {s['primary_tag_accuracy']:.2f} 지속성 {s['impact_nature_accuracy']:.2f} "
        f"{'[임베딩] ' if run['use_embeddings'] else ''}{_cluster_text(s)} "
        f"| 최장 {t['max_call_seconds']}s 추론 {t['max_reasoning_tokens']} 완료최대 {t['max_completion_tokens_used']} "
        f"잘림 {t['truncated_calls']} | ${run['estimated_cost_usd']}"
    )
    if "score_tag_only_same_tags" in run:
        line += f"\n{'':<13} 같은 태깅, [태그만] {_cluster_text(run['score_tag_only_same_tags'])}"
    return line


def execute(
    models: Sequence[str], repeat: int, raw_client: Any, eval_dir: Path = EVAL_DIR, *, use_embeddings: bool = False,
) -> dict[str, Any]:
    _, docs, expected = load_eval_dataset(eval_dir)
    runs = [
        run_model(model, docs, expected, raw_client, use_embeddings=use_embeddings)
        for _ in range(repeat) for model in models
    ]
    return {
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "eval_dir": eval_dir.name,
        "plan": dry_run_plan(len(docs), models, repeat, use_embeddings),
        "path": "OpenAI 직접 호출(합성 세트), Gateway와 같은 max_completion_tokens 변환, 가명화 없음, "
                + (f"임베딩 {DEFAULT_EMBEDDING_MODEL}" if use_embeddings else "임베딩 없음"),
        "runs": runs,
    }


def _openai_client() -> Any:
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("OPENAI_API_KEY 환경변수가 없습니다.")
    from openai import OpenAI

    # AGENTS.md 2장: SDK 자동 재시도가 상한을 우회하지 않도록 max_retries=0
    return OpenAI(max_retries=0, timeout=DEFAULT_TIMEOUT_SECONDS)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="운영 모델 비교 측정(P1 개발셋, 기본 드라이런)")
    parser.add_argument("--execute", action="store_true", help="실제 OpenAI API 호출")
    parser.add_argument("--models", nargs="+", choices=MODELS)
    parser.add_argument("--repeat", type=int, default=1, help="모델별 반복 횟수(재현성 확인용)")
    parser.add_argument("--with-embeddings", action="store_true", help="임베딩 켬으로 묶고 같은 태깅을 태그만으로도 채점")
    parser.add_argument("--confirm-over-threshold", action="store_true", help="총 호출 10회 초과 실행 확인")
    parser.add_argument("--holdout", action="store_true", help="확인 세트 v2를 사전 고정 조합으로 1회 실행")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if args.repeat < 1:
        parser.error("--repeat은 1 이상이어야 합니다")
    eval_dir, models, use_embeddings = EVAL_DIR, args.models or list(MODELS), args.with_embeddings
    output = args.output or (EMBEDDINGS_OUTPUT_PATH if use_embeddings else OUTPUT_PATH)
    if args.holdout:
        if args.models not in (None, [HOLDOUT_REGISTRATION["model"]]) or args.repeat != 1 or args.output:
            parser.error(f"--holdout은 사전 고정 모델 {HOLDOUT_REGISTRATION['model']}로 1회만, 공식 경로에만 기록합니다")
        eval_dir, models, use_embeddings = HOLDOUT_DIR, [HOLDOUT_REGISTRATION["model"]], True
        output = HOLDOUT_OUTPUT_PATH
        check_holdout_registration(output)

    _, docs, _ = load_eval_dataset(eval_dir)
    plan = dry_run_plan(len(docs), models, args.repeat, use_embeddings)
    print(json.dumps(plan, ensure_ascii=False, indent=2))
    if not args.execute:
        print("드라이런: API 호출 0회. 실행하려면 --execute")
        return 0
    if plan["requires_confirmation"] and not args.confirm_over_threshold:
        parser.error(f"총 {plan['expected_calls_total']}회는 {DRY_RUN_CONFIRM_THRESHOLD}회를 넘어 --confirm-over-threshold가 필요합니다")

    git_state = _git_state() if args.holdout else None   # 호출 전에 읽어 git 오류로 결과를 잃지 않는다
    report = execute(models, args.repeat, _openai_client(), eval_dir, use_embeddings=use_embeddings)
    if args.holdout:
        if any("error" in run for run in report["runs"]):
            print("\n".join(_summary_line(run) for run in report["runs"]))
            print("API 오류로 채점 전에 멈춰 기록하지 않았습니다(세트 소진 아님). 원인을 확인하고 다시 실행하세요.")
            return 1
        report = {**report, "pre_registration": HOLDOUT_REGISTRATION, "git": git_state}
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for run in report["runs"]:
        print(_summary_line(run))
    print(f"기록: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
