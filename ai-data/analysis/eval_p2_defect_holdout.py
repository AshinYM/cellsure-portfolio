"""P2 논리 결함·회수시점 확인 세트(`mock_data/p2_defect_eval_holdout/`) 사전 고정 채점기 (담당 A, CELL-207).

사용 규칙 (`AGENTS.md` 2장·4장 3~4번):
- 기본 실행은 `--dry-run`(해시·프롬프트 SHA 검증, API 호출 0회)이며 `--execute` 시에만 1회 실행(소진)한다.
- 패키지 경계 준수: `reconcile` 공개 `__all__`(`reconcile_explanation`, `LabelingProtocolError`,
  `prompt_and_fewshot_sha256`, `defect_prompt_sha256`)만 import한다(`reconcile.*` 직접 import 금지).
- 소명 원문(`text`)과 LLM 응답 본문은 출력·로그에 절대 남기지 않는다.
- 모든 F1·Precision·Recall 지표는 `Decimal`(소수 넷째 자리 `ROUND_HALF_UP`)로 계산한다(`float` 금지).
- 사전 고정 합격 기준 (`03` 문서 §4.2): 전체 3종 결함 Micro-F1 >= 0.90.
"""
from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from decimal import ROUND_HALF_UP, Decimal
import json
import os
from pathlib import Path
from types import MappingProxyType
from typing import Any

import openai

from contracts import SheetType
from eval_p1_models import parse_sha256_manifest, verify_eval_dir_hashes
from llm_client import DEFAULT_LLM_MODEL, LLMBudgetExceeded, LLMClient
from reconcile import (
    LabelingProtocolError,
    defect_prompt_sha256,
    prompt_and_fewshot_sha256,
    reconcile_explanation,
)

ANALYSIS_DIR = Path(__file__).resolve().parent
HOLDOUT_DIR = ANALYSIS_DIR / "mock_data" / "p2_defect_eval_holdout"
REQUIRED_FILES = ("cases.json", "expected.json")

# 2026-11-30 제작 시점 MANIFEST.sha256 사전 고정 해시
HOLDOUT_EXPECTED_SHA256: Mapping[str, str] = MappingProxyType({
    "cases.json": "82e61db0b8b3f3c64a20543834ddda23a3360ce679cc250e95dd68eef2183305",
    "expected.json": "19e53be7a811eecba02b898135a2db2717c7ace991d483d43336a93e023b9044",
})

# PR #449(labeling) · PR #474(defect_detector) 고정 프롬프트 SHA-256
EXPECTED_LABELING_PROMPT_SHA256 = "26dc7b59ac6ca28e8b704b9e81919f7fe888cc62e81202e2e04f8e2bdb266077"
EXPECTED_DEFECT_PROMPT_SHA256 = "e17e5306a1925958a59beeb897444772321e41b8ebfab6de244e09549debdc82"

DEFAULT_DEFECT_MODEL = "gpt-4o-mini"
DEFECT_CLIENT_MAX_TOKENS = 256
DEFECT_CLIENT_TIMEOUT_SECONDS = 15

# 24건 * (1 + MAX_LLM_RETRIES=2) = 72 상한 (실제 호출: 라벨링 약 10회 + 결함 24회)
HOLDOUT_MAX_LABELING_CALLS = 72
HOLDOUT_MAX_DEFECT_CALLS = 72

PASS_CRITERIA_MIN_MICRO_F1 = Decimal("0.90")
_F1_QUANT = Decimal("0.0001")
_ZERO = Decimal("0")
_ONE = Decimal("1")
_TWO = Decimal("2")

ALL_DEFECT_CODES: tuple[str, ...] = (
    "동어반복_단순재진술",
    "원인불명_추상표현",
    "MISSING_RECOVERY_MONTH",
)
LOGIC_DEFECT_CODES: tuple[str, ...] = (
    "동어반복_단순재진술",
    "원인불명_추상표현",
)
_QUESTION_PREFIX_TO_DEFECT: tuple[tuple[str, str], ...] = (
    ("[원인 보완]", "동어반복_단순재진술"),
    ("[구체화 요청]", "원인불명_추상표현"),
    ("[이연 시점]", "MISSING_RECOVERY_MONTH"),
)


@dataclass(frozen=True)
class DefectCaseScore:
    case_id: str
    expected_defects: tuple[str, ...]
    predicted_defects: tuple[str, ...]
    exact_match: bool
    labeling_calls: int
    defect_calls: int
    error: str | None = None


