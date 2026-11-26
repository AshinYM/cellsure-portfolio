"""P1 20건 평가셋 실 API 모델·임계값 비교 평가 스크립트 (담당 B).

`mock_data/p1_eval/README.md`의 채점 정의를 그대로 구현한다.
- 기본 동작은 `--dry-run`이며, `--execute`를 명시하지 않으면 실제 OpenAI API를 절대 호출하지 않는다.
- 실행 전 사전 고정 설정(기준 커밋, 프롬프트 해시, LLM_MAX_TOKENS, 임계 후보 2종, 채택 규칙)을
  `recorded_runs.json`에 먼저 기록한다.
- 전체 첫 실행(10회)은 단일 `LLMClient`(max_calls=20, max_estimated_cost_usd=$1.00)를 공유해
  전체 실행 기준 상한을 강제하며, 재실행(3회)은 별도 실행으로 단일 `LLMClient`를 사용한다.
- 보안 규칙(AGENTS.md 2장 7항): 프롬프트 원문과 LLM 응답 텍스트 본문은 로그·결과 파일에 저장하지 않는다.
"""
from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Sequence

import numpy as np
from sklearn.metrics import adjusted_rand_score

from contracts import ClusterGroup, ClusterScope, ExplanationDoc, ImpactNature, MonthlyPnl, ReasonTag, TaggingResult
from data_adapter import LocalJsonSource
from llm_client import LLMClient, UsageSummary
from reason_tagger_cluster import (
    DEFAULT_DISTANCE_THRESHOLD,
    TAGGING_SYSTEM_PROMPT,
    _unit_vectors,
    cluster_reasons,
    tag_explanations,
)
from report_r_builder import SECTION3_SYSTEM_PROMPT, build_report_r
from vector_store import build_embed_text

EVAL_DIR = Path(__file__).resolve().parent / "mock_data" / "p1_eval"
RECORDED_RUNS_PATH = EVAL_DIR / "recorded_runs.json"
EVAL_MONTH = "2026-10"
BASE_COMMIT = "7ef3a3a"

LLM_MODELS: tuple[str, ...] = ("gpt-4o-mini", "gpt-4o")
EMBEDDING_MODELS: tuple[str, ...] = ("text-embedding-3-small", "text-embedding-3-large")
# 저렴한 조합 우선 순위 (p1_eval/README.md 합격 조합 선정 규칙)
MODEL_COMBO_PRIORITY: tuple[tuple[str, str], ...] = (
    ("gpt-4o-mini", "text-embedding-3-small"),
    ("gpt-4o-mini", "text-embedding-3-large"),
    ("gpt-4o", "text-embedding-3-small"),
    ("gpt-4o", "text-embedding-3-large"),
)
BATCH_SIZE = 10
TEMPERATURE = 0.0
EVAL_MAX_TOKENS = 4000
MAX_CALLS_PER_EXECUTION = 20
MAX_ESTIMATED_COST_USD = Decimal("1.00")


@dataclass(frozen=True)
class ThresholdEvaluation:
    """임계 후보 계산 결과 (clip 전 원시 값과 clip 후 거리 임계값 모두 기록)."""

    cross_sims_mean: float | None
    cross_sims_std: float | None
    raw_similarity_threshold: float | None
    clipped_similarity_threshold: float
    distance_threshold: float
    was_clipped_low: bool
    was_clipped_high: bool


