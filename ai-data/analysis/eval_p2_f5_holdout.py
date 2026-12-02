"""P2 F5 확인 세트(`mock_data/p2_f5_eval_holdout/`) 사전 고정 채점 스크립트 (담당 A, CELL-207).

운영 원칙(`AGENTS.md` 4장 4번 · `mock_data/p2_f5_eval_holdout/README.md`):
- 본 스크립트는 `README.md`의 필드 스키마 표와 `MANIFEST.sha256`만 보고 작성하며,
  커밋으로 사전 고정한 뒤 딱 1회만 실행한다(실행 후 소진).
- 기본 동작은 `--dry-run`이며, `--execute`를 명시하지 않으면 실제 OpenAI API를 절대 호출하지 않는다.
- 확인 세트 2개 파일의 SHA-256(`HOLDOUT_EXPECTED_SHA256`)과 라벨링 프롬프트 SHA-256
  (`EXPECTED_LABELING_PROMPT_SHA256`)을 사전 고정하여 실행 전 변조를 차단한다.
- 실행 결과에는 라벨링 프롬프트·Few-shot SHA-256과
  "확인 세트 제작자(담당 B)와 라벨링 구현자(담당 B)가 같음" 한계를 함께 기록한다.
- 보안 규칙(`AGENTS.md` 2장 7항): 소명 원문·응답 본문·예외 메시지는 로그/출력에 남기지 않고
  `case_id`·지표·예외 클래스명·사용량 요약만 출력한다.
"""
from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
from types import MappingProxyType
from typing import Any

import openai

from contracts import AmountDirection, AmountUnit, MentionedAmountItem, ReconciliationSummary, SheetType
from eval_p1_models import parse_sha256_manifest, verify_eval_dir_hashes
from llm_client import DEFAULT_LLM_MODEL, DEFAULT_MAX_LLM_RETRIES, LLMBudgetExceeded, LLMClient
from reconcile import LabelingProtocolError, prompt_and_fewshot_sha256, reconcile_explanation

HOLDOUT_DIR = Path(__file__).resolve().parent / "mock_data" / "p2_f5_eval_holdout"
REQUIRED_FILES: tuple[str, ...] = ("cases.json", "expected.json")
LIMITATION_NOTE = "확인 세트 제작자(담당 B)와 라벨링 구현자(담당 B)가 동일함"
HOLDOUT_CASE_COUNT = 18
HOLDOUT_MAX_LLM_CALLS = HOLDOUT_CASE_COUNT * (1 + DEFAULT_MAX_LLM_RETRIES)  # 18 * (1 + 2) = 54
EXPECTED_LABELING_PROMPT_SHA256 = "26dc7b59ac6ca28e8b704b9e81919f7fe888cc62e81202e2e04f8e2bdb266077"

# PR #426 MANIFEST.sha256 기준 사전 고정 해시 (데이터·MANIFEST 동시 변조 차단)
HOLDOUT_EXPECTED_SHA256: Mapping[str, str] = MappingProxyType({
    "cases.json": "c2bc24e0e1d26e51bb474c952ebfde7b25ff9968d91b136f409f4a4a94469350",
    "expected.json": "cf09d0881c0f78af445b10b19d9a56827ab4e3219a3dd51902ef8bf313018af0",
})


@dataclass(frozen=True)
class CaseScore:
    case_id: str
    passed: bool
    mismatched_fields: tuple[str, ...]
    leaf_count_match: bool
    subtotal_count_match: bool
    llm_calls: int
    expect_llm_calls_zero: bool


def _count_leaf_and_subtotal(items: Sequence[MentionedAmountItem]) -> tuple[int, int]:
    leaf = sum(
        1 for item in items
        if (not item.is_duplicate_or_subtotal)
        and item.direction is not AmountDirection.NEUTRAL
        and item.unit not in (AmountUnit.PERCENT, AmountUnit.UNKNOWN)
    )
    subtotal = sum(1 for item in items if item.is_duplicate_or_subtotal)
    return leaf, subtotal


