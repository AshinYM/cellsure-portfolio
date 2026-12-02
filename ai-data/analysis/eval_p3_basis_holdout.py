"""P3 계획 근거 유형 확인 세트(`mock_data/p3_basis_eval_holdout/`) 사전 고정 채점기 (담당 B, CELL-192).

사용 규칙 (`AGENTS.md` 4장 4번, 확인 세트 README §4·§5):
- 기본 실행은 드라이런(해시·프롬프트 SHA 검증, API 호출 0회)이며 `--execute` 시에만 1회 실행(소진)한다.
- 호출 방식: 케이스 1건마다 `classify_plan_bases([text], ...)` 1회(24건 = 24회, 배치로 묶지 않음).
  반환 `BasisType` 멤버명을 `expected_basis_type`과 비교하고, `()` 반환 건만 `error_count`에 더한다.
- 실행 전 확인 세트가 아닌 문장 1건으로 API 연결을 확인한다(인증·네트워크 오류로 세트를 소진하지 않기 위함).
  세트 실행 중 OpenAI API 오류가 나면 중단하고 점수를 공개하지 않는다.
- 패키지 경계: `plan_review` 공개 `__all__`만 import한다. 케이스 원문(`text`)과 LLM 응답은 출력하지 않는다.
- 비율은 `Decimal` 소수 넷째 자리 `ROUND_HALF_UP`(`float` 금지).
"""
from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
from decimal import ROUND_HALF_UP, Decimal
import json
import logging
import os
from pathlib import Path
from types import MappingProxyType
from typing import Any

import openai

from eval_p1_models import parse_sha256_manifest, verify_eval_dir_hashes
from llm_client import LLMClient
from plan_review import basis_prompt_sha256, classify_plan_bases

ANALYSIS_DIR = Path(__file__).resolve().parent
HOLDOUT_DIR = ANALYSIS_DIR / "mock_data" / "p3_basis_eval_holdout"
REQUIRED_FILES = ("cases.json", "expected.json")

# PR #574 병합본 MANIFEST.sha256 사전 고정 해시
HOLDOUT_EXPECTED_SHA256: Mapping[str, str] = MappingProxyType({
    "cases.json": "253964ce42f30024775e53d7e2ab07fe9f7026c7e8dd9d9a1b1c5d0a4aeee40a",
    "expected.json": "21e5114d7424c196d007af0e5b32a2f73158b05d4811ee82796f428e549e698c",
})
# 12/1 담당 A 공유·PR #574 README 기록값
EXPECTED_BASIS_PROMPT_SHA256 = "e7dcf35bbd90567e4288c8711287f6fe7b87f23695ddb1af4c6fdfe0d274c76e"
BASIS_MODEL = "gpt-4o-mini"
MAX_RETRIES = 2
HOLDOUT_MAX_CALLS = 24 * (1 + MAX_RETRIES)
PREFLIGHT_TEXT = "내년 원달러 환율이 완만히 하락할 것이라는 전망을 원가 계획에 반영했습니다."

PASS_MIN_FACT_BINARY_ACCURACY = Decimal("0.9000")
PASS_MIN_TYPE_ACCURACY = Decimal("0.8000")
_Q = Decimal("0.0001")
BASIS_NAMES = (
    "FACT_CONTRACT", "FACT_FIXED_COST", "FACT_CALENDAR",
    "ASSUMPTION_DEMAND", "ASSUMPTION_PRICE", "ASSUMPTION_COST", "ASSUMPTION_MACRO",
)


class _WarningCollector(logging.Handler):
    """`basis_classifier`의 실패 warning(실패 종류·배치 크기·예외 클래스명, 원문 없음)을 모은다."""

    def __init__(self) -> None:
        super().__init__(level=logging.WARNING)
        self.error_types: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.error_types.append(record.getMessage())


def _is_api_error(message: str) -> bool:
    cls = getattr(openai, message.rpartition("error_type=")[2].strip(), None)
    return isinstance(cls, type) and issubclass(cls, openai.APIError)


def _ratio(num: int, den: int) -> Decimal:
    return (Decimal(num) / Decimal(den)).quantize(_Q, rounding=ROUND_HALF_UP) if den else Decimal("0.0000")


def _load_holdout() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if parse_sha256_manifest(HOLDOUT_DIR / "MANIFEST.sha256") != dict(HOLDOUT_EXPECTED_SHA256):
        raise ValueError("MANIFEST.sha256가 사전 고정 해시와 다릅니다")
    verify_eval_dir_hashes(HOLDOUT_DIR, HOLDOUT_EXPECTED_SHA256, required_files=REQUIRED_FILES)
    cases = json.loads((HOLDOUT_DIR / "cases.json").read_text(encoding="utf-8"))
    expected = json.loads((HOLDOUT_DIR / "expected.json").read_text(encoding="utf-8"))
    if [c["case_id"] for c in cases] != [e["case_id"] for e in expected]:
        raise ValueError("cases.json과 expected.json의 case_id 순서가 다릅니다")
    return cases, expected


def _make_client() -> LLMClient:
    return LLMClient(
        llm_model=BASIS_MODEL, max_calls=HOLDOUT_MAX_CALLS, max_retries=MAX_RETRIES,
        timeout_seconds=30, max_tokens=2000,
    )


def _classify_one(text: str, client: LLMClient, collector: _WarningCollector) -> tuple[str | None, str | None]:
    """(예측 멤버명, API 오류명)을 돌려준다. API 오류면 세트 실행을 중단해야 한다."""
    before = len(collector.error_types)
    result = classify_plan_bases([text], client, model=BASIS_MODEL)
    new_errors = collector.error_types[before:]
    api_errors = [e for e in new_errors if _is_api_error(e)]
    if api_errors:
        return None, api_errors[0].rpartition("error_type=")[2]
    return (result[0].name if len(result) == 1 else None), None


