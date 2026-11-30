"""P2 F6 확인 세트(`mock_data/p2_f6_eval_holdout/`) 사전 고정 채점 스크립트 (담당 B, CELL-207).

운영 원칙(`AGENTS.md` 4장 4번 · `mock_data/p2_f6_eval_holdout/README.md`):
- 본 스크립트는 `README.md`의 필드 스키마 표만 보고 작성하며, 커밋으로 사전 고정한 뒤 딱 1회만 실행한다.
- 기본 동작은 `--dry-run`이며, `--execute`를 명시하지 않으면 실제 OpenAI API를 절대 호출하지 않는다.
- `CHRONIC_ONE_OFF` 유사도 방식은 **임베딩 코사인 유사도 단일 방식**(`DEFAULT_SIM_THRESHOLD=0.62`,
  `text-embedding-3-large` 실측 근거)으로 고정한다.
- 확인 세트 4개 파일의 SHA-256 해시는 `HOLDOUT_EXPECTED_SHA256` 상수로 사전 고정하여
  데이터와 `MANIFEST.sha256` 동시 변조도 차단한다.
- 보안 규칙(`AGENTS.md` 2장 7항): 소명 원문·응답 본문은 로그/출력에 남기지 않고 `case_id`·지표·사용량 요약만 출력한다.
"""
from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from decimal import Decimal
import json
from pathlib import Path
from types import MappingProxyType
from typing import Any

from audit import audit_explanation
from audit.nature_auditor import DEFAULT_SIM_THRESHOLD
from audit.schemas import AuditResult
from contracts import ApprovalStatus, ExplanationDoc, ExplanationMeta, ImpactNature, MonthlyPnl, SheetType
from eval_p1_models import parse_sha256_manifest, verify_eval_dir_hashes
from llm_client import DEFAULT_EMBEDDING_MODEL, LLMClient

HOLDOUT_DIR = Path(__file__).resolve().parent / "mock_data" / "p2_f6_eval_holdout"
REQUIRED_FILES: tuple[str, ...] = (
    "monthly_pnl.json",
    "history_explanations.json",
    "cases.json",
    "expected.json",
)
# PR #445 MANIFEST.sha256 기준 사전 고정 해시 (데이터·MANIFEST 동시 변조 차단)
HOLDOUT_EXPECTED_SHA256: Mapping[str, str] = MappingProxyType({
    "monthly_pnl.json": "97c65760a1ae2a8e9cf60636023fa85c8afe02c8012c45ee35952b40e247e125",
    "history_explanations.json": "fd72c69c7a44d858146f6f72115c26790aa1631a84fde8f53009cdb1f901d961",
    "cases.json": "10b8f301096938b3b350e500c7ac1e9a716be075f80d0772550923582d7cc374",
    "expected.json": "8e55fe09dfceacb7ef44f7a67bddf602db5e1f07130102dae516e04316f5f0b2",
})


@dataclass(frozen=True)
class CaseScore:
    case_id: str
    passed: bool
    mismatched_fields: tuple[str, ...]
    history_doc_ids_exact_match: bool


def _build_case_doc(case: Mapping[str, Any]) -> ExplanationDoc:
    return ExplanationDoc(
        doc_id=case["doc_id"],
        text=case["text"],
        metadata=ExplanationMeta(
            org_id=case["org_id"],
            org_name=case["org_name"],
            account_code=case["account_code"],
            sheet_type=SheetType(case["sheet_type"]),
            year_month=case["year_month"],
            gap_amount=case["gap_amount"],
            tags=list(case["tags"]),
            approval_status=ApprovalStatus.APPROVED,
        ),
    )


def _score_case(result: AuditResult, expected: Mapping[str, Any]) -> CaseScore:
    checks = {
        "expected_alerts": [c.value for c in result.alert_codes] == sorted(expected["expected_alerts"]),
        "expected_audited_nature": result.audited_nature.value == expected["expected_audited_nature"],
        "expect_reclassified_to_structural": (
            result.is_reclassified_to_structural is expected["expect_reclassified_to_structural"]
        ),
        "expected_reversal_gate_decision": (
            result.reversal_gate_decision.value == expected["expected_reversal_gate_decision"]
        ),
        "expect_exempt_missing_recovery_month": (
            result.exempt_missing_recovery_month is expected["expect_exempt_missing_recovery_month"]
        ),
        "expect_mixed_accounting_review": (
            result.requires_mixed_accounting_review is expected["expect_mixed_accounting_review"]
        ),
    }
    mismatched = tuple(field for field, ok in checks.items() if not ok)
    history_match = list(result.evidence_doc_ids) == sorted(expected["expected_matched_history_doc_ids"])
    return CaseScore(
        case_id=str(expected["case_id"]),
        passed=len(mismatched) == 0,
        mismatched_fields=mismatched,
        history_doc_ids_exact_match=history_match,
    )