@dataclass(frozen=True)
class ThresholdCandidate:
    """사전 고정 임계값 계산 후보 (동일 임베딩으로 로컬 계산)."""

    name: str
    description: str
    z_sigma: float
    sim_floor: float
    sim_cap: float

    def evaluate_threshold(
        self, embeddings: Sequence[Sequence[float]], taggings: Sequence[TaggingResult]
    ) -> ThresholdEvaluation:
        if len(taggings) < 6:
            return ThresholdEvaluation(
                cross_sims_mean=None,
                cross_sims_std=None,
                raw_similarity_threshold=None,
                clipped_similarity_threshold=1.0 - DEFAULT_DISTANCE_THRESHOLD,
                distance_threshold=DEFAULT_DISTANCE_THRESHOLD,
                was_clipped_low=False,
                was_clipped_high=False,
            )
        vectors = _unit_vectors(embeddings)
        rows, cols = np.triu_indices(len(taggings), k=1)
        tags = np.array([tagging.primary_tag.value for tagging in taggings])
        cross_tag = tags[rows] != tags[cols]
        cross_sims = (vectors @ vectors.T)[rows[cross_tag], cols[cross_tag]]
        if len(cross_sims) < 2:
            return ThresholdEvaluation(
                cross_sims_mean=None,
                cross_sims_std=None,
                raw_similarity_threshold=None,
                clipped_similarity_threshold=1.0 - DEFAULT_DISTANCE_THRESHOLD,
                distance_threshold=DEFAULT_DISTANCE_THRESHOLD,
                was_clipped_low=False,
                was_clipped_high=False,
            )
        mean_val = float(cross_sims.mean())
        std_val = float(cross_sims.std())
        raw_sim = mean_val + self.z_sigma * std_val
        clipped_sim = float(np.clip(raw_sim, self.sim_floor, self.sim_cap))
        return ThresholdEvaluation(
            cross_sims_mean=round(mean_val, 6),
            cross_sims_std=round(std_val, 6),
            raw_similarity_threshold=round(raw_sim, 6),
            clipped_similarity_threshold=round(clipped_sim, 6),
            distance_threshold=round(1.0 - clipped_sim, 6),
            was_clipped_low=raw_sim < self.sim_floor,
            was_clipped_high=raw_sim > self.sim_cap,
        )

    def to_spec_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "z_sigma": self.z_sigma,
            "similarity_clip": [self.sim_floor, self.sim_cap],
            "distance_range": [round(1.0 - self.sim_cap, 4), round(1.0 - self.sim_floor, 4)],
        }


THRESHOLD_CANDIDATES: tuple[ThresholdCandidate, ...] = (
    ThresholdCandidate(
        name="baseline_1_8_sigma",
        description="기본안(현재 코드 _adaptive_threshold): 중심화 cross-tag 유사도 평균+1.8σ, clip [0.30, 0.50]",
        z_sigma=1.8,
        sim_floor=0.30,
        sim_cap=0.50,
    ),
    ThresholdCandidate(
        name="candidate_1_2_sigma",
        description=(
            "비교 후보안(중심화 cross-tag 유사도 평균+1.2σ, clip [0.30, 0.50] — "
            "01 리서치 원안의 비중심화 유사도 0.50~0.65와 범위가 다르며 z=1.2σ만 통제 비교)"
        ),
        z_sigma=1.2,
        sim_floor=0.30,
        sim_cap=0.50,
    ),
)

