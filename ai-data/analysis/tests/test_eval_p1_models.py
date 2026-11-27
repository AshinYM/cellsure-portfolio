"""P1 20건 평가 스크립트(`eval_p1_models.py`) 100% Mock 단위 테스트."""
from __future__ import annotations

from decimal import Decimal
import hashlib
import json
import shutil
import sys

import pytest

import eval_p1_models as evaluator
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


@pytest.fixture
def v2_dataset(tmp_path, monkeypatch):
    for name in evaluator.HOLDOUT_HASHES:
        shutil.copy(evaluator.EVAL_DIR / name, tmp_path / name)
    monkeypatch.setattr(evaluator, "V2_CACHE_DIR", tmp_path / ".eval_cache")
    return tmp_path


@pytest.fixture
def mock_v2_client(monkeypatch):
    real_client = evaluator.LLMClient
    expected = {row["doc_id"]: row for row in evaluator.load_eval_dataset()[2]}
    docs = evaluator.load_eval_dataset()[1]
    prompts = []
    clients = []

    def structured(prompt, response_model, system_prompt):
        prompts.append(prompt)
        items = []
        for row in json.loads(prompt):
            index = int(row["doc_id"].split("_")[1]) - 1
            answer = expected[docs[index].doc_id]
            items.append({
                "doc_id": row["doc_id"], "evidence_quote": "근거", "normalized_cause": "합성 원인",
                "primary_tag": ReasonTag[answer["expected_primary_tag"]].value,
                "secondary_tags": [], "impact_nature": ImpactNature[answer["expected_impact_nature"]].value,
                "needs_followup": answer["expected_needs_followup"],
                "followup_reason": "근거 부족" if answer["expected_needs_followup"] else None,
            })
        return response_model.model_validate({"items": items})

    def factory(**kwargs):
        client = real_client(**{**kwargs, "use_mock": True, "mock_structured": structured})
        clients.append(client)
        return client

    monkeypatch.setattr(evaluator, "LLMClient", factory)
    return prompts, clients


def test_temporary_doc_ids_hide_account_codes_and_restore_order(mock_v2_client):
    docs = evaluator.load_eval_dataset()[1]
    tags = evaluator.tag_with_temporary_ids(docs, evaluator.LLMClient())
    prompts, _ = mock_v2_client
    assert [t.doc_id for t in tags] == [d.doc_id for d in docs]
    assert [row["doc_id"] for prompt in prompts for row in json.loads(prompt)] == [f"DOC_{i:02d}" for i in range(1, 21)]
    assert all("OPEX_01" not in prompt and "EXP_202610" not in prompt for prompt in prompts)


def test_v2_dry_run_and_mock_keep_v1_record_bytes(v2_dataset, mock_v2_client, monkeypatch):
    before = (v2_dataset / "recorded_runs.json")
    shutil.copy(evaluator.RECORDED_RUNS_PATH, before)
    original = before.read_bytes()
    path = v2_dataset / "recorded_runs_v2.json"
    evaluator.build_v2_pre_registration(v2_dataset)
    evaluator.write_v2_pre_registration(path, v2_dataset)
    evaluator.run_v2_execute(path, v2_dataset, use_mock=True)
    assert before.read_bytes() == original
    monkeypatch.setattr(sys, "argv", ["eval_p1_models.py", "--dry-run", "--eval-dir", str(v2_dataset)])
    evaluator.main()
    assert before.read_bytes() == original


def test_v2_registration_is_one_time_and_hash_mismatch_blocks(v2_dataset, monkeypatch):
    path = v2_dataset / "recorded_runs_v2.json"
    evaluator.write_v2_pre_registration(path, v2_dataset)
    original = path.read_bytes()
    with pytest.raises(FileExistsError):
        evaluator.write_v2_pre_registration(path, v2_dataset)
    assert path.read_bytes() == original
    monkeypatch.setattr(evaluator, "TAGGING_SYSTEM_PROMPT", "changed")
    with pytest.raises(ValueError, match="사전 고정값"):
        evaluator.run_v2_execute(path, v2_dataset, use_mock=True)


