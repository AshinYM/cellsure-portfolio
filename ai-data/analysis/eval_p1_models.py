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
from collections.abc import Collection, Mapping
import hashlib
import itertools
import json
import math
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
    DEFAULT_MEAN_CENTER,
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
V2_BASE_COMMIT = "d917f7b"
V2_RECORDED_RUNS_PATH = EVAL_DIR / "recorded_runs_v2.json"
V2_CACHE_DIR = Path(__file__).parent / ".eval_cache"
HOLDOUT_EVAL_DIR = Path(__file__).resolve().parent / "mock_data" / "p1_eval_holdout"
HOLDOUT_HASHES = {
    "monthly_pnl.json": "fc22128563cf0f54855c5a196d94abaafd25859c582babf41d093d1712f5e9ce",
    "explanations.json": "cb56b0c79b45d8e01aba5dcba4b86ff255b0d62f53cf22ab40ef8bfc06465bfd",
    "expected.json": "81085d4f31344ead7c2fbd55634778b66e2f4ebf46b937ab9640cab89e1d437b",
    "expected_groups.json": "6bb872989bec43ef67af96517f41785dde3bcb656ffac1c6978fe41af7a5239e",
}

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


@dataclass(frozen=True)
class FixedThresholdCandidate:
    name: str
    description: str
    mean_center: bool
    distance_threshold: float

    def to_spec_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "mean_center": self.mean_center,
            "distance_threshold": self.distance_threshold,
        }


V2_CANDIDATES = (
    FixedThresholdCandidate("raw_d045", "원공간 거리 0.45 (small 리서치 중앙값, large 동일 적용; sim >= 0.55)", False, 0.45),
    FixedThresholdCandidate("raw_d040", "원공간 거리 0.40 (강결합 sim >= 0.60; large 동일 적용)", False, 0.40),
    FixedThresholdCandidate("centered_d050", "중심화 거리 0.50 (현재 clip 상한 sim 0.50)", True, 0.50),
)
V2_EMBEDDING_MODELS = EMBEDDING_MODELS
HOLDOUT_SELECTION_RULE = (
    "탐색 세트 6결과(임베딩 2 × 후보 3) 중 합격(F1>=0.90, FP=0, 오병합=0)만 대상, "
    "임베딩 small → large 순, 같은 임베딩 안에서는 raw_d045 → raw_d040 → centered_d050 순으로 "
    "첫 합격 1개를 확정. 합격이 없으면 확인 세트를 실행하지 않음."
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


def _execution_config() -> dict[str, Any]:
    return {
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
    }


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
        "execution_config": _execution_config(),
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


def _score_common_issue(
    docs: Sequence[ExplanationDoc],
    expected_by_id: Mapping[str, dict[str, Any]],
    doc_to_scope: Mapping[str, ClusterScope],
) -> tuple[float, int, int, int]:
    """공통 이슈 F1 / 오탐(FP): (f1, tp, fp, fn)을 돌려준다."""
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
    return common_f1, tp, fp, fn


def _count_false_merges(
    doc_ids: Sequence[str],
    expected_by_id: Mapping[str, dict[str, Any]],
    doc_to_cluster: Mapping[str, str],
) -> int:
    """오병합 (G1·G2 문서가 자기 그룹 밖 문서와 같은 클러스터에 묶인 쌍)."""
    false_merges = 0
    for a, b in itertools.combinations(doc_ids, 2):
        if doc_to_cluster[a] != doc_to_cluster[b]:
            continue
        ga = expected_by_id[a]["expected_cluster_group"]
        gb = expected_by_id[b]["expected_cluster_group"]
        if (ga in {"G1", "G2"} or gb in {"G1", "G2"}) and ga != gb:
            false_merges += 1
    return false_merges


def _has_cause_leak(tag: TaggingResult, org_names: Collection[str]) -> bool:
    """진단: normalized_cause에 조직명 또는 숫자(금액) 포함 여부."""
    has_org = any(name in tag.normalized_cause for name in org_names)
    has_num = bool(re.search(r"\d", tag.normalized_cause))
    return has_org or has_num


def _score_tagging(
    docs: Sequence[ExplanationDoc],
    expected_by_id: Mapping[str, dict[str, Any]],
    tagging_by_id: Mapping[str, TaggingResult],
) -> dict[str, int]:
    """태깅 정확도 (primary_tag, G1 완화 보조, impact_nature, needs_followup)와 normalized_cause 누출 진단."""
    org_names = {doc.metadata.org_name for doc in docs}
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

        if _has_cause_leak(tag, org_names):
            cause_leaks += 1

    return {
        "primary_hits": primary_hits,
        "primary_hits_g1_relaxed": primary_hits_g1_relaxed,
        "nature_hits": nature_hits,
        "followup_true_total": followup_true_total,
        "followup_true_hits": followup_true_hits,
        "followup_false_fp": followup_false_fp,
        "cause_leaks": cause_leaks,
    }


def _tagging_metrics(tagging: Mapping[str, int], n: int) -> dict[str, Any]:
    return {
        "primary_tag_hits": tagging["primary_hits"],
        "primary_tag_accuracy": round(tagging["primary_hits"] / n, 4),
        "primary_tag_accuracy_g1_relaxed": round(tagging["primary_hits_g1_relaxed"] / n, 4),
        "impact_nature_accuracy": round(tagging["nature_hits"] / n, 4),
        "needs_followup_passed": (
            (tagging["followup_true_hits"] == tagging["followup_true_total"]) and (tagging["followup_false_fp"] == 0)
        ),
        "needs_followup_detail": {
            "true_hits": tagging["followup_true_hits"],
            "true_total": tagging["followup_true_total"],
            "false_positives": tagging["followup_false_fp"],
        },
        "diag_normalized_cause_leaks": tagging["cause_leaks"],
    }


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

    # 1. 공통 이슈 F1 / 오탐(FP)
    common_f1, tp, fp, fn = _score_common_issue(docs, expected_by_id, doc_to_scope)

    # 2. 오병합
    doc_ids = [doc.doc_id for doc in docs]
    false_merges = _count_false_merges(doc_ids, expected_by_id, doc_to_cluster)

    # 3. 클러스터링 ARI (null 문서는 고유 라벨)
    true_labels = [
        expected_by_id[doc_id]["expected_cluster_group"] or f"SINGLE_{doc_id}"
        for doc_id in doc_ids
    ]
    pred_labels = [doc_to_cluster[doc_id] for doc_id in doc_ids]
    ari = float(adjusted_rand_score(true_labels, pred_labels))

    # 4. 태깅 정확도
    tagging = _score_tagging(docs, expected_by_id, tagging_by_id)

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
        **_tagging_metrics(tagging, n),
        "common_groups_doc_ids": common_groups_doc_ids,
    }