SELECTION_POLICY: dict[str, Any] = {
    "pass_criteria": {
        "common_f1_min": 0.90,
        "false_positives_max": 0,
        "false_merges_max": 0,
    },
    "model_combo_priority": [f"{llm} + {emb}" for llm, emb in MODEL_COMBO_PRIORITY],
    "threshold_rules": [
        "(a) 동일 모델 조합 내에서 한 임계 후보만 합격하면 그 후보를 채택한다.",
        "(b) 모델 단계를 올리면(더 비싼 조합 평가 시) 두 임계 후보를 다시 모두 평가한다.",
        "(c) 재실행(3회)은 채택된 임계 후보로 수행하며, 재현 조건 2번(G1·G2 그룹 구성 동일)도 채택된 임계 기준으로 판정한다.",
        "(d) 두 후보의 clip 전 원시 유사도 임계값(raw_similarity_threshold)도 함께 기록한다. "
        "둘 다 하한 0.30(또는 상한 0.50)에 걸려 동률이 되어도 허용하며, 동률 규칙에 따라 기본안(baseline_1_8_sigma)을 유지한다.",
        "(e) 동일 모델 조합 내 두 임계 후보가 모두 합격이면 clustering_ari가 높은 후보를 채택하고, ARI 동률이면 기본안(baseline_1_8_sigma)을 유지한다.",
    ],
    "rerun_confirmation_rule": (
        "채택 조합 1개만 동일 프롬프트·채택 임계 후보로 1회 재실행(태깅 2회 + 임베딩 1회 = 3회, ③ 제외). "
        "(1) 합격 3조건 모두 만족, (2) 채택 임계 기준 G1·G2 그룹 구성이 첫 실행과 동일, "
        "(3) primary_tag 정답 일치 건수 차이 <= 1건이면 확정."
    ),
    "post_selection_note": "candidate_1_2_sigma가 최종 채택되면 reason_tagger_cluster._adaptive_threshold 상수 변경은 실행 후 별도 PR로 처리한다.",
}


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def build_pre_registration(eval_dir: Path = EVAL_DIR) -> dict[str, Any]:
    """실 API 호출 전 사전 고정 메타데이터를 생성한다."""
    source = LocalJsonSource(eval_dir)
    docs = source.explanations()
    expected = json.loads((eval_dir / "expected.json").read_text(encoding="utf-8"))
    tagging_calls_per_model = (len(docs) + BATCH_SIZE - 1) // BATCH_SIZE
    initial_calls = {
        "tagging": len(LLM_MODELS) * tagging_calls_per_model,
        "embedding": len(LLM_MODELS) * len(EMBEDDING_MODELS),
        "report_section3": len(LLM_MODELS),
    }
    initial_total = sum(initial_calls.values())
    rerun_calls = {"tagging": tagging_calls_per_model, "embedding": 1, "report_section3": 0}
    rerun_total = sum(rerun_calls.values())

    return {
        "schema_version": "1.1",
        "base_commit": BASE_COMMIT,
        "registered_at_utc": datetime.now(timezone.utc).isoformat(),
        "dataset": {
            "dir": "ai-data/analysis/mock_data/p1_eval",
            "year_month": EVAL_MONTH,
            "explanation_count": len(docs),
            "expected_count": len(expected),
            "tagging_input_fields": ["doc_id", "text", "org_name", "sheet_type"],
        },
        "prompts_sha256": {
            "TAGGING_SYSTEM_PROMPT": sha256_text(TAGGING_SYSTEM_PROMPT),
            "SECTION3_SYSTEM_PROMPT": sha256_text(SECTION3_SYSTEM_PROMPT),
        },
        "execution_config": {
            "model_combos": [
                {"llm_model": llm, "embedding_model": emb} for llm, emb in MODEL_COMBO_PRIORITY
            ],
            "batch_size": BATCH_SIZE,
            "temperature": TEMPERATURE,
            "llm_max_tokens": EVAL_MAX_TOKENS,
            "seed": "미기록",
            "system_fingerprint": "미기록",
            "max_calls_per_execution": MAX_CALLS_PER_EXECUTION,
            "max_calls_scope": "전체 실행(첫 실행 10회 단일 LLMClient 공유 / 재실행 3회 별도 단일 LLMClient)",
            "max_estimated_cost_usd": str(MAX_ESTIMATED_COST_USD),
        },
        "threshold_candidates": [c.to_spec_dict() for c in THRESHOLD_CANDIDATES],
        "selection_policy": SELECTION_POLICY,
        "dry_run_plan": {
            "initial_run": {**initial_calls, "total": initial_total},
            "rerun_confirmation": {**rerun_calls, "total": rerun_total},
            "grand_total_expected_calls": initial_total + rerun_total,
        },
    }