def test_v2_mock_uses_four_calls_and_saves_full_cache(v2_dataset, mock_v2_client):
    path = v2_dataset / "recorded_runs_v2.json"
    evaluator.write_v2_pre_registration(path, v2_dataset)
    payload = evaluator.run_v2_execute(path, v2_dataset, use_mock=True)
    _, clients = mock_v2_client
    assert len(clients) == 1
    assert clients[0].usage_summary().calls == 4
    assert len(payload["discovery"]["results"]) == 6
    for model in evaluator.V2_EMBEDDING_MODELS:
        cache = json.loads((evaluator.V2_CACHE_DIR / f"gpt-4o_{model}.json").read_text())
        assert len(cache["taggings"]) == len(cache["vectors"]) == 20
        assert cache["taggings"][0]["normalized_cause"] == "합성 원인"
        assert "evidence_quote" in cache["taggings"][0]


def test_v2_offline_scores_three_candidates_without_api(v2_dataset, mock_v2_client, monkeypatch):
    path = v2_dataset / "recorded_runs_v2.json"
    evaluator.write_v2_pre_registration(path, v2_dataset)
    evaluator.run_v2_execute(path, v2_dataset, use_mock=True)
    monkeypatch.setattr(evaluator, "LLMClient", lambda **kwargs: pytest.fail("offline API call"))
    result = evaluator.run_v2_offline_score(path, evaluator.V2_CACHE_DIR, v2_dataset)
    assert len(result["results"]) == 6
    assert {r["threshold_candidate"] for r in result["results"]} == {c.name for c in evaluator.V2_CANDIDATES}
    ranked = [{"embedding_model": model, "threshold_candidate": cand.name,
               "metrics": {"passed": model == evaluator.V2_EMBEDDING_MODELS[0] and cand.name == "raw_d040"}}
              for model in reversed(evaluator.V2_EMBEDDING_MODELS) for cand in reversed(evaluator.V2_CANDIDATES)]
    assert evaluator.select_v2_holdout_candidate(ranked) == {
        "embedding_model": "text-embedding-3-small", "threshold_candidate": "raw_d040"}


def test_v2_record_has_only_labels_metrics_and_usage(v2_dataset, mock_v2_client):
    path = v2_dataset / "recorded_runs_v2.json"
    evaluator.write_v2_pre_registration(path, v2_dataset)
    evaluator.run_v2_execute(path, v2_dataset, use_mock=True)
    content = path.read_text()
    row = json.loads(content)["discovery"]["results"][0]
    assert set(row["predictions"][0]) == {"doc_id", "primary_tag", "impact_nature", "needs_followup", "predicted_scope", "cluster_id"}
    assert "metrics" in row and "usage" in row
    assert '"evidence_quote":' not in content and '"normalized_cause":' not in content
    assert "추석 프로모션 집행" not in content


def test_holdout_hashes_block_changes_and_holdout_uses_expected_calls(v2_dataset, mock_v2_client, monkeypatch):
    hashes = {name: hashlib.sha256((v2_dataset / name).read_bytes()).hexdigest() for name in evaluator.HOLDOUT_HASHES}
    evaluator.verify_eval_dir_hashes(v2_dataset, hashes)
    with pytest.raises(ValueError, match="미확정"):
        evaluator.verify_eval_dir_hashes(v2_dataset, {**hashes, "expected.json": "PENDING_FROM_A"})
    changed = v2_dataset / "expected_groups.json"
    changed.write_bytes(changed.read_bytes() + b" ")
    with pytest.raises(ValueError, match="불일치"):
        evaluator.verify_eval_dir_hashes(v2_dataset, hashes)
    changed.write_bytes(changed.read_bytes()[:-1])
    monkeypatch.setattr(evaluator, "HOLDOUT_HASHES", hashes)
    path = v2_dataset / "recorded_runs_v2.json"
    payload = evaluator.write_v2_pre_registration(path, v2_dataset)
    payload["discovery"] = {"selected_for_holdout": {"embedding_model": "text-embedding-3-small", "threshold_candidate": "raw_d045"}}
    evaluator._write_v2(path, payload)
    result = evaluator.run_v2_holdout_execute(path, v2_dataset, "text-embedding-3-small", "raw_d045", use_mock=True)
    _, clients = mock_v2_client
    assert clients[0].usage_summary().calls == 3
    assert result["holdout"]["usage"]["total"]["calls"] == 3