def _per_label(rows: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for name in BASIS_NAMES:
        tp = sum(1 for r in rows if r["expected"] == name and r["predicted"] == name)
        fp = sum(1 for r in rows if r["expected"] != name and r["predicted"] == name)
        fn = sum(1 for r in rows if r["expected"] == name and r["predicted"] != name)
        out[name] = {"tp": tp, "fp": fp, "fn": fn,
                     "precision": str(_ratio(tp, tp + fp)), "recall": str(_ratio(tp, tp + fn))}
    return out


def _score(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    is_fact = lambda name: name is not None and name.startswith("FACT_")  # noqa: E731
    error_count = sum(1 for r in rows if r["predicted"] is None)
    fact_hits = sum(1 for r in rows if r["predicted"] is not None and is_fact(r["predicted"]) == r["expected_is_fact"])
    type_hits = sum(1 for r in rows if r["predicted"] == r["expected"])
    fact_total = sum(1 for r in rows if r["expected_is_fact"])
    fact_recalled = sum(1 for r in rows if r["expected_is_fact"] and is_fact(r["predicted"]))
    fact_acc, type_acc = _ratio(fact_hits, n), _ratio(type_hits, n)
    return {
        "total_cases": n, "error_count": error_count,
        "fact_binary_accuracy": str(fact_acc), "fact_binary_hits": f"{fact_hits}/{n}",
        "type_accuracy": str(type_acc), "type_hits": f"{type_hits}/{n}",
        "fact_recall": str(_ratio(fact_recalled, fact_total)), "fact_recall_hits": f"{fact_recalled}/{fact_total}",
        "passed": error_count == 0 and fact_acc >= PASS_MIN_FACT_BINARY_ACCURACY and type_acc >= PASS_MIN_TYPE_ACCURACY,
        "per_label": _per_label(rows),
        "failed_cases": [dict(r) for r in rows if r["predicted"] != r["expected"]],
    }


def _usage(client: LLMClient) -> dict[str, Any]:
    u = client.usage_summary()
    return {"llm_model": u.llm_model, "calls": u.calls, "prompt_tokens": u.prompt_tokens,
            "completion_tokens": u.completion_tokens, "estimated_cost_usd": str(u.estimated_cost_usd)}


def _run_cases(cases, expected, client: LLMClient, collector: _WarningCollector):
    rows: list[dict[str, Any]] = []
    for case, exp in zip(cases, expected, strict=True):
        predicted, api_error = _classify_one(case["text"], client, collector)
        if api_error is not None:
            return rows, f"api_error:{api_error}"
        rows.append({"case_id": exp["case_id"], "category": exp["category"], "expected": exp["expected_basis_type"],
                     "expected_is_fact": exp["expected_is_fact"], "predicted": predicted})
    return rows, None


def evaluate_holdout(*, execute: bool = False, client: LLMClient | None = None,
                     preflight_client: LLMClient | None = None) -> dict[str, Any]:
    """확인 세트를 해시·프롬프트 SHA로 검증한 뒤 드라이런 또는 1회 실행 채점한다."""
    cases, expected = _load_holdout()
    prompt_sha = basis_prompt_sha256()
    head = {"hash_verified": True, "cases_count": len(cases), "basis_model": BASIS_MODEL,
            "basis_prompt_sha256": prompt_sha, "basis_prompt_sha256_matches": prompt_sha == EXPECTED_BASIS_PROMPT_SHA256,
            "max_calls_cap": HOLDOUT_MAX_CALLS, "max_retries": MAX_RETRIES}
    if not execute:
        return {"mode": "dry-run", **head}
    if prompt_sha != EXPECTED_BASIS_PROMPT_SHA256:
        raise ValueError("근거 분류 프롬프트 SHA-256이 사전 고정값과 다릅니다")
    if client is None and not os.getenv("OPENAI_API_KEY", "").strip():
        raise ValueError("OPENAI_API_KEY 환경변수가 설정되지 않았습니다")
    collector = _WarningCollector()
    logging.getLogger("plan_review.basis_classifier").addHandler(collector)
    pre = preflight_client or _make_client()
    if len(classify_plan_bases([PREFLIGHT_TEXT], pre, model=BASIS_MODEL)) != 1:
        raise RuntimeError(f"사전 연결 확인 실패(확인 세트 미사용): {collector.error_types[-1:]}")
    collector.error_types.clear()
    main_client = client or _make_client()
    main_client.check_dry_run(len(cases), HOLDOUT_MAX_CALLS, confirm_over_threshold=True)
    rows, aborted = _run_cases(cases, expected, main_client, collector)
    usage = {"preflight": _usage(pre), "holdout": _usage(main_client)}
    if aborted is not None:
        return {"mode": "execute", **head, "aborted_reason": aborted, "scores_withheld": True,
                "evaluated_cases": len(rows), "usage": usage}
    return {"mode": "execute", **head, "aborted_reason": None, **_score(rows), "usage": usage}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="P3 근거 유형 확인 세트 채점기 (기본 드라이런)")
    parser.add_argument("--execute", action="store_true", help="실제 OpenAI API 1회 실행 후 채점 (소진)")
    parser.add_argument("--output", type=Path, help="결과 JSON 저장 경로")
    args = parser.parse_args(argv)
    report = evaluate_holdout(execute=args.execute)
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