def load_eval_dataset(eval_dir: Path = EVAL_DIR) -> tuple[list[MonthlyPnl], list[ExplanationDoc], list[dict[str, Any]]]:
    source = LocalJsonSource(eval_dir)
    pnl = source.monthly_pnl()
    docs = source.explanations()
    expected = json.loads((eval_dir / "expected.json").read_text(encoding="utf-8"))
    return pnl, docs, expected


def _predicted_cluster_map(clusters: Sequence[ClusterGroup]) -> tuple[dict[str, str], dict[str, ClusterScope]]:
    doc_to_cluster: dict[str, str] = {}
    doc_to_scope: dict[str, ClusterScope] = {}
    for group in clusters:
        for doc_id in group.doc_ids:
            doc_to_cluster[doc_id] = group.cluster_id
            doc_to_scope[doc_id] = group.scope
    return doc_to_cluster, doc_to_scope


def score_run(
    docs: Sequence[ExplanationDoc],
    expected_rows: Sequence[dict[str, Any]],
    taggings: Sequence[TaggingResult],
    clusters: Sequence[ClusterGroup],
) -> dict[str, Any]:
    """`p1_eval/README.md` 채점 정의에 따라 지표를 계산한다."""
    expected_by_id = {row["doc_id"]: row for row in expected_rows}
    tagging_by_id = {t.doc_id: t for t in taggings}
    doc_to_cluster, doc_to_scope = _predicted_cluster_map(clusters)
    org_names = {doc.metadata.org_name for doc in docs}

    # 1. 공통 이슈 F1 / 오탐(FP)
    tp = fp = fn = 0
    for doc in docs:
        exp_common = expected_by_id[doc.doc_id]["expected_scope"] == ClusterScope.ENTERPRISE_COMMON.value
        pred_common = doc_to_scope[doc.doc_id] is ClusterScope.ENTERPRISE_COMMON
        if exp_common and pred_common:
            tp += 1
        elif not exp_common and pred_common:
            fp += 1
        elif exp_common and not pred_common:
            fn += 1
    common_f1 = (2 * tp / (2 * tp + fp + fn)) if (2 * tp + fp + fn) else 0.0

    # 2. 오병합 (G1·G2 문서가 자기 그룹 밖 문서와 같은 클러스터에 묶인 쌍)
    false_merges = 0
    doc_ids = [doc.doc_id for doc in docs]
    for a, b in itertools.combinations(doc_ids, 2):
        if doc_to_cluster[a] != doc_to_cluster[b]:
            continue
        ga = expected_by_id[a]["expected_cluster_group"]
        gb = expected_by_id[b]["expected_cluster_group"]
        if (ga in {"G1", "G2"} or gb in {"G1", "G2"}) and ga != gb:
            false_merges += 1

    # 3. 클러스터링 ARI (null 문서는 고유 라벨)
    true_labels = [
        expected_by_id[doc_id]["expected_cluster_group"] or f"SINGLE_{doc_id}"
        for doc_id in doc_ids
    ]
    pred_labels = [doc_to_cluster[doc_id] for doc_id in doc_ids]
    ari = float(adjusted_rand_score(true_labels, pred_labels))

    # 4. 태깅 정확도 (primary_tag, G1 완화 보조, impact_nature, needs_followup)
    primary_hits = 0
    primary_hits_g1_relaxed = 0
    nature_hits = 0
    followup_true_total = 0
    followup_true_hits = 0
    followup_false_fp = 0
    cause_leaks = 0

    for doc in docs:
        exp = expected_by_id[doc.doc_id]
        tag = tagging_by_id[doc.doc_id]
        exp_tag = ReasonTag[exp["expected_primary_tag"]]
        exp_nature = ImpactNature[exp["expected_impact_nature"]]

        exact = tag.primary_tag is exp_tag
        if exact:
            primary_hits += 1
            primary_hits_g1_relaxed += 1
        elif exp["expected_cluster_group"] == "G1" and exp_tag in tag.secondary_tags:
            primary_hits_g1_relaxed += 1

        if tag.impact_nature is exp_nature:
            nature_hits += 1

        if exp["expected_needs_followup"]:
            followup_true_total += 1
            if tag.needs_followup:
                followup_true_hits += 1
        elif tag.needs_followup:
            followup_false_fp += 1

        # 진단: normalized_cause에 조직명 또는 숫자(금액) 포함 여부
        has_org = any(name in tag.normalized_cause for name in org_names)
        has_num = bool(re.search(r"\d", tag.normalized_cause))
        if has_org or has_num:
            cause_leaks += 1

    n = len(docs)
    passed = (common_f1 >= 0.90) and (fp == 0) and (false_merges == 0)

    # 재현성 검증용 G1·G2 관련 클러스터 doc_id 구성 (텍스트 원문 미포함)
    common_groups_doc_ids = sorted(
        sorted(group.doc_ids)
        for group in clusters
        if group.scope is ClusterScope.ENTERPRISE_COMMON
    )

    return {
        "passed": passed,
        "common_f1": round(common_f1, 4),
        "tp": tp,
        "false_positives": fp,
        "fn": fn,
        "false_merges": false_merges,
        "clustering_ari": round(ari, 4),
        "primary_tag_hits": primary_hits,
        "primary_tag_accuracy": round(primary_hits / n, 4),
        "primary_tag_accuracy_g1_relaxed": round(primary_hits_g1_relaxed / n, 4),
        "impact_nature_accuracy": round(nature_hits / n, 4),
        "needs_followup_passed": (followup_true_hits == followup_true_total) and (followup_false_fp == 0),
        "needs_followup_detail": {
            "true_hits": followup_true_hits,
            "true_total": followup_true_total,
            "false_positives": followup_false_fp,
        },
        "diag_normalized_cause_leaks": cause_leaks,
        "common_groups_doc_ids": common_groups_doc_ids,
    }