def test_v2_execute_without_execute_flag_prints_dry_run_and_skips_api(v2_dataset, monkeypatch, capsys):
    path = v2_dataset / "recorded_runs_v2.json"
    evaluator.write_v2_pre_registration(path, v2_dataset)
    called = {"run": False}
    monkeypatch.setattr(evaluator, "run_v2_execute", lambda *a, **kw: called.__setitem__("run", True))
    monkeypatch.setattr("sys.argv", ["eval_p1_models.py", "--v2-execute", "--eval-dir", str(v2_dataset)])

    evaluator.main()
    out = capsys.readouterr().out
    assert "입력 건수=20건" in out
    assert "예상 호출=4회" in out
    assert "[DRY-RUN 종료]" in out
    assert called["run"] is False


def test_v1_execute_blocks_overwriting_existing_initial_run(tmp_path, monkeypatch):
    existing = tmp_path / "recorded_runs.json"
    existing.write_text(json.dumps({"initial_run": {"calls": 10}}), encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["eval_p1_models.py", "--execute", "--output", str(existing)])

    with pytest.raises(ValueError, match="덮어쓸 수 없습니다"):
        evaluator.main()


def test_v2c_embed_text_excludes_sheet_type():
    tag = evaluator.TaggingResult(
        doc_id="DOC_01", evidence_quote="근거", normalized_cause="클라우드 이용 단가 인상",
        primary_tag=evaluator.ReasonTag.IT_INFRA_COST, impact_nature=evaluator.ImpactNature.RECURRING,
        needs_followup=False,
    )
    assert evaluator.build_v2c_embed_text(tag, "tag_nature") == "[#IT_인프라비용|구조적_경상] 클라우드 이용 단가 인상"
    assert evaluator.build_v2c_embed_text(tag, "cause_only") == "클라우드 이용 단가 인상"
    assert "OPEX" not in evaluator.build_v2c_embed_text(tag, "tag_nature")