def _threshold_detail(thr_eval: ThresholdEvaluation) -> dict[str, Any]:
    return {
        "cross_sims_mean": thr_eval.cross_sims_mean,
        "cross_sims_std": thr_eval.cross_sims_std,
        "raw_similarity_threshold": thr_eval.raw_similarity_threshold,
        "clipped_similarity_threshold": thr_eval.clipped_similarity_threshold,
        "distance_threshold": thr_eval.distance_threshold,
        "was_clipped_low": thr_eval.was_clipped_low,
        "was_clipped_high": thr_eval.was_clipped_high,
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


def _combo_result(
    llm_model: str,
    emb_model: str,
    cand: ThresholdCandidate,
    thr_eval: ThresholdEvaluation,
    metrics: dict[str, Any],
    tagging_usage: dict[str, Any],
    embed_usage: dict[str, Any],
) -> dict[str, Any]:
    total_cost = Decimal(tagging_usage["estimated_cost_usd"]) + Decimal(embed_usage["estimated_cost_usd"])
    return {
        "llm_model": llm_model,
        "embedding_model": emb_model,
        "threshold_candidate": cand.name,
        "threshold_detail": _threshold_detail(thr_eval),
        "metrics": metrics,
        "usage": {
            "tagging": tagging_usage,
            "embedding": embed_usage,
            "combined_estimated_cost_usd": str(total_cost),
        },
    }


def _evaluate_llm_model(
    client: LLMClient,
    llm_model: str,
    pnl: Sequence[MonthlyPnl],
    docs: Sequence[ExplanationDoc],
    expected: Sequence[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """LLM 모델 하나에 대해 태깅 → (임베딩 2종 × 임계 2종) 채점 → 리포트 ③ 1회를 수행한다."""
    combo_results: list[dict[str, Any]] = []
    client.llm_model = llm_model
    before_tag = client.usage_summary()
    taggings = tag_with_temporary_ids(docs, client)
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
            combo_results.append(
                _combo_result(llm_model, emb_model, cand, thr_eval, metrics, tagging_usage, embed_usage)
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
    report_result = {
        "llm_model": llm_model,
        "verification_passed": report.verification_passed,
        "used_fallback": report.used_fallback,
        "section3_bullet_count": len(report.section3_reason_insights.narrative_bullets),
        "usage": rep_usage,
    }
    return combo_results, report_result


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
        model_combos, report_result = _evaluate_llm_model(client, llm_model, pnl, docs, expected)
        combo_results.extend(model_combos)
        report_results_by_llm[llm_model] = report_result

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


def _reproducibility_check(metrics: dict[str, Any], first_metrics: dict[str, Any]) -> dict[str, Any]:
    same_common_groups = metrics["common_groups_doc_ids"] == first_metrics["common_groups_doc_ids"]
    tag_hit_diff = abs(metrics["primary_tag_hits"] - first_metrics["primary_tag_hits"])
    reproduced = bool(metrics["passed"] and same_common_groups and tag_hit_diff <= 1)
    return {
        "passed_criteria": metrics["passed"],
        "same_common_groups": same_common_groups,
        "primary_tag_hit_diff": tag_hit_diff,
        "reproduced": reproduced,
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
    taggings = tag_with_temporary_ids(docs, client)
    tagging_usage = _usage_delta(before_tag, client.usage_summary(), model=llm_model)
    embed_texts = [build_embed_text(doc, t) for doc, t in zip(docs, taggings, strict=True)]

    before_emb = client.usage_summary()
    vectors = client.embed_texts(embed_texts, model=emb_model)
    embed_usage = _usage_delta(before_emb, client.usage_summary(), model=emb_model)

    thr_eval = cand.evaluate_threshold(vectors, taggings)
    clusters = cluster_reasons(docs, taggings, vectors, distance_threshold=thr_eval.distance_threshold)
    metrics = score_run(docs, expected, taggings, clusters)

    total_summary = client.log_summary()
    return {
        "executed_at_utc": datetime.now(timezone.utc).isoformat(),
        "use_mock": use_mock,
        "llm_model": llm_model,
        "embedding_model": emb_model,
        "threshold_candidate": cand.name,
        "threshold_detail": _threshold_detail(thr_eval),
        "metrics": metrics,
        "reproducibility_check": _reproducibility_check(metrics, selected["metrics"]),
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


def tag_with_temporary_ids(docs: Sequence[ExplanationDoc], client: LLMClient) -> list[TaggingResult]:
    """평가셋 계정 코드가 doc_id를 통해 태깅 프롬프트에 새지 않게 한다."""
    temporary_docs = [doc.model_copy(update={"doc_id": f"DOC_{idx:02d}"}) for idx, doc in enumerate(docs, 1)]
    taggings = tag_explanations(temporary_docs, client, batch_size=BATCH_SIZE)
    return [tag.model_copy(update={"doc_id": doc.doc_id}) for doc, tag in zip(docs, taggings, strict=True)]


def parse_sha256_manifest(manifest_path: Path) -> dict[str, str]:
    """`sha256sum` 형식(`{64자리 hex}  {filename}`)의 MANIFEST.sha256 파일을 파싱한다."""
    entries: dict[str, str] = {}
    for lineno, raw_line in enumerate(manifest_path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw_line.strip()
        if not line:
            continue
        match = re.fullmatch(r"([0-9a-f]{64})\s+\*?(.+)", line)
        if not match:
            raise ValueError(f"MANIFEST.sha256 형식 오류({manifest_path.name}:{lineno})")
        digest, filename = match.group(1), match.group(2).strip()
        if filename in entries:
            raise ValueError(f"MANIFEST.sha256 중복 항목: {filename}")
        entries[filename] = digest
    if not entries:
        raise ValueError(f"MANIFEST.sha256가 비어 있습니다: {manifest_path}")
    return entries


def verify_eval_dir_hashes(
    eval_dir: Path,
    expected_files_sha256: Mapping[str, str],
    *,
    required_files: Collection[str] | None = None,
) -> None:
    """확인 세트의 필수 파일들을 바이트 단위로 대조한다.

    `required_files`를 생략하면 기존 P1 확인 세트 네 파일(`HOLDOUT_HASHES`)을 요구한다.
    """
    expected_keys = set(HOLDOUT_HASHES) if required_files is None else set(required_files)
    if not expected_keys:
        raise ValueError("required_files는 1개 이상이어야 합니다")
    if set(expected_files_sha256) != expected_keys:
        raise ValueError("확인 세트 해시에는 필수 파일이 모두 필요합니다")
    for filename, expected_hash in expected_files_sha256.items():
        if expected_hash == "PENDING_FROM_A" or not re.fullmatch(r"[0-9a-f]{64}", expected_hash):
            raise ValueError(f"확인 세트 해시가 미확정입니다: {filename}")
        path = eval_dir / filename
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected_hash:
            raise ValueError(f"확인 세트 SHA-256 불일치: {filename}")


def build_v2_pre_registration(eval_dir: Path = EVAL_DIR) -> dict[str, Any]:
    _, docs, _ = load_eval_dataset(eval_dir)
    return {
        "base_commit": V2_BASE_COMMIT,
        "prompts_sha256": {
            "TAGGING_SYSTEM_PROMPT": sha256_text(TAGGING_SYSTEM_PROMPT),
            "SECTION3_SYSTEM_PROMPT": sha256_text(SECTION3_SYSTEM_PROMPT),
        },
        "clustering_exclusion_rule": "OTHER 또는 needs_followup=True 문서는 클러스터링 제외(단독 LOCAL_ISSUE), followup_doc_ids 유지",
        "llm_models": ["gpt-4o"],
        "embedding_models": list(V2_EMBEDDING_MODELS),
        "expected_calls": math.ceil(len(docs) / BATCH_SIZE) + len(V2_EMBEDDING_MODELS),
        "estimated_cost_usd_approx": "0.03",
        "threshold_candidates": [cand.to_spec_dict() for cand in V2_CANDIDATES],
        "holdout_selection_rule": HOLDOUT_SELECTION_RULE,
        "holdout_verification": {
            "eval_dir": "ai-data/analysis/mock_data/p1_eval_holdout",
            "expected_files_sha256": HOLDOUT_HASHES,
            "pass_criteria": "F1 >= 0.90, 오탐(FP) == 0, 오병합 == 0. 탐색 세트 통과 + 확인 세트 불합격이면 최종 불합격",
            "expected_calls_formula": "ceil(len(docs) / 10) + 1 (20건 기준 3회, 약 $0.02, 별도 승인 필요)",
        },
    }


def write_v2_pre_registration(path: Path = V2_RECORDED_RUNS_PATH, eval_dir: Path = EVAL_DIR) -> dict[str, Any]:
    payload = {"pre_registration": build_v2_pre_registration(eval_dir), "discovery": None, "holdout": None}
    with path.open("x", encoding="utf-8") as output:
        json.dump(payload, output, ensure_ascii=False, indent=2)
        output.write("\n")
    return payload


def read_v2_registration(path: Path, eval_dir: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("pre_registration") != build_v2_pre_registration(eval_dir):
        raise ValueError("v2 사전 고정값과 현재 프롬프트·후보·평가 설정이 일치하지 않습니다")
    return payload


def _write_v2(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _v2_labels(docs: Sequence[ExplanationDoc], taggings: Sequence[TaggingResult], clusters: Sequence[ClusterGroup]) -> list[dict[str, Any]]:
    cluster_map, scope_map = _predicted_cluster_map(clusters)
    return [
        {
            "doc_id": doc.doc_id,
            "primary_tag": tag.primary_tag.name,
            "impact_nature": tag.impact_nature.name,
            "needs_followup": tag.needs_followup,
            "predicted_scope": scope_map[doc.doc_id].value,
            "cluster_id": cluster_map[doc.doc_id],
        }
        for doc, tag in zip(docs, taggings, strict=True)
    ]


def _score_v2_candidates(
    docs: Sequence[ExplanationDoc], expected: Sequence[dict[str, Any]],
    taggings: Sequence[TaggingResult], vectors: Sequence[Sequence[float]], embedding_model: str,
    usage: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    results = []
    for cand in V2_CANDIDATES:
        clusters = cluster_reasons(
            docs, taggings, vectors, distance_threshold=cand.distance_threshold, mean_center=cand.mean_center,
        )
        results.append({
            "embedding_model": embedding_model,
            "threshold_candidate": cand.name,
            "metrics": score_run(docs, expected, taggings, clusters),
            "predictions": _v2_labels(docs, taggings, clusters),
            "usage": usage or {},
        })
    return results


def select_v2_holdout_candidate(results: Sequence[dict[str, Any]]) -> dict[str, Any] | None:
    for model in V2_EMBEDDING_MODELS:
        for cand in V2_CANDIDATES:
            for result in results:
                if (result["embedding_model"] == model and result["threshold_candidate"] == cand.name
                        and result["metrics"]["passed"]):
                    return {"embedding_model": model, "threshold_candidate": cand.name}
    return None


def run_v2_execute(path: Path = V2_RECORDED_RUNS_PATH, eval_dir: Path = EVAL_DIR, *, use_mock: bool = False) -> dict[str, Any]:
    payload = read_v2_registration(path, eval_dir)
    if payload["discovery"] is not None:
        raise ValueError("v2 탐색 실행 결과가 이미 기록되어 있습니다")
    for model in V2_EMBEDDING_MODELS:
        if (V2_CACHE_DIR / f"gpt-4o_{model}.json").exists():
            raise ValueError(f"v2 캐시가 이미 존재합니다: {model}")
    _, docs, expected = load_eval_dataset(eval_dir)
    expected_calls = payload["pre_registration"]["expected_calls"]
    print(f"[v2 탐색 실행 계획] 입력 건수={len(docs)}건, 예상 호출={expected_calls}회, 호출 상한={MAX_CALLS_PER_EXECUTION}회")
    client = LLMClient(llm_model="gpt-4o", max_calls=MAX_CALLS_PER_EXECUTION,
                       max_tokens=EVAL_MAX_TOKENS, max_estimated_cost_usd=MAX_ESTIMATED_COST_USD, use_mock=use_mock)
    client.check_dry_run(len(docs), expected_calls)
    before_tag = client.usage_summary()
    taggings = tag_with_temporary_ids(docs, client)
    tagging_usage = _usage_delta(before_tag, client.usage_summary(), model="gpt-4o")
    texts = [build_embed_text(doc, tag) for doc, tag in zip(docs, taggings, strict=True)]
    results = []
    V2_CACHE_DIR.mkdir(exist_ok=True)
    for model in V2_EMBEDDING_MODELS:
        before_embed = client.usage_summary()
        vectors = client.embed_texts(texts, model=model)
        embedding_usage = _usage_delta(before_embed, client.usage_summary(), model=model)
        cache = {"embedding_model": model, "taggings": [tag.model_dump(mode="json") for tag in taggings], "vectors": vectors}
        cache_path = V2_CACHE_DIR / f"gpt-4o_{model}.json"
        with cache_path.open("x", encoding="utf-8") as output:
            json.dump(cache, output, ensure_ascii=False)
        results.extend(_score_v2_candidates(docs, expected, taggings, vectors, model,
                                            {"tagging": tagging_usage, "embedding": embedding_usage}))
    payload["discovery"] = {"results": results, "selected_for_holdout": select_v2_holdout_candidate(results),
                            "total_usage": _total_usage_dict(client.usage_summary())}
    _write_v2(path, payload)
    return payload


def run_v2_offline_score(path: Path, cache_path: Path, eval_dir: Path = EVAL_DIR) -> dict[str, Any]:
    payload = read_v2_registration(path, eval_dir)
    _, docs, expected = load_eval_dataset(eval_dir)
    cache_files = sorted(cache_path.glob("gpt-4o_*.json")) if cache_path.is_dir() else [cache_path]
    if not cache_files:
        raise ValueError("v2 로컬 캐시를 찾을 수 없습니다")
    results = []
    for file in cache_files:
        cache = json.loads(file.read_text(encoding="utf-8"))
        model = cache["embedding_model"]
        if model not in V2_EMBEDDING_MODELS:
            raise ValueError(f"사전 고정되지 않은 임베딩 모델: {model}")
        taggings = [TaggingResult.model_validate(row) for row in cache["taggings"]]
        if [tag.doc_id for tag in taggings] != [doc.doc_id for doc in docs] or len(cache["vectors"]) != len(docs):
            raise ValueError("캐시와 평가셋 문서 순서가 일치하지 않습니다")
        results.extend(_score_v2_candidates(docs, expected, taggings, cache["vectors"], model))
    return {"results": results, "selected_for_holdout": select_v2_holdout_candidate(results)}


def run_v2_holdout_execute(
    path: Path, eval_dir: Path, embedding: str, candidate: str, *, use_mock: bool = False,
) -> dict[str, Any]:
    payload = read_v2_registration(path, path.parent)
    selected = (payload.get("discovery") or {}).get("selected_for_holdout")
    if selected != {"embedding_model": embedding, "threshold_candidate": candidate}:
        raise ValueError("탐색 세트에서 확정한 1개 조합과 일치하지 않습니다")
    verify_eval_dir_hashes(eval_dir, payload["pre_registration"]["holdout_verification"]["expected_files_sha256"])
    if payload.get("holdout") is not None:
        raise ValueError("확인 세트 결과가 이미 기록되어 있습니다")
    _, docs, expected = load_eval_dataset(eval_dir)
    expected_calls = math.ceil(len(docs) / BATCH_SIZE) + 1
    print(
        f"[v2 확인 세트 실행 계획] 입력 건수={len(docs)}건, 예상 호출={expected_calls}회, "
        f"호출 상한={MAX_CALLS_PER_EXECUTION}회"
    )
    client = LLMClient(llm_model="gpt-4o", embedding_model=embedding, max_calls=MAX_CALLS_PER_EXECUTION,
                       max_tokens=EVAL_MAX_TOKENS, max_estimated_cost_usd=MAX_ESTIMATED_COST_USD, use_mock=use_mock)
    client.check_dry_run(len(docs), expected_calls)
    taggings = tag_with_temporary_ids(docs, client)
    texts = [build_embed_text(doc, tag) for doc, tag in zip(docs, taggings, strict=True)]
    vectors = client.embed_texts(texts, model=embedding)
    cand = next(c for c in V2_CANDIDATES if c.name == candidate)
    clusters = cluster_reasons(docs, taggings, vectors, distance_threshold=cand.distance_threshold,
                               mean_center=cand.mean_center)
    payload["holdout"] = {
        "embedding_model": embedding, "threshold_candidate": candidate,
        "metrics": score_run(docs, expected, taggings, clusters),
        "predictions": _v2_labels(docs, taggings, clusters),
        "usage": {"total": _total_usage_dict(client.usage_summary())},
    }
    _write_v2(path, payload)
    return payload


# ---------- 안 C: 임베딩 텍스트 변형 사전 고정 & 캐시 태깅 재사용 (2회, <$0.001) ----------
V2C_RECORDED_RUNS_PATH = EVAL_DIR / "recorded_runs_v2c.json"
V2C_BASE_COMMIT = "c8acb03"
V2C_EMBEDDING_MODEL = "text-embedding-3-large"
V2C_EXPECTED_TAGGING_CACHE_SHA256 = "369edc743a1493b95acfb8c76ea552eeb3d9e81a970d71d757be23def2c28b3d"
V2C_TEXT_VARIANTS: tuple[tuple[str, str], ...] = (
    ("tag_nature", "리서치 01 원안 프리픽스([태그|성격] normalized_cause, sheet_type 제거)"),
    ("cause_only", "프리픽스 제거(순수 normalized_cause만 임베딩)"),
)
V2C_CANDIDATES: tuple[FixedThresholdCandidate, ...] = tuple(
    cand for cand in V2_CANDIDATES if not cand.mean_center
)
V2C_HOLDOUT_SELECTION_RULE = (
    "안 C 4결과(텍스트 변형 2 × 원공간 후보 2) 중 합격(F1>=0.90, FP=0, 오병합=0)만 대상, "
    "변형 tag_nature → cause_only 순, 같은 변형 안에서는 raw_d045 → raw_d040 순으로 첫 합격 1개를 확정. "
    "합격이 없으면 확인 세트를 실행하지 않음."
)


def tagging_cache_sha256(taggings_raw: Sequence[dict[str, Any]]) -> str:
    canonical = json.dumps(list(taggings_raw), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def verify_v2c_tagging_cache(
    taggings_raw: Sequence[dict[str, Any]],
    taggings: Sequence[TaggingResult],
    expected_sha256: str,
    v2_recorded_path: Path | None = None,
) -> None:
    """재사용할 태깅 캐시의 SHA-256 및 recorded_runs_v2.json 문서별 예측 일치 여부를 검증한다."""
    actual_sha256 = tagging_cache_sha256(taggings_raw)
    if actual_sha256 != expected_sha256:
        raise ValueError(f"태깅 캐시 SHA-256 불일치: expected={expected_sha256}, actual={actual_sha256}")
    if v2_recorded_path is not None and v2_recorded_path.is_file():
        v2_data = json.loads(v2_recorded_path.read_text(encoding="utf-8"))
        discovery = v2_data.get("discovery") or {}
        v2_results = discovery.get("results") or []
        if v2_results:
            expected_labels = [
                (row["doc_id"], row["primary_tag"], row["impact_nature"], row["needs_followup"])
                for row in v2_results[0]["predictions"]
            ]
            actual_labels = [
                (tag.doc_id, tag.primary_tag.name, tag.impact_nature.name, tag.needs_followup)
                for tag in taggings
            ]
            if actual_labels != expected_labels:
                raise ValueError("태깅 캐시가 recorded_runs_v2.json 문서별 예측 라벨과 일치하지 않습니다")


def build_v2c_embed_text(tagging: TaggingResult, variant: str) -> str:
    if variant == "tag_nature":
        return f"[{tagging.primary_tag.value}|{tagging.impact_nature.value}] {tagging.normalized_cause}"
    if variant == "cause_only":
        return tagging.normalized_cause
    raise ValueError(f"지원하지 않는 안 C 텍스트 변형입니다: {variant}")


def build_v2c_pre_registration() -> dict[str, Any]:
    return {
        "base_commit": V2C_BASE_COMMIT,
        "prompts_sha256": {
            "TAGGING_SYSTEM_PROMPT": sha256_text(TAGGING_SYSTEM_PROMPT),
            "SECTION3_SYSTEM_PROMPT": sha256_text(SECTION3_SYSTEM_PROMPT),
        },
        "clustering_exclusion_rule": "OTHER 또는 needs_followup=True 문서는 클러스터링 제외(단독 LOCAL_ISSUE), followup_doc_ids 유지",
        "tagging_source": "로컬 캐시(.eval_cache/gpt-4o_text-embedding-3-large.json)의 2차 탐색 gpt-4o 태깅 재사용 (태깅 호출 0회)",
        "expected_tagging_cache_sha256": V2C_EXPECTED_TAGGING_CACHE_SHA256,
        "embedding_model": V2C_EMBEDDING_MODEL,
        "text_variants": [{"name": name, "description": desc} for name, desc in V2C_TEXT_VARIANTS],
        "expected_calls": len(V2C_TEXT_VARIANTS),
        "max_calls_per_execution": MAX_CALLS_PER_EXECUTION,
        "max_estimated_cost_usd": str(MAX_ESTIMATED_COST_USD),
        "estimated_cost_usd_approx": "<0.001",
        "threshold_candidates": [cand.to_spec_dict() for cand in V2C_CANDIDATES],
        "holdout_selection_rule": V2C_HOLDOUT_SELECTION_RULE,
        "production_update_rule": "안 C 탐색 합격 시, 운영 build_embed_text 및 기본값(mean_center, 임계값)을 바꾸는 코드 PR을 확인 세트 실행 전에 병합한다",
        "holdout_verification": {
            "eval_dir": "ai-data/analysis/mock_data/p1_eval_holdout",
            "expected_files_sha256": HOLDOUT_HASHES,
            "pass_criteria": "F1 >= 0.90, 오탐(FP) == 0, 오병합 == 0. 탐색 세트 통과 + 확인 세트 불합격이면 최종 불합격",
            "expected_calls_formula": "ceil(len(docs) / 10) + 1 (20건 기준 3회, 약 $0.02, 별도 승인 필요)",
        },
    }


def write_v2c_pre_registration(path: Path = V2C_RECORDED_RUNS_PATH) -> dict[str, Any]:
    if path.exists():
        raise FileExistsError(f"안 C 사전 고정 파일이 이미 존재합니다: {path}")
    payload = {"pre_registration": build_v2c_pre_registration(), "experiment": None, "holdout": None}
    _write_v2(path, payload)
    return payload


def read_v2c_registration(path: Path = V2C_RECORDED_RUNS_PATH) -> dict[str, Any]:
    if not path.is_file():
        raise ValueError(f"안 C 사전 고정 파일이 없습니다: {path}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("pre_registration") != build_v2c_pre_registration():
        raise ValueError("안 C 사전 고정 스냅샷이 현재 코드의 프롬프트·변형·후보 정의와 다릅니다")
    return payload


def select_v2c_holdout_candidate(results: Sequence[dict[str, Any]]) -> dict[str, str] | None:
    variant_order = {name: i for i, (name, _) in enumerate(V2C_TEXT_VARIANTS)}
    cand_order = {cand.name: i for i, cand in enumerate(V2C_CANDIDATES)}
    passed = [row for row in results if row["metrics"]["passed"]]
    if not passed:
        return None
    best = min(passed, key=lambda row: (variant_order[row["text_variant"]], cand_order[row["threshold_candidate"]]))
    return {
        "embedding_model": V2C_EMBEDDING_MODEL,
        "text_variant": best["text_variant"],
        "threshold_candidate": best["threshold_candidate"],
    }


def _verified_v2c_taggings(
    cache: dict[str, Any], docs: Sequence[ExplanationDoc], payload: dict[str, Any], eval_dir: Path,
) -> list[TaggingResult]:
    taggings = [TaggingResult.model_validate(row) for row in cache["taggings"]]
    if [tag.doc_id for tag in taggings] != [doc.doc_id for doc in docs]:
        raise ValueError("태깅 캐시와 평가셋 문서 순서가 일치하지 않습니다")
    verify_v2c_tagging_cache(
        cache["taggings"],
        taggings,
        payload["pre_registration"]["expected_tagging_cache_sha256"],
        eval_dir / "recorded_runs_v2.json",
    )
    return taggings


def _write_v2c_variant_cache(variant: str, taggings_raw: Any, vectors: Any) -> None:
    variant_cache = V2_CACHE_DIR / f"v2c_{variant}_{V2C_EMBEDDING_MODEL}.json"
    if variant_cache.exists():
        return
    with variant_cache.open("x", encoding="utf-8") as output:
        json.dump(
            {"text_variant": variant, "embedding_model": V2C_EMBEDDING_MODEL,
             "taggings": taggings_raw, "vectors": vectors},
            output, ensure_ascii=False,
        )


def run_v2c_execute(
    path: Path = V2C_RECORDED_RUNS_PATH,
    cache_path: Path = V2_CACHE_DIR / f"gpt-4o_{V2C_EMBEDDING_MODEL}.json",
    eval_dir: Path = EVAL_DIR,
    *,
    use_mock: bool = False,
) -> dict[str, Any]:
    payload = read_v2c_registration(path)
    if payload.get("experiment") is not None:
        raise ValueError("안 C 실행 결과가 이미 기록되어 있습니다")
    if not cache_path.is_file():
        raise ValueError(f"재사용할 태깅 캐시가 없습니다: {cache_path}")
    _, docs, expected = load_eval_dataset(eval_dir)
    cache = json.loads(cache_path.read_text(encoding="utf-8"))
    taggings = _verified_v2c_taggings(cache, docs, payload, eval_dir)

    expected_calls = len(V2C_TEXT_VARIANTS)
    print(
        f"[안 C 실행 계획] 입력 건수={len(docs)}건, 태깅=캐시 재사용(0회), "
        f"예상 임베딩 호출={expected_calls}회({V2C_EMBEDDING_MODEL}), 호출 상한={MAX_CALLS_PER_EXECUTION}회"
    )
    client = LLMClient(
        llm_model="gpt-4o", embedding_model=V2C_EMBEDDING_MODEL,
        max_calls=MAX_CALLS_PER_EXECUTION, max_estimated_cost_usd=MAX_ESTIMATED_COST_USD, use_mock=use_mock,
    )
    client.check_dry_run(len(docs), expected_calls)

    results: list[dict[str, Any]] = []
    V2_CACHE_DIR.mkdir(exist_ok=True)
    for variant, _ in V2C_TEXT_VARIANTS:
        texts = [build_v2c_embed_text(tag, variant) for tag in taggings]
        before = client.usage_summary()
        vectors = client.embed_texts(texts, model=V2C_EMBEDDING_MODEL)
        emb_usage = _usage_delta(before, client.usage_summary(), model=V2C_EMBEDDING_MODEL)
        _write_v2c_variant_cache(variant, cache["taggings"], vectors)
        for cand in V2C_CANDIDATES:
            clusters = cluster_reasons(
                docs, taggings, vectors, distance_threshold=cand.distance_threshold, mean_center=cand.mean_center,
            )
            results.append({
                "text_variant": variant,
                "embedding_model": V2C_EMBEDDING_MODEL,
                "threshold_candidate": cand.name,
                "metrics": score_run(docs, expected, taggings, clusters),
                "predictions": _v2_labels(docs, taggings, clusters),
                "usage": {"embedding": emb_usage},
            })

    payload["experiment"] = {
        "results": results,
        "selected_for_holdout": select_v2c_holdout_candidate(results),
        "total_usage": _total_usage_dict(client.usage_summary()),
    }
    _write_v2(path, payload)
    return payload


def run_v2c_holdout_execute(
    path: Path,
    eval_dir: Path,
    variant: str,
    candidate: str,
    *,
    use_mock: bool = False,
) -> dict[str, Any]:
    """안 C에서 확정된 1개 (텍스트 변형, 임계 후보) 조합으로 확인 세트를 1회 실행한다."""
    payload = read_v2c_registration(path)
    selected = (payload.get("experiment") or {}).get("selected_for_holdout")
    if selected != {
        "embedding_model": V2C_EMBEDDING_MODEL,
        "text_variant": variant,
        "threshold_candidate": candidate,
    }:
        raise ValueError("안 C 탐색에서 확정한 1개 조합과 일치하지 않습니다")
    verify_eval_dir_hashes(eval_dir, payload["pre_registration"]["holdout_verification"]["expected_files_sha256"])
    if payload.get("holdout") is not None:
        raise ValueError("안 C 확인 세트 결과가 이미 기록되어 있습니다")
    _, docs, expected = load_eval_dataset(eval_dir)
    expected_calls = math.ceil(len(docs) / BATCH_SIZE) + 1
    print(
        f"[안 C 확인 세트 실행 계획] 입력 건수={len(docs)}건, 예상 호출={expected_calls}회, "
        f"호출 상한={MAX_CALLS_PER_EXECUTION}회"
    )
    client = LLMClient(
        llm_model="gpt-4o", embedding_model=V2C_EMBEDDING_MODEL,
        max_calls=MAX_CALLS_PER_EXECUTION, max_tokens=EVAL_MAX_TOKENS,
        max_estimated_cost_usd=MAX_ESTIMATED_COST_USD, use_mock=use_mock,
    )
    client.check_dry_run(len(docs), expected_calls)
    taggings = tag_with_temporary_ids(docs, client)
    texts = [build_v2c_embed_text(tag, variant) for tag in taggings]
    vectors = client.embed_texts(texts, model=V2C_EMBEDDING_MODEL)
    cand = next(c for c in V2C_CANDIDATES if c.name == candidate)
    clusters = cluster_reasons(
        docs, taggings, vectors, distance_threshold=cand.distance_threshold, mean_center=cand.mean_center,
    )
    payload["holdout"] = {
        "embedding_model": V2C_EMBEDDING_MODEL,
        "text_variant": variant,
        "threshold_candidate": candidate,
        "metrics": score_run(docs, expected, taggings, clusters),
        "predictions": _v2_labels(docs, taggings, clusters),
        "usage": {"total": _total_usage_dict(client.usage_summary())},
    }
    _write_v2(path, payload)
    return payload


# ---------- 안 D: 사후 선택 1조합(cause_only + raw_d045 + large + gpt-4o) 확인 세트 1회 검증 ----------
V2D_RECORDED_RUNS_PATH = EVAL_DIR / "recorded_runs_v2d.json"
V2D_BASE_COMMIT = "06e158d"
V2D_LLM_MODEL = "gpt-4o"
V2D_EMBEDDING_MODEL = "text-embedding-3-large"
V2D_TEXT_VARIANT = "cause_only"
V2D_THRESHOLD_CANDIDATE = "raw_d045"


def build_v2d_pre_registration() -> dict[str, Any]:
    return {
        "base_commit": V2D_BASE_COMMIT,
        "prompts_sha256": {
            "TAGGING_SYSTEM_PROMPT": sha256_text(TAGGING_SYSTEM_PROMPT),
            "SECTION3_SYSTEM_PROMPT": sha256_text(SECTION3_SYSTEM_PROMPT),
        },
        "clustering_exclusion_rule": "OTHER 또는 needs_followup=True 문서는 클러스터링 제외(단독 LOCAL_ISSUE), followup_doc_ids 유지",
        "selection_disclosure": (
            "안 C 4결과 중 최선이며 탐색 세트 기준(FP 0, 오병합 0)은 못 채운 후보를 사후 선택했다. "
            "탐색 세트의 잔여 1쌍(EXP_202610_ORG_SALES_OPEX_05 ↔ EXP_202610_ORG_SUP_OPEX_05)은 한계로 기록한다."
        ),
        "selected_configuration": {
            "llm_model": V2D_LLM_MODEL,
            "embedding_model": V2D_EMBEDDING_MODEL,
            "text_variant": V2D_TEXT_VARIANT,
            "threshold_candidate": V2D_THRESHOLD_CANDIDATE,
            "distance_threshold": DEFAULT_DISTANCE_THRESHOLD,
            "mean_center": DEFAULT_MEAN_CENTER,
            "uses_production_defaults": True,
        },
        "production_code_alignment": (
            "운영 코드 PR(#385, 병합 커밋 06e158d)을 확인 세트 실행 전에 병합 완료. "
            "확인 세트 러너는 운영 build_embed_text(cause_only)와 운영 cluster_reasons 기본값"
            "(mean_center=False, distance_threshold=0.45)을 그대로 호출한다."
        ),
        "expected_calls": 3,
        "expected_calls_breakdown": "gpt-4o 태깅 2회(ceil(20/10)) + text-embedding-3-large 임베딩 1회 = 총 3회",
        "max_calls_per_execution": MAX_CALLS_PER_EXECUTION,
        "max_estimated_cost_usd": str(MAX_ESTIMATED_COST_USD),
        "estimated_cost_usd_approx": "0.02",
        "holdout_not_inspected": (
            "ai-data/analysis/mock_data/p1_eval_holdout/ 내용은 사전 고정 시점까지 열람하지 않았음 "
            "(MANIFEST.sha256 해시 대조만 수행)"
        ),
        "holdout_verification": {
            "eval_dir": "ai-data/analysis/mock_data/p1_eval_holdout",
            "expected_files_sha256": HOLDOUT_HASHES,
            "pass_criteria": "확인 세트에서 F1 >= 0.90, 오탐(FP) == 0, 오병합 == 0",
            "failure_policy": "확인 세트에서 실패하면 그 세트는 소진된 것으로 보고, 안 B(LLM 2단계 검증)를 새 확인 세트와 함께 진행한다",
            "expected_calls_formula": "ceil(len(docs) / 10) + 1 (20건 기준 3회, 약 $0.02, 사전 고정 PR 확인 후 별도 승인 필요)",
        },
    }


def write_v2d_pre_registration(path: Path = V2D_RECORDED_RUNS_PATH) -> dict[str, Any]:
    if path.exists():
        raise FileExistsError(f"안 D 사전 고정 파일이 이미 존재합니다: {path}")
    payload = {"pre_registration": build_v2d_pre_registration(), "holdout": None}
    _write_v2(path, payload)
    return payload


def read_v2d_registration(path: Path = V2D_RECORDED_RUNS_PATH) -> dict[str, Any]:
    if not path.is_file():
        raise ValueError(f"안 D 사전 고정 파일이 없습니다: {path}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("pre_registration") != build_v2d_pre_registration():
        raise ValueError("안 D 사전 고정 스냅샷이 현재 코드의 프롬프트·운영 기본값·평가 설정과 다릅니다")
    return payload


def run_v2d_holdout_execute(
    path: Path = V2D_RECORDED_RUNS_PATH,
    eval_dir: Path = HOLDOUT_EVAL_DIR,
    *,
    use_mock: bool = False,
) -> dict[str, Any]:
    """안 D 사전 고정 조합(운영 build_embed_text + 운영 cluster_reasons 기본값)으로 확인 세트를 1회 실행한다."""
    payload = read_v2d_registration(path)
    verify_eval_dir_hashes(eval_dir, payload["pre_registration"]["holdout_verification"]["expected_files_sha256"])
    if payload.get("holdout") is not None:
        raise ValueError("안 D 확인 세트 결과가 이미 기록되어 있습니다")
    _, docs, expected = load_eval_dataset(eval_dir)
    expected_calls = math.ceil(len(docs) / BATCH_SIZE) + 1
    print(
        f"[안 D 확인 세트 실행 계획] 입력 건수={len(docs)}건, 예상 호출={expected_calls}회, "
        f"호출 상한={MAX_CALLS_PER_EXECUTION}회"
    )
    client = LLMClient(
        llm_model=V2D_LLM_MODEL,
        embedding_model=V2D_EMBEDDING_MODEL,
        max_calls=MAX_CALLS_PER_EXECUTION,
        max_tokens=EVAL_MAX_TOKENS,
        max_estimated_cost_usd=MAX_ESTIMATED_COST_USD,
        use_mock=use_mock,
    )
    client.check_dry_run(len(docs), expected_calls)
    taggings = tag_with_temporary_ids(docs, client)
    texts = [build_embed_text(doc, tag) for doc, tag in zip(docs, taggings, strict=True)]
    vectors = client.embed_texts(texts, model=V2D_EMBEDDING_MODEL)
    clusters = cluster_reasons(docs, taggings, vectors)
    payload["holdout"] = {
        "llm_model": V2D_LLM_MODEL,
        "embedding_model": V2D_EMBEDDING_MODEL,
        "text_variant": V2D_TEXT_VARIANT,
        "threshold_candidate": V2D_THRESHOLD_CANDIDATE,
        "distance_threshold": DEFAULT_DISTANCE_THRESHOLD,
        "mean_center": DEFAULT_MEAN_CENTER,
        "metrics": score_run(docs, expected, taggings, clusters),
        "predictions": _v2_labels(docs, taggings, clusters),
        "usage": {"total": _total_usage_dict(client.usage_summary())},
    }
    _write_v2(path, payload)
    return payload


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="P1 20건 평가셋 모델·임계값 비교 평가")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--dry-run", action="store_true")
    modes.add_argument("--v2-pre-register", action="store_true")
    modes.add_argument("--v2-execute", action="store_true")
    modes.add_argument("--v2-offline-score", action="store_true")
    modes.add_argument("--v2-holdout-execute", action="store_true")
    modes.add_argument("--verify-holdout-hashes", type=Path, metavar="RECORDED_RUNS_V2_JSON")
    modes.add_argument("--v2c-pre-register", action="store_true")
    modes.add_argument("--v2c-execute", action="store_true")
    modes.add_argument("--v2c-holdout-execute", action="store_true")
    modes.add_argument("--v2d-pre-register", action="store_true")
    modes.add_argument("--v2d-holdout-execute", action="store_true")
    parser.add_argument("--execute", action="store_true", help="실제 OpenAI API 호출 실행 (미지정 시 dry-run만 수행)")
    parser.add_argument("--with-rerun", action="store_true", help="첫 실행 후 채택 조합 1회 재실행(3회)까지 이어서 수행")
    parser.add_argument("--output", type=Path, default=RECORDED_RUNS_PATH, help="결과 기록 JSON 경로")
    parser.add_argument("--eval-dir", type=Path, default=EVAL_DIR)
    parser.add_argument("--from-cache", type=Path)
    parser.add_argument("--embedding", choices=V2_EMBEDDING_MODELS)
    parser.add_argument("--candidate", choices=[cand.name for cand in V2_CANDIDATES])
    parser.add_argument("--variant", choices=[name for name, _ in V2C_TEXT_VARIANTS])
    return parser


def _main_v2d_holdout(args: argparse.Namespace, v2d_path: Path) -> None:
    holdout_dir = args.eval_dir if args.eval_dir != EVAL_DIR else HOLDOUT_EVAL_DIR
    payload = read_v2d_registration(v2d_path)
    verify_eval_dir_hashes(
        holdout_dir, payload["pre_registration"]["holdout_verification"]["expected_files_sha256"]
    )
    if not args.execute:
        print(
            f"[안 D 확인 세트 실행 계획] 예상 호출={payload['pre_registration']['expected_calls']}회 "
            f"({payload['pre_registration']['expected_calls_breakdown']}), "
            f"호출 상한={MAX_CALLS_PER_EXECUTION}회, 확인 세트 SHA-256 일치"
        )
        print(
            "[DRY-RUN 종료] 실제 API를 호출하지 않았습니다. "
            "실호출은 --v2d-holdout-execute --execute를 함께 전달하세요."
        )
        return
    run_v2d_holdout_execute(v2d_path, holdout_dir)
    print("안 D 확인 세트 실행 완료")


def _main_v2c_execute(args: argparse.Namespace, v2c_path: Path) -> None:
    cache_path = args.from_cache or (V2_CACHE_DIR / f"gpt-4o_{V2C_EMBEDDING_MODEL}.json")
    if not args.execute:
        read_v2c_registration(v2c_path)
        _, docs, _ = load_eval_dataset(args.eval_dir)
        print(
            f"[안 C 실행 계획] 입력 건수={len(docs)}건, 태깅=캐시 재사용(0회), "
            f"예상 임베딩 호출={len(V2C_TEXT_VARIANTS)}회({V2C_EMBEDDING_MODEL}), 호출 상한={MAX_CALLS_PER_EXECUTION}회"
        )
        print("[DRY-RUN 종료] 실제 API를 호출하지 않았습니다. 실호출은 --v2c-execute --execute를 함께 전달하세요.")
        return
    run_v2c_execute(v2c_path, cache_path, args.eval_dir)
    print("안 C 실행 완료")


def _main_v2c_holdout(parser: argparse.ArgumentParser, args: argparse.Namespace, v2c_path: Path) -> None:
    if args.variant is None or args.candidate is None:
        parser.error("--v2c-holdout-execute에는 --variant와 --candidate가 필요합니다")
    if not args.execute:
        _, docs, _ = load_eval_dataset(args.eval_dir)
        expected_calls = math.ceil(len(docs) / BATCH_SIZE) + 1
        print(
            f"[안 C 확인 세트 실행 계획] 입력 건수={len(docs)}건, 예상 호출={expected_calls}회, "
            f"호출 상한={MAX_CALLS_PER_EXECUTION}회"
        )
        print(
            "[DRY-RUN 종료] 실제 API를 호출하지 않았습니다. "
            "실호출은 --v2c-holdout-execute --execute를 함께 전달하세요."
        )
        return
    run_v2c_holdout_execute(v2c_path, args.eval_dir, args.variant, args.candidate)
    print("안 C 확인 세트 실행 완료")


def _main_v2_execute(args: argparse.Namespace, v2_path: Path) -> None:
    payload = read_v2_registration(v2_path, args.eval_dir)
    _, docs, _ = load_eval_dataset(args.eval_dir)
    expected_calls = payload["pre_registration"]["expected_calls"]
    if not args.execute:
        print(
            f"[v2 탐색 실행 계획] 입력 건수={len(docs)}건, 예상 호출={expected_calls}회, "
            f"호출 상한={MAX_CALLS_PER_EXECUTION}회"
        )
        print("[DRY-RUN 종료] 실제 API를 호출하지 않았습니다. 실호출은 --v2-execute --execute를 함께 전달하세요.")
        return
    run_v2_execute(v2_path, args.eval_dir)
    print("v2 탐색 실행 완료")


def _main_v2_holdout(parser: argparse.ArgumentParser, args: argparse.Namespace, v2_path: Path) -> None:
    if args.embedding is None or args.candidate is None:
        parser.error("--v2-holdout-execute에는 --embedding과 --candidate가 필요합니다")
    if not args.execute:
        _, docs, _ = load_eval_dataset(args.eval_dir)
        expected_calls = math.ceil(len(docs) / BATCH_SIZE) + 1
        print(
            f"[v2 확인 세트 실행 계획] 입력 건수={len(docs)}건, 예상 호출={expected_calls}회, "
            f"호출 상한={MAX_CALLS_PER_EXECUTION}회"
        )
        print(
            "[DRY-RUN 종료] 실제 API를 호출하지 않았습니다. "
            "실호출은 --v2-holdout-execute --execute를 함께 전달하세요."
        )
        return
    run_v2_holdout_execute(v2_path, args.eval_dir, args.embedding, args.candidate)
    print("v2 확인 세트 실행 완료")


def _main_v1(args: argparse.Namespace) -> None:
    if not args.execute:
        print_dry_run_summary(build_pre_registration(args.eval_dir))
        print("\n[DRY-RUN 종료] 실제 API를 호출하지 않았습니다.")
        return

    if args.output.exists() and json.loads(args.output.read_text(encoding="utf-8")).get("initial_run") is not None:
        raise ValueError(f"1차 실행 결과가 이미 기록되어 있어 덮어쓸 수 없습니다: {args.output}")
    payload = write_pre_registration(args.output, args.eval_dir)
    print_dry_run_summary(payload["pre_registration"])
    print(f"- 사전 고정 기록 완료: {args.output}")

    initial = run_initial_evaluation(eval_dir=args.eval_dir, confirm_over_threshold=True)
    payload["initial_run"] = initial
    if args.with_rerun:
        payload["rerun_confirmation"] = run_rerun_confirmation(initial, eval_dir=args.eval_dir)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\n[실행 완료] 결과가 {args.output}에 저장되었습니다.")


def main() -> None:
    parser = _build_arg_parser()
    args = parser.parse_args()

    if args.execute and any((args.dry_run, args.v2_pre_register, args.v2_offline_score,
                             args.verify_holdout_hashes, args.v2c_pre_register, args.v2d_pre_register)):
        parser.error(
            "--execute는 --v2-execute, --v2-holdout-execute, --v2c-execute, "
            "--v2c-holdout-execute, --v2d-holdout-execute 외 모드와 함께 쓸 수 없습니다"
        )
    v2_path = (EVAL_DIR if args.v2_holdout_execute else args.eval_dir) / "recorded_runs_v2.json"
    v2c_path = (EVAL_DIR if args.v2c_holdout_execute else args.eval_dir) / "recorded_runs_v2c.json"
    v2d_path = (EVAL_DIR if args.v2d_holdout_execute else args.eval_dir) / "recorded_runs_v2d.json"
    if args.v2d_pre_register:
        write_v2d_pre_registration(v2d_path)
        print(f"안 D 사전 고정 완료: {v2d_path}")
    elif args.v2d_holdout_execute:
        _main_v2d_holdout(args, v2d_path)
    elif args.v2c_pre_register:
        write_v2c_pre_registration(v2c_path)
        print(f"안 C 사전 고정 완료: {v2c_path}")
    elif args.v2c_execute:
        _main_v2c_execute(args, v2c_path)
    elif args.v2c_holdout_execute:
        _main_v2c_holdout(parser, args, v2c_path)
    elif args.verify_holdout_hashes:
        registered = json.loads(args.verify_holdout_hashes.read_text(encoding="utf-8"))["pre_registration"]
        verify_eval_dir_hashes(args.eval_dir if args.eval_dir != EVAL_DIR else HOLDOUT_EVAL_DIR,
                               registered["holdout_verification"]["expected_files_sha256"])
        print("확인 세트 SHA-256 일치")
    elif args.v2_pre_register:
        write_v2_pre_registration(v2_path, args.eval_dir)
        print(f"v2 사전 고정 완료: {v2_path}")
    elif args.v2_execute:
        _main_v2_execute(args, v2_path)
    elif args.v2_offline_score:
        if args.from_cache is None:
            parser.error("--v2-offline-score에는 --from-cache가 필요합니다")
        result = run_v2_offline_score(v2_path, args.from_cache, args.eval_dir)
        print(json.dumps({"selected_for_holdout": result["selected_for_holdout"]}, ensure_ascii=False))
    elif args.v2_holdout_execute:
        _main_v2_holdout(parser, args, v2_path)
    else:
        _main_v1(args)


if __name__ == "__main__":
    main()