def select_best_combo(results: Sequence[dict[str, Any]]) -> dict[str, Any] | None:
    """사전 고정된 SELECTION_POLICY에 따라 최적 (모델 조합, 임계 후보)를 선정한다."""
    by_combo: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in results:
        key = (row["llm_model"], row["embedding_model"])
        by_combo.setdefault(key, []).append(row)

    for combo in MODEL_COMBO_PRIORITY:
        candidates = [r for r in by_combo.get(combo, []) if r["metrics"]["passed"]]
        if not candidates:
            continue
        # ARI 내림차순, 동률이면 기본안(baseline_1_8_sigma) 우선
        candidates.sort(
            key=lambda r: (
                -r["metrics"]["clustering_ari"],
                0 if r["threshold_candidate"] == "baseline_1_8_sigma" else 1,
            )
        )
        return candidates[0]
    return None


def _usage_delta(before: UsageSummary, after: UsageSummary, *, model: str) -> dict[str, Any]:
    return {
        "model": model,
        "calls": after.calls - before.calls,
        "prompt_tokens": after.prompt_tokens - before.prompt_tokens,
        "completion_tokens": after.completion_tokens - before.completion_tokens,
        "estimated_cost_usd": str(after.estimated_cost_usd - before.estimated_cost_usd),
    }


def _total_usage_dict(summary: UsageSummary) -> dict[str, Any]:
    return {
        "calls": summary.calls,
        "prompt_tokens": summary.prompt_tokens,
        "completion_tokens": summary.completion_tokens,
        "estimated_cost_usd": str(summary.estimated_cost_usd),
    }