def _score_case(
    items: Sequence[MentionedAmountItem],
    summary: ReconciliationSummary,
    expected: Mapping[str, Any],
    *,
    case_calls: int,
) -> CaseScore:
    expect_zero = bool(expected["expect_llm_calls_zero"])
    checks = {
        "status": summary.status.value == expected["status"],
        "explained_sum": summary.explained_sum == expected["explained_sum"],
        "unexplained_gap": summary.unexplained_gap == expected["unexplained_gap"],
        "is_range_match": summary.is_range_match is expected["is_range_match"],
        "has_approximate_item": summary.has_approximate_item is expected["has_approximate_item"],
        "explained_min_krw_thousand": (
            summary.explained_min_krw_thousand == expected["explained_min_krw_thousand"]
        ),
        "explained_max_krw_thousand": (
            summary.explained_max_krw_thousand == expected["explained_max_krw_thousand"]
        ),
        "expected_unit_rejection_count": (
            len(summary.unit_check_rejections) == expected["expected_unit_rejection_count"]
        ),
        "expected_percent_reference_count": (
            len(summary.percent_reference_items) == expected["expected_percent_reference_count"]
        ),
        "expect_sign_direction_conflict": (
            summary.sign_direction_conflict is expected["expect_sign_direction_conflict"]
        ),
        "expect_llm_calls_zero": (not expect_zero) or (case_calls == 0),
    }
    mismatched = tuple(field for field, ok in checks.items() if not ok)
    leaf_count, subtotal_count = _count_leaf_and_subtotal(items)
    return CaseScore(
        case_id=str(expected["case_id"]),
        passed=len(mismatched) == 0,
        mismatched_fields=mismatched,
        leaf_count_match=leaf_count == expected["expected_leaf_count"],
        subtotal_count_match=subtotal_count == expected["expected_subtotal_count"],
        llm_calls=case_calls,
        expect_llm_calls_zero=expect_zero,
    )