def _load_holdout_inputs(
    eval_dir: Path,
    *,
    expected_sha256: Mapping[str, str],
) -> tuple[list[MonthlyPnl], list[ExplanationDoc], list[dict], list[dict]]:
    manifest = parse_sha256_manifest(eval_dir / "MANIFEST.sha256")
    if manifest != dict(expected_sha256):
        raise ValueError("MANIFEST.sha256가 사전 고정 해시(HOLDOUT_EXPECTED_SHA256)와 다릅니다")
    verify_eval_dir_hashes(eval_dir, expected_sha256, required_files=REQUIRED_FILES)
    monthly_pnl = [
        MonthlyPnl.model_validate(row)
        for row in json.loads((eval_dir / "monthly_pnl.json").read_text(encoding="utf-8"))
    ]
    history_docs = [
        ExplanationDoc.model_validate(doc)
        for doc in json.loads((eval_dir / "history_explanations.json").read_text(encoding="utf-8"))
    ]
    cases = json.loads((eval_dir / "cases.json").read_text(encoding="utf-8"))
    expected = json.loads((eval_dir / "expected.json").read_text(encoding="utf-8"))
    if len(cases) != len(expected):
        raise ValueError(f"cases({len(cases)})와 expected({len(expected)}) 건수가 다릅니다")
    return monthly_pnl, history_docs, cases, expected


def _score_all_cases(
    *,
    monthly_pnl: Sequence[MonthlyPnl],
    history_docs: Sequence[ExplanationDoc],
    cases: Sequence[Mapping[str, Any]],
    expected: Sequence[Mapping[str, Any]],
    client: LLMClient,
    embedding_model: str,
    sim_threshold: Decimal,
) -> list[CaseScore]:
    case_docs = [_build_case_doc(c) for c in cases]
    all_texts: Sequence[str] = [d.text for d in history_docs] + [d.text for d in case_docs]
    all_vectors = client.embed_texts(all_texts, model=embedding_model)
    history_emb = {
        doc.doc_id: vec for doc, vec in zip(history_docs, all_vectors[: len(history_docs)], strict=True)
    }
    case_vectors = all_vectors[len(history_docs) :]
    scores: list[CaseScore] = []
    for case, doc, vec, exp in zip(cases, case_docs, case_vectors, expected, strict=True):
        if case["case_id"] != exp["case_id"]:
            raise ValueError(f"case_id 순서 불일치: {case['case_id']} != {exp['case_id']}")
        result = audit_explanation(
            doc,
            claimed_nature=ImpactNature(case["claimed_impact_nature"]),
            monthly_pnl=monthly_pnl,
            history_docs=history_docs,
            query_embedding=vec,
            history_embeddings=history_emb,
            sim_threshold=sim_threshold,
        )
        scores.append(_score_case(result, exp))
    return scores


def evaluate_holdout(
    eval_dir: Path = HOLDOUT_DIR,
    *,
    expected_sha256: Mapping[str, str] = HOLDOUT_EXPECTED_SHA256,
    embedding_model: str = DEFAULT_EMBEDDING_MODEL,
    sim_threshold: Decimal = DEFAULT_SIM_THRESHOLD,
    execute: bool = False,
    llm_client: LLMClient | None = None,
) -> dict[str, Any]:
    """확인 세트를 사전 고정 해시로 검증한 뒤 드라이런 또는 1회 실행 채점한다."""
    monthly_pnl, history_docs, cases, expected = _load_holdout_inputs(
        eval_dir, expected_sha256=expected_sha256,
    )
    if not execute:
        return {
            "mode": "dry-run", "hash_verified": True,
            "monthly_pnl_rows": len(monthly_pnl), "history_docs_count": len(history_docs),
            "cases_count": len(cases), "total_embedding_texts": len(history_docs) + len(cases),
            "expected_api_calls": 1, "embedding_model": embedding_model, "sim_threshold": str(sim_threshold),
        }

    client = llm_client or LLMClient(embedding_model=embedding_model, max_calls=3)
    scores = _score_all_cases(
        monthly_pnl=monthly_pnl, history_docs=history_docs, cases=cases, expected=expected,
        client=client, embedding_model=embedding_model, sim_threshold=sim_threshold,
    )
    passed_count = sum(1 for s in scores if s.passed)
    history_match_count = sum(1 for s in scores if s.history_doc_ids_exact_match)
    usage = client.usage_summary()
    return {
        "mode": "execute", "hash_verified": True,
        "embedding_model": embedding_model, "sim_threshold": str(sim_threshold),
        "total_cases": len(scores), "passed_cases": passed_count,
        "accuracy": f"{passed_count}/{len(scores)}",
        "history_doc_ids_exact_match": f"{history_match_count}/{len(scores)}",
        "failed_cases": [asdict(s) for s in scores if not s.passed],
        "usage": {
            "embedding_model": usage.embedding_model, "calls": usage.calls,
            "prompt_tokens": usage.prompt_tokens, "completion_tokens": usage.completion_tokens,
            "estimated_cost_usd": str(usage.estimated_cost_usd),
        },
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="P2 F6 확인 세트 채점 스크립트 (기본 --dry-run)")
    parser.add_argument("--execute", action="store_true", help="실제 OpenAI 임베딩 API 1회 호출 후 채점")
    parser.add_argument("--embedding-model", default=DEFAULT_EMBEDDING_MODEL)
    parser.add_argument("--sim-threshold", default=str(DEFAULT_SIM_THRESHOLD))
    args = parser.parse_args(argv)

    summary = evaluate_holdout(
        embedding_model=args.embedding_model,
        sim_threshold=Decimal(args.sim_threshold),
        execute=args.execute,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