def run_initial_evaluation(
    *,
    eval_dir: Path = EVAL_DIR,
    use_mock: bool = False,
    confirm_over_threshold: bool = False,
) -> dict[str, Any]:
    """첫 실행(총 10회: 태깅 4 + 임베딩 4 + 리포트 ③ 2)을 단일 LLMClient로 수행하고 4조합×2임계=8결과를 채점한다."""
    pnl, docs, expected = load_eval_dataset(eval_dir)
    pre_reg = build_pre_registration(eval_dir)
    expected_calls = pre_reg["dry_run_plan"]["initial_run"]["total"]

    # 전체 첫 실행(10회)을 단일 LLMClient로 공유해 max_calls=20, max_estimated_cost_usd=$1.00을 전역 강제한다.
    client = LLMClient(
        max_calls=MAX_CALLS_PER_EXECUTION,
        max_tokens=EVAL_MAX_TOKENS,
        max_estimated_cost_usd=MAX_ESTIMATED_COST_USD,
        use_mock=use_mock,
    )
    client.check_dry_run(len(docs), expected_calls, confirm_over_threshold=confirm_over_threshold)

    combo_results: list[dict[str, Any]] = []
    report_results_by_llm: dict[str, dict[str, Any]] = {}

    for llm_model in LLM_MODELS:
        client.llm_model = llm_model
        before_tag = client.usage_summary()
        taggings = tag_explanations(docs, client, batch_size=BATCH_SIZE)
        tagging_usage = _usage_delta(before_tag, client.usage_summary(), model=llm_model)
        embed_texts = [build_embed_text(doc, t) for doc, t in zip(docs, taggings, strict=True)]

        best_clusters_for_report: list[ClusterGroup] | None = None
        for emb_model in EMBEDDING_MODELS:
            client.embedding_model = emb_model
            before_emb = client.usage_summary()
            vectors = client.embed_texts(embed_texts, model=emb_model)
            embed_usage = _usage_delta(before_emb, client.usage_summary(), model=emb_model)

            for cand in THRESHOLD_CANDIDATES:
                thr_eval = cand.evaluate_threshold(vectors, taggings)
                clusters = cluster_reasons(docs, taggings, vectors, distance_threshold=thr_eval.distance_threshold)
                metrics = score_run(docs, expected, taggings, clusters)
                total_cost = Decimal(tagging_usage["estimated_cost_usd"]) + Decimal(embed_usage["estimated_cost_usd"])
                combo_results.append(
                    {
                        "llm_model": llm_model,
                        "embedding_model": emb_model,
                        "threshold_candidate": cand.name,
                        "threshold_detail": {
                            "cross_sims_mean": thr_eval.cross_sims_mean,
                            "cross_sims_std": thr_eval.cross_sims_std,
                            "raw_similarity_threshold": thr_eval.raw_similarity_threshold,
                            "clipped_similarity_threshold": thr_eval.clipped_similarity_threshold,
                            "distance_threshold": thr_eval.distance_threshold,
                            "was_clipped_low": thr_eval.was_clipped_low,
                            "was_clipped_high": thr_eval.was_clipped_high,
                        },
                        "metrics": metrics,
                        "usage": {
                            "tagging": tagging_usage,
                            "embedding": embed_usage,
                            "combined_estimated_cost_usd": str(total_cost),
                        },
                    }
                )
                if (
                    best_clusters_for_report is None
                    and emb_model == EMBEDDING_MODELS[0]
                    and cand.name == "baseline_1_8_sigma"
                ):
                    best_clusters_for_report = clusters

        # 리포트 ③ 1회 (LLM 모델당 1회, 총 2회)
        assert best_clusters_for_report is not None
        before_rep = client.usage_summary()
        report = build_report_r(pnl, docs, taggings, best_clusters_for_report, EVAL_MONTH, llm_client=client)
        rep_usage = _usage_delta(before_rep, client.usage_summary(), model=llm_model)
        report_results_by_llm[llm_model] = {
            "llm_model": llm_model,
            "verification_passed": report.verification_passed,
            "used_fallback": report.used_fallback,
            "section3_bullet_count": len(report.section3_reason_insights.narrative_bullets),
            "usage": rep_usage,
        }

    total_summary = client.log_summary()
    selected = select_best_combo(combo_results)
    return {
        "executed_at_utc": datetime.now(timezone.utc).isoformat(),
        "use_mock": use_mock,
        "total_execution_usage": _total_usage_dict(total_summary),
        "combo_results": combo_results,
        "report_section3_results": report_results_by_llm,
        "selected": (
            {
                "llm_model": selected["llm_model"],
                "embedding_model": selected["embedding_model"],
                "threshold_candidate": selected["threshold_candidate"],
                "threshold_detail": selected["threshold_detail"],
                "metrics": selected["metrics"],
            }
            if selected
            else None
        ),
    }


