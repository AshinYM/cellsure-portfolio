"""F6 개발셋(`mock_data/p2_f6_eval/`) 및 공용 `history_13m` 오프라인 평가 테스트."""
from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from audit import audit_explanation
from audit.schemas import AuditAlertCode
from contracts import ExplanationDoc, ImpactNature, MonthlyPnl, SheetType, ValueType, gap_rate_of
from data_adapter import LocalJsonSource

ANALYSIS_DIR = Path(__file__).resolve().parents[2]
DEV_CASES_PATH = ANALYSIS_DIR / "mock_data" / "p2_f6_eval" / "cases.json"
HISTORY_13M_DIR = ANALYSIS_DIR / "mock_data" / "history_13m"
MOCK_DIR = ANALYSIS_DIR / "mock_data"


def _load_dev_cases() -> list[dict]:
    return json.loads(DEV_CASES_PATH.read_text(encoding="utf-8"))


def _build_pnl_rows(raw_rows: list[dict]) -> list[MonthlyPnl]:
    rows: list[MonthlyPnl] = []
    for item in raw_rows:
        ym = item["year_month"]
        base = item["base_amount"]
        curr = item["curr_amount"]
        gap = curr - base
        rows.append(
            MonthlyPnl(
                fiscal_year=int(ym[:4]),
                month=int(ym[5:]),
                year_month=ym,
                value_type=ValueType.ACTUAL,
                org_id=item["org_id"],
                org_name=item["org_name"],
                sheet_type=SheetType(item["sheet_type"]),
                account_code=item["account_code"],
                account_name=item["account_name"],
                base_amount=base,
                curr_amount=curr,
                gap_amount=gap,
                gap_rate=gap_rate_of(base, gap),
            )
        )
    return rows


@pytest.mark.parametrize("case", _load_dev_cases(), ids=lambda c: c["case_id"])
def test_dev_eval_cases(case: dict) -> None:
    current_doc = ExplanationDoc.model_validate(case["current_doc"])
    history_docs = [ExplanationDoc.model_validate(d) for d in case["history_docs"]]
    pnl_rows = _build_pnl_rows(case["pnl_rows"])

    result = audit_explanation(
        current_doc,
        claimed_nature=ImpactNature(case["claimed_nature"]),
        monthly_pnl=pnl_rows,
        history_docs=history_docs,
        query_embedding=case["query_embedding"],
        history_embeddings=case["history_embeddings"],
    )

    exp = case["expected"]
    assert [c.value for c in result.alert_codes] == exp["alert_codes"]
    assert result.audited_nature.value == exp["audited_nature"]
    assert result.is_reclassified_to_structural is exp["is_reclassified_to_structural"]
    assert result.reversal_gate_decision.value == exp["reversal_gate_decision"]
    assert result.exempt_missing_recovery_month is exp["exempt_missing_recovery_month"]
    assert result.requires_mixed_accounting_review is exp["requires_mixed_accounting_review"]
    assert list(result.evidence_doc_ids) == exp["evidence_doc_ids"]


def test_history_13m_chronic_one_off_and_zombie_timing_integration() -> None:
    history_docs = LocalJsonSource(HISTORY_13M_DIR).explanations()
    monthly_pnl = LocalJsonSource(MOCK_DIR).monthly_pnl()
    by_id = {doc.doc_id: doc for doc in history_docs}

    # 1) ORG_MKT x OPEX_02: 매월 #일회성 광고 반복 -> CHRONIC_ONE_OFF
    mkt_ad_curr = by_id["EXP_202610_ORG_MKT_OPEX_02"]
    same_vec = [1.0, 0.0, 0.0]
    res_chronic = audit_explanation(
        mkt_ad_curr,
        claimed_nature=ImpactNature.ONE_OFF,
        monthly_pnl=monthly_pnl,
        history_docs=history_docs,
        query_embedding=same_vec,
        history_embeddings={d.doc_id: same_vec for d in history_docs},
    )
    assert res_chronic.alert_codes == (AuditAlertCode.CHRONIC_ONE_OFF,)
    assert res_chronic.audited_nature is ImpactNature.RECURRING
    assert res_chronic.is_reclassified_to_structural is True
    assert len(res_chronic.evidence_doc_ids) >= 2

    # 2) ORG_MKT x REV_01: 2026-09 당월(음수) 기준 2026-07~08 인접 음수 매출이연 -> ZOMBIE_TIMING
    mkt_rev_09 = by_id["EXP_202609_ORG_MKT_REV_01"]
    res_zombie = audit_explanation(
        mkt_rev_09,
        claimed_nature=ImpactNature.TIMING,
        monthly_pnl=monthly_pnl,
        history_docs=history_docs,
    )
    assert res_zombie.alert_codes == (AuditAlertCode.ZOMBIE_TIMING,)
    assert res_zombie.audited_nature is ImpactNature.RECURRING
    assert res_zombie.is_reclassified_to_structural is True
    assert res_zombie.evidence_doc_ids == ("EXP_202607_ORG_MKT_REV_01", "EXP_202608_ORG_MKT_REV_01")

    # 3) ORG_MKT x REV_01: 2026-10 당월(+150,000 양수)은 직전 음수 이연과 부호가 달라 미발동
    mkt_rev_10 = by_id["EXP_202610_ORG_MKT_REV_01"]
    res_opposite = audit_explanation(
        mkt_rev_10,
        claimed_nature=ImpactNature.TIMING,
        monthly_pnl=monthly_pnl,
        history_docs=history_docs,
    )
    assert res_opposite.alert_codes == ()


