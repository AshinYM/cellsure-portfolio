"""P1 20건 평가 스크립트(`eval_p1_models.py`) 100% Mock 단위 테스트."""
from __future__ import annotations

from decimal import Decimal

import pytest

from contracts import ClusterGroup, ClusterScope, ImpactNature, ReasonTag, TaggingResult
from eval_p1_models import (
    BASE_COMMIT,
    EVAL_MAX_TOKENS,
    THRESHOLD_CANDIDATES,
    build_pre_registration,
    load_eval_dataset,
    score_run,
    select_best_combo,
)


def test_pre_registration_matches_agreed_dry_run_plan() -> None:
    pre = build_pre_registration()
    assert pre["base_commit"] == BASE_COMMIT
    assert pre["dataset"]["explanation_count"] == 20
    assert pre["dataset"]["tagging_input_fields"] == ["doc_id", "text", "org_name", "sheet_type"]
    cfg = pre["execution_config"]
    assert len(cfg["model_combos"]) == 4
    assert cfg["temperature"] == 0.0
    assert cfg["llm_max_tokens"] == EVAL_MAX_TOKENS == 4000
    assert cfg["seed"] == "미기록"
    assert cfg["system_fingerprint"] == "미기록"
    assert cfg["max_calls_per_execution"] == 20
    assert cfg["max_estimated_cost_usd"] == "1.00"
    assert pre["dry_run_plan"]["initial_run"] == {
        "tagging": 4,
        "embedding": 4,
        "report_section3": 2,
        "total": 10,
    }
    assert pre["dry_run_plan"]["rerun_confirmation"] == {
        "tagging": 2,
        "embedding": 1,
        "report_section3": 0,
        "total": 3,
    }
    assert pre["dry_run_plan"]["grand_total_expected_calls"] == 13
    names = [c["name"] for c in pre["threshold_candidates"]]
    assert names == ["baseline_1_8_sigma", "candidate_1_2_sigma"]
    assert len(pre["selection_policy"]["threshold_rules"]) == 5
    assert len(pre["prompts_sha256"]["TAGGING_SYSTEM_PROMPT"]) == 64
    assert len(pre["prompts_sha256"]["SECTION3_SYSTEM_PROMPT"]) == 64


def test_score_run_perfect_prediction_passes_all_metrics() -> None:
    _, docs, expected = load_eval_dataset()
    expected_by_id = {row["doc_id"]: row for row in expected}

    taggings = [
        TaggingResult(
            doc_id=doc.doc_id,
            evidence_quote="원인 근거",
            normalized_cause="프로모션 비용 반영 증가",
            primary_tag=ReasonTag[expected_by_id[doc.doc_id]["expected_primary_tag"]],
            secondary_tags=(),
            impact_nature=ImpactNature[expected_by_id[doc.doc_id]["expected_impact_nature"]],
            needs_followup=expected_by_id[doc.doc_id]["expected_needs_followup"],
            followup_reason="근거 부족" if expected_by_id[doc.doc_id]["expected_needs_followup"] else None,
        )
        for doc in docs
    ]

    grouped: dict[str, list] = {}
    for doc in docs:
        g = expected_by_id[doc.doc_id]["expected_cluster_group"] or f"SINGLE_{doc.doc_id}"
        grouped.setdefault(g, []).append(doc)

    clusters = []
    for idx, (key, members) in enumerate(grouped.items(), 1):
        scope = (
            ClusterScope.ENTERPRISE_COMMON
            if key in {"G1", "G2"}
            else ClusterScope.LOCAL_ISSUE
        )
        org_ids = tuple(sorted({d.metadata.org_id for d in members}))
        clusters.append(
            ClusterGroup(
                cluster_id=f"CL_{idx:02d}",
                scope=scope,
                title=f"원인 {key}",
                common_cause=f"원인 {key}",
                primary_tag=ReasonTag[expected_by_id[members[0].doc_id]["expected_primary_tag"]],
                impact_nature=ImpactNature[expected_by_id[members[0].doc_id]["expected_impact_nature"]],
                org_ids=org_ids,
                org_names=org_ids,
                doc_ids=tuple(sorted(d.doc_id for d in members)),
                cell_keys=(),
                total_abs_gap=sum(abs(d.metadata.gap_amount) for d in members),
                max_org_gap_share=Decimal("0.5000"),
            )
        )

    metrics = score_run(docs, expected, taggings, clusters)
    assert metrics["passed"] is True
    assert metrics["common_f1"] == 1.0
    assert metrics["false_positives"] == 0
    assert metrics["false_merges"] == 0
    assert metrics["clustering_ari"] == 1.0
    assert metrics["primary_tag_accuracy"] == 1.0
    assert metrics["impact_nature_accuracy"] == 1.0
    assert metrics["needs_followup_passed"] is True
    assert metrics["diag_normalized_cause_leaks"] == 0