def _load_holdout_inputs(
    eval_dir: Path,
    *,
    expected_sha256: Mapping[str, str],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    manifest = parse_sha256_manifest(eval_dir / "MANIFEST.sha256")
    if manifest != dict(expected_sha256):
        raise ValueError("MANIFEST.sha256가 사전 고정 해시(HOLDOUT_EXPECTED_SHA256)와 다릅니다")
    verify_eval_dir_hashes(eval_dir, expected_sha256, required_files=REQUIRED_FILES)
    cases = json.loads((eval_dir / "cases.json").read_text(encoding="utf-8"))
    expected = json.loads((eval_dir / "expected.json").read_text(encoding="utf-8"))
    if len(cases) != len(expected):
        raise ValueError(f"cases({len(cases)})와 expected({len(expected)}) 건수가 다릅니다")
    return cases, expected


def _error_score(exp: Mapping[str, Any], tag: str, case_calls: int) -> CaseScore:
    return CaseScore(
        case_id=str(exp["case_id"]),
        passed=False,
        mismatched_fields=(tag,),
        leaf_count_match=False,
        subtotal_count_match=False,
        llm_calls=case_calls,
        expect_llm_calls_zero=bool(exp["expect_llm_calls_zero"]),
    )


def _score_all_cases(
    cases: Sequence[Mapping[str, Any]],
    expected: Sequence[Mapping[str, Any]],
    client: LLMClient,
) -> tuple[list[CaseScore], str | None]:
    scores: list[CaseScore] = []
    for case, exp in zip(cases, expected, strict=True):
        if case["case_id"] != exp["case_id"]:
            raise ValueError(f"case_id 순서 불일치: {case['case_id']} != {exp['case_id']}")
        calls_before = client.usage_summary().calls
        try:
            items, summary = reconcile_explanation(
                case["text"],
                case["target_gap_krw_thousand"],
                client,
                account_name=case["account_name"],
                sheet_type=SheetType(case["sheet_type"]),
                enable_logic_defects=False,
            )
        except LLMBudgetExceeded as exc:
            return scores, type(exc).__name__
        except LabelingProtocolError as exc:
            if isinstance(exc.__cause__, openai.APIError):
                return scores, f"api_error:{type(exc.__cause__).__name__}"
            scores.append(_error_score(exp, f"protocol_error:{exc.code}", client.usage_summary().calls - calls_before))
            continue
        except Exception as exc:
            scores.append(_error_score(exp, f"error:{type(exc).__name__}", client.usage_summary().calls - calls_before))
            continue
        scores.append(_score_case(items, summary, exp, case_calls=client.usage_summary().calls - calls_before))
    return scores, None


def _build_execute_report(
    *,
    scores: Sequence[CaseScore],
    total_cases: int,
    aborted_reason: str | None,
    llm_model: str,
    prompt_hash: str,
    client: LLMClient,
) -> dict[str, Any]:
    usage = client.usage_summary()
    usage_dict = {
        "llm_model": usage.llm_model, "calls": usage.calls,
        "prompt_tokens": usage.prompt_tokens, "completion_tokens": usage.completion_tokens,
        "estimated_cost_usd": str(usage.estimated_cost_usd),
    }
    if aborted_reason is not None:
        return {
            "mode": "execute", "aborted_reason": aborted_reason,
            "evaluated_cases": len(scores), "total_cases": total_cases,
            "prompt_sha256": prompt_hash, "scores_withheld": True,
            "usage": usage_dict,
        }
    passed_count = sum(1 for s in scores if s.passed)
    zero_expected = [s for s in scores if s.expect_llm_calls_zero]
    zero_ok = sum(1 for s in zero_expected if s.llm_calls == 0)
    leaf_ok = sum(1 for s in scores if s.leaf_count_match)
    subtotal_ok = sum(1 for s in scores if s.subtotal_count_match)
    return {
        "mode": "execute", "hash_verified": True, "llm_model": llm_model,
        "prompt_sha256": prompt_hash, "prompt_sha256_matches": True,
        "limitation_note": LIMITATION_NOTE, "aborted_reason": None,
        "total_cases": total_cases, "evaluated_cases": len(scores),
        "passed_cases": passed_count, "accuracy": f"{passed_count}/{total_cases}",
        "llm_calls_zero_ok": f"{zero_ok}/{len(zero_expected)}",
        "leaf_count_exact_match": f"{leaf_ok}/{len(scores)}",
        "subtotal_count_exact_match": f"{subtotal_ok}/{len(scores)}",
        "failed_cases": [asdict(s) for s in scores if not s.passed],
        "usage": usage_dict,
    }


def evaluate_holdout(
    eval_dir: Path = HOLDOUT_DIR,
    *,
    expected_sha256: Mapping[str, str] = HOLDOUT_EXPECTED_SHA256,
    expected_prompt_sha256: str = EXPECTED_LABELING_PROMPT_SHA256,
    llm_model: str = DEFAULT_LLM_MODEL,
    execute: bool = False,
    llm_client: LLMClient | None = None,
) -> dict[str, Any]:
    """확인 세트를 사전 고정 해시·프롬프트 SHA로 검증한 뒤 드라이런 또는 1회 실행 채점한다."""
    if execute and llm_client is None and not os.getenv("OPENAI_API_KEY", "").strip():
        raise ValueError("OPENAI_API_KEY 환경변수가 설정되지 않았습니다")
    cases, expected = _load_holdout_inputs(eval_dir, expected_sha256=expected_sha256)
    prompt_hash = prompt_and_fewshot_sha256()
    prompt_matches = prompt_hash == expected_prompt_sha256
    if not execute:
        return {
            "mode": "dry-run", "hash_verified": True, "cases_count": len(cases),
            "llm_model": llm_model,
            "min_api_calls_upper_bound": len(cases),
            "max_llm_calls_cap": HOLDOUT_MAX_LLM_CALLS,
            "prompt_sha256": prompt_hash, "prompt_sha256_matches": prompt_matches,
            "limitation_note": LIMITATION_NOTE,
        }

    if not prompt_matches:
        raise ValueError("라벨링 프롬프트 SHA-256이 사전 고정 해시(EXPECTED_LABELING_PROMPT_SHA256)와 다릅니다")
    client = llm_client or LLMClient(llm_model=llm_model, max_calls=HOLDOUT_MAX_LLM_CALLS)
    required_cap = len(cases) * (1 + client.max_retries)
    if required_cap > client.max_calls:
        raise ValueError(f"LLM 호출 상한 부족: 필요 최대 호출({required_cap}) > max_calls({client.max_calls})")
    client.check_dry_run(len(cases), required_cap, confirm_over_threshold=True)
    scores, aborted_reason = _score_all_cases(cases, expected, client)
    return _build_execute_report(
        scores=scores, total_cases=len(cases), aborted_reason=aborted_reason,
        llm_model=llm_model, prompt_hash=prompt_hash, client=client,
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="P2 F5 확인 세트 채점 스크립트 (기본 --dry-run)")
    parser.add_argument("--execute", action="store_true", help="실제 OpenAI API 1회 실행 후 채점 (소진)")
    parser.add_argument("--llm-model", default=DEFAULT_LLM_MODEL)
    args = parser.parse_args(argv)

    report = evaluate_holdout(
        eval_dir=HOLDOUT_DIR,
        expected_sha256=HOLDOUT_EXPECTED_SHA256,
        llm_model=args.llm_model,
        execute=args.execute,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