def run_rerun_confirmation(
    initial_run: dict[str, Any],
    *,
    eval_dir: Path = EVAL_DIR,
    use_mock: bool = False,
) -> dict[str, Any]:
    """채택 조합 1회 재실행(태깅 2회 + 임베딩 1회 = 3회, ③ 제외)을 별도 단일 LLMClient로 수행해 재현성을 확정한다."""
    selected = initial_run.get("selected")
    if not selected:
        return {"skipped": True, "reason": "첫 실행에서 합격한 조합이 없어 재실행을 건너뜁니다."}

    _, docs, expected = load_eval_dataset(eval_dir)
    llm_model = selected["llm_model"]
    emb_model = selected["embedding_model"]
    cand = next(c for c in THRESHOLD_CANDIDATES if c.name == selected["threshold_candidate"])

    client = LLMClient(
        llm_model=llm_model,
        embedding_model=emb_model,
        max_calls=MAX_CALLS_PER_EXECUTION,
        max_tokens=EVAL_MAX_TOKENS,
        max_estimated_cost_usd=MAX_ESTIMATED_COST_USD,
        use_mock=use_mock,
    )
    client.check_dry_run(len(docs), 3, confirm_over_threshold=False)

    before_tag = client.usage_summary()
    taggings = tag_explanations(docs, client, batch_size=BATCH_SIZE)
    tagging_usage = _usage_delta(before_tag, client.usage_summary(), model=llm_model)
    embed_texts = [build_embed_text(doc, t) for doc, t in zip(docs, taggings, strict=True)]

    before_emb = client.usage_summary()
    vectors = client.embed_texts(embed_texts, model=emb_model)
    embed_usage = _usage_delta(before_emb, client.usage_summary(), model=emb_model)

    thr_eval = cand.evaluate_threshold(vectors, taggings)
    clusters = cluster_reasons(docs, taggings, vectors, distance_threshold=thr_eval.distance_threshold)
    metrics = score_run(docs, expected, taggings, clusters)

    first_metrics = selected["metrics"]
    same_common_groups = metrics["common_groups_doc_ids"] == first_metrics["common_groups_doc_ids"]
    tag_hit_diff = abs(metrics["primary_tag_hits"] - first_metrics["primary_tag_hits"])
    reproduced = bool(metrics["passed"] and same_common_groups and tag_hit_diff <= 1)

    total_summary = client.log_summary()
    return {
        "executed_at_utc": datetime.now(timezone.utc).isoformat(),
        "use_mock": use_mock,
        "llm_model": llm_model,
        "embedding_model": emb_model,
        "threshold_candidate": cand.name,
        "threshold_detail": {
            "cross_sims_mean": thr_eval.cross_sims_mean,
            "cross_sims_std": thr_eval.cross_sims_std,
            "raw_similarity_threshold": thr_eval.raw_similarity_threshold,
            "clipped_similarity_threshold": thr_eval.clipped_similarity_threshold,
            "distance_threshold": thr_eval.distance_threshold,
            "was_clipped_low": thr_eval.was_clipped_low,
            "was_clipped_high": thr_eval.was_clipped_high,
        },
        "metrics": metrics,
        "reproducibility_check": {
            "passed_criteria": metrics["passed"],
            "same_common_groups": same_common_groups,
            "primary_tag_hit_diff": tag_hit_diff,
            "reproduced": reproduced,
        },
        "usage": {
            "tagging": tagging_usage,
            "embedding": embed_usage,
            "total_execution_usage": _total_usage_dict(total_summary),
        },
    }