def test_holdout_evaluator_offline_with_synthetic_dir(tmp_path: Path) -> None:
    import hashlib
    from eval_p2_f6_holdout import evaluate_holdout
    from llm_client import LLMClient

    pnl_data = [
        {
            "fiscal_year": 2026, "month": 10, "year_month": "2026-10", "value_type": "ACTUAL",
            "org_id": "ORG_T", "org_name": "테스트본부", "sheet_type": "OPEX",
            "account_code": "OPEX_T", "account_name": "테스트비",
            "base_amount": 50000, "curr_amount": 60000, "gap_amount": 10000, "gap_rate": "0.2000",
        }
    ]
    hist_data = [
        {
            "doc_id": "SYN_H1", "text": "일회성 배너 1",
            "metadata": {
                "org_id": "ORG_T", "org_name": "테스트본부", "account_code": "OPEX_T",
                "sheet_type": "OPEX", "year_month": "2026-07", "gap_amount": 8000,
                "tags": ["#일회성"], "approval_status": "APPROVED",
            },
        },
        {
            "doc_id": "SYN_H2", "text": "일회성 배너 2",
            "metadata": {
                "org_id": "ORG_T", "org_name": "테스트본부", "account_code": "OPEX_T",
                "sheet_type": "OPEX", "year_month": "2026-09", "gap_amount": 9000,
                "tags": ["#일회성"], "approval_status": "APPROVED",
            },
        },
    ]
    cases_data = [
        {
            "case_id": "SYN-01", "category": "CHRONIC", "doc_id": "SYN_C1",
            "org_id": "ORG_T", "org_name": "테스트본부", "account_code": "OPEX_T",
            "account_name": "테스트비", "sheet_type": "OPEX", "year_month": "2026-10",
            "gap_amount": 10000, "claimed_impact_nature": "일회성",
            "primary_tag": "#마케팅_프로모션", "text": "일회성 배너 3", "tags": ["#일회성"],
        }
    ]
    expected_data = [
        {
            "case_id": "SYN-01", "expected_alerts": ["CHRONIC_ONE_OFF"],
            "expected_audited_nature": "구조적_경상", "expect_reclassified_to_structural": True,
            "expected_reversal_gate_decision": "NOT_APPLICABLE",
            "expect_exempt_missing_recovery_month": False,
            "expect_mixed_accounting_review": False,
            "expected_matched_history_doc_ids": ["SYN_H1", "SYN_H2"], "notes": "synthetic",
        }
    ]
    files = {
        "monthly_pnl.json": pnl_data,
        "history_explanations.json": hist_data,
        "cases.json": cases_data,
        "expected.json": expected_data,
    }
    manifest_lines = []
    expected_hashes: dict[str, str] = {}
    for name, payload in files.items():
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        (tmp_path / name).write_bytes(raw)
        digest = hashlib.sha256(raw).hexdigest()
        expected_hashes[name] = digest
        manifest_lines.append(f"{digest}  {name}")
    (tmp_path / "MANIFEST.sha256").write_text("\n".join(manifest_lines) + "\n", encoding="utf-8")

    dry = evaluate_holdout(tmp_path, expected_sha256=expected_hashes, execute=False)
    assert dry["mode"] == "dry-run"
    assert dry["hash_verified"] is True
    assert dry["expected_api_calls"] == 1

    mock_client = LLMClient(use_mock=True, mock_embedder=lambda texts: [[1.0, 0.0] for _ in texts])
    res = evaluate_holdout(tmp_path, expected_sha256=expected_hashes, execute=True, llm_client=mock_client)
    assert res["mode"] == "execute"
    assert res["accuracy"] == "1/1"
    assert res["history_doc_ids_exact_match"] == "1/1"
    assert res["usage"]["calls"] == 1

    # 데이터와 MANIFEST를 동시에 변조해도 사전 고정 해시와 달라 차단된다
    tampered_raw = json.dumps(cases_data, ensure_ascii=False, indent=2).encode("utf-8")
    (tmp_path / "cases.json").write_bytes(tampered_raw)
    tampered_manifest = dict(expected_hashes)
    tampered_manifest["cases.json"] = hashlib.sha256(tampered_raw).hexdigest()
    (tmp_path / "MANIFEST.sha256").write_text(
        "\n".join(f"{h}  {n}" for n, h in tampered_manifest.items()) + "\n", encoding="utf-8"
    )
    with pytest.raises(ValueError, match="사전 고정 해시"):
        evaluate_holdout(tmp_path, expected_sha256=expected_hashes, execute=False)


def test_holdout_evaluator_does_not_import_audit_submodules() -> None:
    import audit
    import eval_p2_f6_holdout as scorer

    allowed_exports = frozenset(audit.__all__)
    src = Path(scorer.__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            assert not node.module.startswith("audit."), node.module
            if node.module == "audit":
                for alias in node.names:
                    assert alias.name in allowed_exports, alias.name
        elif isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith("audit."), alias.name