def test_v2c_dry_run_and_mock_execute_uses_two_embedding_calls(v2_dataset, mock_v2_client, monkeypatch, capsys):
    _, docs, expected = evaluator.load_eval_dataset(v2_dataset)
    exp_by_id = {row["doc_id"]: row for row in expected}
    cache_path = v2_dataset / "tagging_cache.json"
    taggings = [
        evaluator.TaggingResult(
            doc_id=doc.doc_id, evidence_quote="근거", normalized_cause=f"원인_{i}",
            primary_tag=evaluator.ReasonTag[exp_by_id[doc.doc_id]["expected_primary_tag"]],
            impact_nature=evaluator.ImpactNature[exp_by_id[doc.doc_id]["expected_impact_nature"]],
            needs_followup=exp_by_id[doc.doc_id]["expected_needs_followup"],
            followup_reason="근거 부족" if exp_by_id[doc.doc_id]["expected_needs_followup"] else None,
        )
        for i, doc in enumerate(docs)
    ]
    taggings_raw = [t.model_dump(mode="json") for t in taggings]
    cache_path.write_text(json.dumps({"taggings": taggings_raw}, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(evaluator, "V2C_EXPECTED_TAGGING_CACHE_SHA256", evaluator.tagging_cache_sha256(taggings_raw))
    v2c_path = v2_dataset / "recorded_runs_v2c.json"
    evaluator.write_v2c_pre_registration(v2c_path)

    monkeypatch.setattr("sys.argv", ["eval_p1_models.py", "--v2c-execute", "--eval-dir", str(v2_dataset),
                                     "--from-cache", str(cache_path)])
    evaluator.main()
    out = capsys.readouterr().out
    assert "예상 임베딩 호출=2회" in out
    assert "[DRY-RUN 종료]" in out

    result = evaluator.run_v2c_execute(v2c_path, cache_path, v2_dataset, use_mock=True)
    assert result["experiment"]["total_usage"]["calls"] == 2
    assert len(result["experiment"]["results"]) == 4


def test_v2c_rejects_tampered_cache_and_v2_label_mismatch(v2_dataset, monkeypatch):
    _, docs, expected = evaluator.load_eval_dataset(v2_dataset)
    exp_by_id = {row["doc_id"]: row for row in expected}
    taggings = [
        evaluator.TaggingResult(
            doc_id=doc.doc_id, evidence_quote="근거", normalized_cause=f"원인_{i}",
            primary_tag=evaluator.ReasonTag[exp_by_id[doc.doc_id]["expected_primary_tag"]],
            impact_nature=evaluator.ImpactNature[exp_by_id[doc.doc_id]["expected_impact_nature"]],
            needs_followup=exp_by_id[doc.doc_id]["expected_needs_followup"],
            followup_reason="근거 부족" if exp_by_id[doc.doc_id]["expected_needs_followup"] else None,
        )
        for i, doc in enumerate(docs)
    ]
    taggings_raw = [t.model_dump(mode="json") for t in taggings]
    good_sha = evaluator.tagging_cache_sha256(taggings_raw)

    # 1) 캐시 1건 변조 시 SHA-256 불일치 차단
    tampered = [dict(row) for row in taggings_raw]
    tampered[0]["primary_tag"] = evaluator.ReasonTag.OTHER.value
    with pytest.raises(ValueError, match="SHA-256 불일치"):
        evaluator.verify_v2c_tagging_cache(tampered, taggings, good_sha)

    # 2) recorded_runs_v2.json 문서별 예측과 불일치 시 차단
    v2_path = v2_dataset / "recorded_runs_v2.json"
    bad_preds = [
        {
            "doc_id": t.doc_id,
            "primary_tag": evaluator.ReasonTag.OTHER.name if idx == 0 else t.primary_tag.name,
            "impact_nature": t.impact_nature.name,
            "needs_followup": t.needs_followup,
        }
        for idx, t in enumerate(taggings)
    ]
    v2_path.write_text(json.dumps({"discovery": {"results": [{"predictions": bad_preds}]}}, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="문서별 예측 라벨과 일치하지 않습니다"):
        evaluator.verify_v2c_tagging_cache(taggings_raw, taggings, good_sha, v2_path)

    # 3) 정상 캐시와 실제 저장 형식(.name)의 기록 예측이 일치하면 통과 (버그 .value 복구 시 RED)
    good_preds = [
        {
            "doc_id": t.doc_id,
            "primary_tag": t.primary_tag.name,
            "impact_nature": t.impact_nature.name,
            "needs_followup": t.needs_followup,
        }
        for t in taggings
    ]
    v2_path.write_text(json.dumps({"discovery": {"results": [{"predictions": good_preds}]}}, ensure_ascii=False), encoding="utf-8")
    evaluator.verify_v2c_tagging_cache(taggings_raw, taggings, good_sha, v2_path)


def test_v2c_holdout_execute_enforces_selection_hashes_and_single_run(v2_dataset, mock_v2_client, monkeypatch):
    hashes = {name: hashlib.sha256((v2_dataset / name).read_bytes()).hexdigest() for name in evaluator.HOLDOUT_HASHES}
    monkeypatch.setattr(evaluator, "HOLDOUT_HASHES", hashes)
    v2c_path = v2_dataset / "recorded_runs_v2c.json"
    payload = evaluator.write_v2c_pre_registration(v2c_path)
    payload["experiment"] = {
        "selected_for_holdout": {
            "embedding_model": evaluator.V2C_EMBEDDING_MODEL,
            "text_variant": "tag_nature",
            "threshold_candidate": "raw_d045",
        },
    }
    evaluator._write_v2(v2c_path, payload)

    with pytest.raises(ValueError, match="일치하지 않습니다"):
        evaluator.run_v2c_holdout_execute(v2c_path, v2_dataset, "cause_only", "raw_d045", use_mock=True)

    result = evaluator.run_v2c_holdout_execute(v2c_path, v2_dataset, "tag_nature", "raw_d045", use_mock=True)
    assert result["holdout"]["text_variant"] == "tag_nature"
    assert result["holdout"]["threshold_candidate"] == "raw_d045"
    assert result["holdout"]["usage"]["total"]["calls"] == 3

    with pytest.raises(ValueError, match="이미 기록되어 있습니다"):
        evaluator.run_v2c_holdout_execute(v2c_path, v2_dataset, "tag_nature", "raw_d045", use_mock=True)


def test_v2d_pre_registration_and_tamper_guard(tmp_path):
    v2d_path = tmp_path / "recorded_runs_v2d.json"
    payload = evaluator.write_v2d_pre_registration(v2d_path)
    pre = payload["pre_registration"]
    assert pre["base_commit"] == "06e158d"
    assert pre["expected_calls"] == 3
    assert pre["selected_configuration"]["llm_model"] == "gpt-4o"
    assert pre["selected_configuration"]["embedding_model"] == "text-embedding-3-large"
    assert pre["selected_configuration"]["text_variant"] == "cause_only"
    assert pre["selected_configuration"]["threshold_candidate"] == "raw_d045"
    assert pre["selected_configuration"]["distance_threshold"] == 0.45
    assert pre["selected_configuration"]["mean_center"] is False
    assert "사후 선택" in pre["selection_disclosure"]
    assert "EXP_202610_ORG_SALES_OPEX_05" in pre["selection_disclosure"]
    assert "열람하지 않았음" in pre["holdout_not_inspected"]
    assert payload["holdout"] is None

    with pytest.raises(FileExistsError):
        evaluator.write_v2d_pre_registration(v2d_path)

    tampered = json.loads(v2d_path.read_text(encoding="utf-8"))
    tampered["pre_registration"]["expected_calls"] = 99
    v2d_path.write_text(json.dumps(tampered, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="사전 고정 스냅샷"):
        evaluator.read_v2d_registration(v2d_path)


def test_v2d_holdout_execute_uses_prod_defaults_and_enforces_hashes_and_single_run(
    v2_dataset, mock_v2_client, monkeypatch
):
    hashes = {name: hashlib.sha256((v2_dataset / name).read_bytes()).hexdigest() for name in evaluator.HOLDOUT_HASHES}
    v2d_path = v2_dataset / "recorded_runs_v2d.json"
    # 해시 불일치 시 차단
    evaluator.write_v2d_pre_registration(v2d_path)
    with pytest.raises(ValueError, match="SHA-256 불일치"):
        evaluator.run_v2d_holdout_execute(v2d_path, v2_dataset, use_mock=True)

    # 정상 해시로 사전 고정 재생성 후 1회 실행
    v2d_path.unlink()
    monkeypatch.setattr(evaluator, "HOLDOUT_HASHES", hashes)
    evaluator.write_v2d_pre_registration(v2d_path)
    result = evaluator.run_v2d_holdout_execute(v2d_path, v2_dataset, use_mock=True)
    assert result["holdout"]["llm_model"] == "gpt-4o"
    assert result["holdout"]["embedding_model"] == "text-embedding-3-large"
    assert result["holdout"]["text_variant"] == "cause_only"
    assert result["holdout"]["threshold_candidate"] == "raw_d045"
    assert result["holdout"]["distance_threshold"] == 0.45
    assert result["holdout"]["mean_center"] is False
    assert result["holdout"]["usage"]["total"]["calls"] == 3

    # 2회차 재실행 차단
    with pytest.raises(ValueError, match="이미 기록되어 있습니다"):
        evaluator.run_v2d_holdout_execute(v2d_path, v2_dataset, use_mock=True)


def test_verify_eval_dir_hashes_accepts_custom_required_files_and_manifest(tmp_path):
    (tmp_path / "cases.json").write_text("[]\n", encoding="utf-8")
    (tmp_path / "expected.json").write_text("[]\n", encoding="utf-8")
    h_cases = hashlib.sha256((tmp_path / "cases.json").read_bytes()).hexdigest()
    h_exp = hashlib.sha256((tmp_path / "expected.json").read_bytes()).hexdigest()
    manifest = tmp_path / "MANIFEST.sha256"
    manifest.write_text(f"{h_cases}  cases.json\n{h_exp}  expected.json\n", encoding="utf-8")

    parsed = evaluator.parse_sha256_manifest(manifest)
    assert parsed == {"cases.json": h_cases, "expected.json": h_exp}

    evaluator.verify_eval_dir_hashes(tmp_path, parsed, required_files=("cases.json", "expected.json"))

    with pytest.raises(ValueError, match="필수 파일"):
        evaluator.verify_eval_dir_hashes(tmp_path, parsed, required_files=("cases.json",))

    with pytest.raises(ValueError, match="1개 이상"):
        evaluator.verify_eval_dir_hashes(tmp_path, parsed, required_files=())