def _extract_predicted_defects(followup_questions: Sequence[str]) -> tuple[str, ...]:
    predicted: list[str] = []
    for prefix, code in _QUESTION_PREFIX_TO_DEFECT:
        if any(q.startswith(prefix) for q in followup_questions):
            predicted.append(code)
    return tuple(predicted)


def _compute_prf(tp: int, fp: int, fn: int) -> dict[str, Any]:
    if tp == 0 and fp == 0 and fn == 0:
        return {"tp": 0, "fp": 0, "fn": 0, "precision": "1.0000", "recall": "1.0000", "f1": "1.0000"}
    precision = (Decimal(tp) / Decimal(tp + fp)).quantize(_F1_QUANT, rounding=ROUND_HALF_UP) if (tp + fp) else _ZERO
    recall = (Decimal(tp) / Decimal(tp + fn)).quantize(_F1_QUANT, rounding=ROUND_HALF_UP) if (tp + fn) else _ZERO
    denom = precision + recall
    f1 = (_TWO * precision * recall / denom).quantize(_F1_QUANT, rounding=ROUND_HALF_UP) if denom else _ZERO
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": f"{precision:.4f}",
        "recall": f"{recall:.4f}",
        "f1": f"{f1:.4f}",
    }


def _aggregate_metrics(
    scores: Sequence[DefectCaseScore],
    target_codes: Sequence[str],
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    per_code: dict[str, dict[str, Any]] = {}
    total_tp = total_fp = total_fn = 0
    for code in target_codes:
        tp = fp = fn = 0
        for s in scores:
            exp_has = code in s.expected_defects
            pred_has = code in s.predicted_defects
            if exp_has and pred_has:
                tp += 1
            elif not exp_has and pred_has:
                fp += 1
            elif exp_has and not pred_has:
                fn += 1
        per_code[code] = _compute_prf(tp, fp, fn)
        total_tp += tp
        total_fp += fp
        total_fn += fn
    return _compute_prf(total_tp, total_fp, total_fn), per_code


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


def _usage_dict(client: LLMClient) -> dict[str, Any]:
    usage = client.usage_summary()
    return {
        "llm_model": usage.llm_model,
        "calls": usage.calls,
        "prompt_tokens": usage.prompt_tokens,
        "completion_tokens": usage.completion_tokens,
        "estimated_cost_usd": str(usage.estimated_cost_usd),
    }


def _error_case_score(
    case_id: str,
    exp_defects: tuple[str, ...],
    lbl_calls: int,
    def_calls: int,
    error: str,
) -> DefectCaseScore:
    return DefectCaseScore(
        case_id=case_id, expected_defects=exp_defects, predicted_defects=(),
        exact_match=False, labeling_calls=lbl_calls, defect_calls=def_calls, error=error,
    )


def _score_single_case(
    case: Mapping[str, Any],
    exp: Mapping[str, Any],
    labeling_client: LLMClient,
    defect_client: LLMClient,
    defect_model: str,
) -> tuple[DefectCaseScore | None, str | None]:
    exp_defects = tuple(exp["expected_defects"])
    lbl_before = labeling_client.usage_summary().calls
    def_before = defect_client.usage_summary().calls
    try:
        _, summary = reconcile_explanation(
            case["text"],
            case["target_gap_krw_thousand"],
            labeling_client,
            account_name=case["account_name"],
            sheet_type=SheetType(case["sheet_type"]),
            enable_logic_defects=True,
            defect_llm_client=defect_client,
            defect_model=defect_model,
        )
    except LLMBudgetExceeded as exc:
        return None, type(exc).__name__
    except LabelingProtocolError as exc:
        if isinstance(exc.__cause__, openai.APIError):
            return None, f"api_error:{type(exc.__cause__).__name__}"
        return _error_case_score(
            str(exp["case_id"]), exp_defects,
            labeling_client.usage_summary().calls - lbl_before,
            defect_client.usage_summary().calls - def_before,
            f"protocol_error:{exc.code}",
        ), None
    except openai.APIError as exc:
        return None, f"api_error:{type(exc).__name__}"
    except Exception as exc:
        return _error_case_score(
            str(exp["case_id"]), exp_defects,
            labeling_client.usage_summary().calls - lbl_before,
            defect_client.usage_summary().calls - def_before,
            f"error:{type(exc).__name__}",
        ), None
    pred = _extract_predicted_defects(summary.followup_questions)
    return DefectCaseScore(
        case_id=str(exp["case_id"]), expected_defects=exp_defects, predicted_defects=pred,
        exact_match=set(pred) == set(exp_defects),
        labeling_calls=labeling_client.usage_summary().calls - lbl_before,
        defect_calls=defect_client.usage_summary().calls - def_before,
    ), None


def _score_all_cases(
    cases: Sequence[Mapping[str, Any]],
    expected: Sequence[Mapping[str, Any]],
    labeling_client: LLMClient,
    defect_client: LLMClient,
    defect_model: str,
) -> tuple[list[DefectCaseScore], str | None]:
    scores: list[DefectCaseScore] = []
    for case, exp in zip(cases, expected, strict=True):
        if case["case_id"] != exp["case_id"]:
            raise ValueError(f"case_id 순서 불일치: {case['case_id']} != {exp['case_id']}")
        score, aborted = _score_single_case(case, exp, labeling_client, defect_client, defect_model)
        if aborted is not None:
            return scores, aborted
        assert score is not None
        scores.append(score)
    return scores, None


def _build_execute_report(
    *,
    scores: Sequence[DefectCaseScore],
    total_cases: int,
    aborted_reason: str | None,
    labeling_model: str,
    defect_model: str,
    labeling_hash: str,
    defect_hash: str,
    labeling_client: LLMClient,
    defect_client: LLMClient,
) -> dict[str, Any]:
    usage = {
        "labeling": _usage_dict(labeling_client),
        "defect": _usage_dict(defect_client),
        "total_estimated_cost_usd": str(
            labeling_client.usage_summary().estimated_cost_usd + defect_client.usage_summary().estimated_cost_usd
        ),
    }
    if aborted_reason is not None:
        return {
            "mode": "execute", "aborted_reason": aborted_reason, "scores_withheld": True,
            "evaluated_cases": len(scores), "total_cases": total_cases,
            "labeling_prompt_sha256": labeling_hash, "defect_prompt_sha256": defect_hash,
            "usage": usage,
        }
    overall_micro, per_defect = _aggregate_metrics(scores, ALL_DEFECT_CODES)
    logic2_micro, _ = _aggregate_metrics(scores, LOGIC_DEFECT_CODES)
    exact_hits = sum(1 for s in scores if s.exact_match)
    error_count = sum(1 for s in scores if s.error is not None)
    overall_f1 = Decimal(overall_micro["f1"])
    return {
        "mode": "execute", "hash_verified": True, "aborted_reason": None,
        "labeling_model": labeling_model, "defect_model": defect_model,
        "labeling_prompt_sha256": labeling_hash, "labeling_prompt_sha256_matches": True,
        "defect_prompt_sha256": defect_hash, "defect_prompt_sha256_matches": True,
        "pass_criteria_min_micro_f1": str(PASS_CRITERIA_MIN_MICRO_F1),
        "passed": error_count == 0 and overall_f1 >= PASS_CRITERIA_MIN_MICRO_F1,
        "total_cases": total_cases, "evaluated_cases": len(scores), "error_count": error_count,
        "exact_match": f"{exact_hits}/{total_cases}",
        "overall_micro_f1": overall_micro["f1"],
        "overall_micro": overall_micro,
        "logic_2_micro_f1": logic2_micro["f1"],
        "logic_2_micro": logic2_micro,
        "per_defect": per_defect,
        "failed_cases": [asdict(s) for s in scores if not s.exact_match],
        "usage": usage,
    }


def _prepare_clients(
    cases_count: int,
    *,
    labeling_model: str,
    defect_model: str,
    labeling_llm_client: LLMClient | None,
    defect_llm_client: LLMClient | None,
) -> tuple[LLMClient, LLMClient]:
    lbl = labeling_llm_client or LLMClient(llm_model=labeling_model, max_calls=HOLDOUT_MAX_LABELING_CALLS)
    dfc = defect_llm_client or LLMClient(
        llm_model=defect_model,
        max_tokens=DEFECT_CLIENT_MAX_TOKENS,
        timeout_seconds=DEFECT_CLIENT_TIMEOUT_SECONDS,
        max_calls=HOLDOUT_MAX_DEFECT_CALLS,
    )
    req_lbl = cases_count * (1 + lbl.max_retries)
    req_def = cases_count * (1 + dfc.max_retries)
    if req_lbl > lbl.max_calls:
        raise ValueError(f"라벨링 LLM 호출 상한 부족: 필요({req_lbl}) > max_calls({lbl.max_calls})")
    if req_def > dfc.max_calls:
        raise ValueError(f"결함 판정 LLM 호출 상한 부족: 필요({req_def}) > max_calls({dfc.max_calls})")
    lbl.check_dry_run(cases_count, req_lbl, confirm_over_threshold=True)
    dfc.check_dry_run(cases_count, req_def, confirm_over_threshold=True)
    return lbl, dfc


def evaluate_holdout(
    eval_dir: Path = HOLDOUT_DIR,
    *,
    expected_sha256: Mapping[str, str] = HOLDOUT_EXPECTED_SHA256,
    expected_labeling_prompt_sha256: str = EXPECTED_LABELING_PROMPT_SHA256,
    expected_defect_prompt_sha256: str = EXPECTED_DEFECT_PROMPT_SHA256,
    labeling_model: str = DEFAULT_LLM_MODEL,
    defect_model: str = DEFAULT_DEFECT_MODEL,
    execute: bool = False,
    labeling_llm_client: LLMClient | None = None,
    defect_llm_client: LLMClient | None = None,
) -> dict[str, Any]:
    """결함 확인 세트를 사전 고정 해시·프롬프트 SHA로 검증한 뒤 드라이런 또는 1회 실행 채점한다."""
    needs_key = execute and (labeling_llm_client is None or defect_llm_client is None)
    if needs_key and not os.getenv("OPENAI_API_KEY", "").strip():
        raise ValueError("OPENAI_API_KEY 환경변수가 설정되지 않았습니다")
    cases, expected = _load_holdout_inputs(eval_dir, expected_sha256=expected_sha256)
    lbl_hash, def_hash = prompt_and_fewshot_sha256(), defect_prompt_sha256()
    lbl_ok, def_ok = lbl_hash == expected_labeling_prompt_sha256, def_hash == expected_defect_prompt_sha256
    if not execute:
        return {
            "mode": "dry-run", "hash_verified": True, "cases_count": len(cases),
            "labeling_model": labeling_model, "defect_model": defect_model,
            "max_labeling_calls_cap": HOLDOUT_MAX_LABELING_CALLS,
            "max_defect_calls_cap": HOLDOUT_MAX_DEFECT_CALLS,
            "labeling_prompt_sha256": lbl_hash, "labeling_prompt_sha256_matches": lbl_ok,
            "defect_prompt_sha256": def_hash, "defect_prompt_sha256_matches": def_ok,
            "pass_criteria_min_micro_f1": str(PASS_CRITERIA_MIN_MICRO_F1),
        }
    if not def_ok:
        raise ValueError("결함 프롬프트 SHA-256이 사전 고정 해시(EXPECTED_DEFECT_PROMPT_SHA256)와 다릅니다")
    if not lbl_ok:
        raise ValueError("라벨링 프롬프트 SHA-256이 사전 고정 해시(EXPECTED_LABELING_PROMPT_SHA256)와 다릅니다")
    lbl_client, def_client = _prepare_clients(
        len(cases), labeling_model=labeling_model, defect_model=defect_model,
        labeling_llm_client=labeling_llm_client, defect_llm_client=defect_llm_client,
    )
    scores, aborted = _score_all_cases(cases, expected, lbl_client, def_client, defect_model)
    return _build_execute_report(
        scores=scores, total_cases=len(cases), aborted_reason=aborted,
        labeling_model=labeling_model, defect_model=defect_model,
        labeling_hash=lbl_hash, defect_hash=def_hash,
        labeling_client=lbl_client, defect_client=def_client,
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="P2 논리 결함·회수시점 확인 세트 채점기 (기본 --dry-run)")
    parser.add_argument("--execute", action="store_true", help="실제 OpenAI API 1회 실행 후 채점 (소진)")
    parser.add_argument("--labeling-model", default=DEFAULT_LLM_MODEL)
    parser.add_argument("--defect-model", default=DEFAULT_DEFECT_MODEL)
    args = parser.parse_args(argv)
    report = evaluate_holdout(
        eval_dir=HOLDOUT_DIR,
        expected_sha256=HOLDOUT_EXPECTED_SHA256,
        labeling_model=args.labeling_model,
        defect_model=args.defect_model,
        execute=args.execute,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