def test_select_best_combo_prefers_cheaper_model_and_higher_ari_then_baseline() -> None:
    results = [
        {
            "llm_model": "gpt-4o",
            "embedding_model": "text-embedding-3-large",
            "threshold_candidate": "baseline_1_8_sigma",
            "metrics": {"passed": True, "clustering_ari": 1.0},
        },
        {
            "llm_model": "gpt-4o-mini",
            "embedding_model": "text-embedding-3-small",
            "threshold_candidate": "candidate_1_2_sigma",
            "metrics": {"passed": True, "clustering_ari": 0.85},
        },
        {
            "llm_model": "gpt-4o-mini",
            "embedding_model": "text-embedding-3-small",
            "threshold_candidate": "baseline_1_8_sigma",
            "metrics": {"passed": True, "clustering_ari": 0.85},
        },
    ]
    picked = select_best_combo(results)
    assert picked is not None
    assert (picked["llm_model"], picked["embedding_model"]) == ("gpt-4o-mini", "text-embedding-3-small")
    assert picked["threshold_candidate"] == "baseline_1_8_sigma"

    # candidate의 ARI가 더 높으면 candidate 채택
    results[1]["metrics"]["clustering_ari"] = 0.92
    picked2 = select_best_combo(results)
    assert picked2 is not None
    assert picked2["threshold_candidate"] == "candidate_1_2_sigma"


def test_threshold_candidates_record_raw_and_clipped_values() -> None:
    assert len(THRESHOLD_CANDIDATES) == 2
    assert THRESHOLD_CANDIDATES[0].z_sigma == pytest.approx(1.8)
    assert THRESHOLD_CANDIDATES[1].z_sigma == pytest.approx(1.2)

    # 6건 이상 더미 임베딩/태깅으로 raw vs clipped 값 기록 확인
    tags = [
        ReasonTag.PROMOTION_MKT,
        ReasonTag.IT_INFRA_COST,
        ReasonTag.OUTSOURCING_FEE,
        ReasonTag.HEADCOUNT_LABOR,
        ReasonTag.OVERHEAD_ADMIN,
        ReasonTag.SALES_PERFORMANCE,
    ]
    taggings = [
        TaggingResult(
            doc_id=f"D{i}",
            evidence_quote="근거",
            normalized_cause="원인",
            primary_tag=tag,
            impact_nature=ImpactNature.RECURRING,
            needs_followup=False,
        )
        for i, tag in enumerate(tags)
    ]
    embeddings = [[1.0 if i == j else 0.0 for j in range(6)] for i in range(6)]
    eval_18 = THRESHOLD_CANDIDATES[0].evaluate_threshold(embeddings, taggings)
    eval_12 = THRESHOLD_CANDIDATES[1].evaluate_threshold(embeddings, taggings)
    assert eval_18.raw_similarity_threshold is not None
    assert eval_12.raw_similarity_threshold is not None
    assert eval_18.clipped_similarity_threshold == pytest.approx(0.30)
    assert eval_18.was_clipped_low is True
    assert eval_18.distance_threshold == pytest.approx(0.70)