def write_pre_registration(output_path: Path = RECORDED_RUNS_PATH, eval_dir: Path = EVAL_DIR) -> dict[str, Any]:
    payload = {
        "pre_registration": build_pre_registration(eval_dir),
        "initial_run": None,
        "rerun_confirmation": None,
    }
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def print_dry_run_summary(pre_reg: dict[str, Any]) -> None:
    ds = pre_reg["dataset"]
    cfg = pre_reg["execution_config"]
    plan = pre_reg["dry_run_plan"]
    print("=== P1 실 API 평가 Dry-Run (API 호출 0회) ===")
    print(f"- 코드 기준 커밋: {pre_reg['base_commit']}")
    print(f"- 입력 건수: {ds['explanation_count']}건 ({ds['dir']}, {ds['year_month']})")
    print(f"- 태깅 입력 필드: {', '.join(ds['tagging_input_fields'])}")
    print(
        f"- 실행 설정: temperature={cfg['temperature']}, LLM_MAX_TOKENS={cfg['llm_max_tokens']}, "
        f"seed={cfg['seed']}, system_fingerprint={cfg['system_fingerprint']}"
    )
    print(f"- 프롬프트 해시(TAGGING): {pre_reg['prompts_sha256']['TAGGING_SYSTEM_PROMPT']}")
    print(f"- 프롬프트 해시(SECTION3): {pre_reg['prompts_sha256']['SECTION3_SYSTEM_PROMPT']}")
    print(
        f"- 첫 실행 예상 호출: 총 {plan['initial_run']['total']}회 "
        f"(태깅 {plan['initial_run']['tagging']} + 임베딩 {plan['initial_run']['embedding']} + 리포트 ③ {plan['initial_run']['report_section3']})"
    )
    print(
        f"- 재실행 확정 예상 호출: 총 {plan['rerun_confirmation']['total']}회 "
        f"(태깅 {plan['rerun_confirmation']['tagging']} + 임베딩 {plan['rerun_confirmation']['embedding']})"
    )
    print(
        f"- 전체 예상 호출 합계: {plan['grand_total_expected_calls']}회 "
        f"(상한: {cfg['max_calls_per_execution']}회 / {cfg['max_calls_scope']}, 비용 상한 ${cfg['max_estimated_cost_usd']})"
    )
    print("- 사전 고정 임계 후보 (로컬 계산, 추가 호출 0회, clip 전 raw 값 함께 기록):")
    for cand in pre_reg["threshold_candidates"]:
        print(f"  * {cand['name']}: z={cand['z_sigma']}σ, similarity_clip={cand['similarity_clip']} → distance={cand['distance_range']}")


def main() -> None:
    parser = argparse.ArgumentParser(description="P1 20건 평가셋 모델·임계값 비교 평가")
    parser.add_argument("--execute", action="store_true", help="실제 OpenAI API 호출 실행 (미지정 시 dry-run만 수행)")
    parser.add_argument("--with-rerun", action="store_true", help="첫 실행 후 채택 조합 1회 재실행(3회)까지 이어서 수행")
    parser.add_argument("--output", type=Path, default=RECORDED_RUNS_PATH, help="결과 기록 JSON 경로")
    args = parser.parse_args()

    payload = write_pre_registration(args.output)
    print_dry_run_summary(payload["pre_registration"])
    print(f"- 사전 고정 기록 완료: {args.output}")

    if not args.execute:
        print("\n[DRY-RUN 종료] 실제 API를 호출하지 않았습니다. 승인 후 `--execute --with-rerun`으로 실행하세요.")
        return

    initial = run_initial_evaluation(confirm_over_threshold=True)
    payload["initial_run"] = initial
    if args.with_rerun:
        payload["rerun_confirmation"] = run_rerun_confirmation(initial)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\n[실행 완료] 결과가 {args.output}에 저장되었습니다.")


if __name__ == "__main__":
    main()
