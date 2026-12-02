"""F6 `audit/` 패키지 경계·VectorStore 연동·3대 규칙 오프라인 단위 테스트."""
from __future__ import annotations

import ast
from decimal import Decimal
import math
from pathlib import Path

import pytest

import audit
from audit import audit_explanation
from audit.schemas import AuditAlert, AuditAlertCode, AuditHistoryRef, AuditSeverity
from contracts import (
    ApprovalStatus,
    ExplanationDoc,
    ExplanationMeta,
    ImpactNature,
    MonthlyPnl,
    ReasonTag,
    SheetType,
    TaggingResult,
    ValueType,
    gap_rate_of,
)
from gates import ReversalGateDecision
from vector_store import ReasonVectorStore

AUDIT_DIR = Path(__file__).resolve().parents[2] / "audit"


def _make_doc(
    doc_id: str,
    year_month: str,
    text: str,
    *,
    org_id: str = "ORG_MKT",
    account_code: str = "OPEX_02",
    gap_amount: int = 10_000,
    tags: list[str] | None = None,
    approval_status: ApprovalStatus = ApprovalStatus.APPROVED,
) -> ExplanationDoc:
    return ExplanationDoc(
        doc_id=doc_id,
        text=text,
        metadata=ExplanationMeta(
            org_id=org_id,
            org_name="마케팅본부",
            account_code=account_code,
            sheet_type=SheetType.OPEX,
            year_month=year_month,
            gap_amount=gap_amount,
            tags=tags if tags is not None else ["#일회성"],
            approval_status=approval_status,
        ),
    )


def _make_pnl(
    year_month: str,
    gap_amount: int,
    *,
    org_id: str = "ORG_MKT",
    account_code: str = "OPEX_02",
) -> MonthlyPnl:
    base = 50_000
    curr = base + gap_amount
    return MonthlyPnl(
        fiscal_year=int(year_month[:4]),
        month=int(year_month[5:]),
        year_month=year_month,
        value_type=ValueType.ACTUAL,
        org_id=org_id,
        org_name="마케팅본부",
        sheet_type=SheetType.OPEX,
        account_code=account_code,
        account_name="광고선전비",
        base_amount=base,
        curr_amount=curr,
        gap_amount=gap_amount,
        gap_rate=gap_rate_of(base, gap_amount),
    )


def _make_tagging(doc: ExplanationDoc, nature: ImpactNature = ImpactNature.ONE_OFF) -> TaggingResult:
    return TaggingResult(
        doc_id=doc.doc_id,
        evidence_quote=doc.text[:15],
        normalized_cause="가상 합성 일회성 원인 요약 테스트 문장입니다",
        primary_tag=ReasonTag.PROMOTION_MKT,
        impact_nature=nature,
        needs_followup=False,
    )


def test_audit_package_boundary_exports_and_no_reconcile_import() -> None:
    assert audit.__all__ == [
        "AuditResult",
        "DEFAULT_SIM_THRESHOLD",
        "audit_explanation",
    ]
    assert callable(audit.audit_explanation)
    assert isinstance(audit.DEFAULT_SIM_THRESHOLD, Decimal)
    assert audit.AuditResult.__name__ == "AuditResult"
    for py_file in sorted(AUDIT_DIR.glob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("reconcile"), f"{py_file.name}: {alias.name}"
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith("reconcile"), f"{py_file.name}: {node.module}"


def test_chronic_one_off_via_vector_store_excludes_unapproved_and_other_cells(tmp_path: Path) -> None:
    store = ReasonVectorStore(persist_dir=tmp_path / "chroma")
    docs = [
        _make_doc("H_OK_1", "2026-06", "일회성 배너 광고 1", tags=["#일회성"]),
        _make_doc("H_OK_2", "2026-08", "일회성 배너 광고 2", tags=["#일회성"]),
        _make_doc("H_UNAPP", "2026-09", "일회성 배너 광고 미승인", approval_status=ApprovalStatus.UNAPPROVED),
        _make_doc("H_OTHER_ORG", "2026-09", "타조직 일회성 배너 광고", org_id="ORG_SALES"),
        _make_doc("H_CURR_SAME_M", "2026-10", "당월 동월 소명", tags=["#일회성"]),
    ]
    taggings = [_make_tagging(d) for d in docs]
    embeddings = [[1.0, 0.0, 0.0] for _ in docs]
    store.upsert(docs, taggings, embeddings)

    curr = _make_doc("CURR_10", "2026-10", "일회성 배너 광고 당월", tags=["#일회성"])
    result = audit_explanation(
        curr,
        claimed_nature=ImpactNature.ONE_OFF,
        monthly_pnl=[_make_pnl("2026-10", 10_000)],
        vector_store=store,
        query_embedding=[1.0, 0.0, 0.0],
    )
    assert result.alert_codes == (AuditAlertCode.CHRONIC_ONE_OFF,)
    assert result.audited_nature is ImpactNature.RECURRING
    assert result.is_reclassified_to_structural is True
    assert result.evidence_doc_ids == ("H_OK_1", "H_OK_2")


def test_chronic_one_off_requires_embedding_single_path() -> None:
    curr = _make_doc("CURR", "2026-10", "일회성 광고", tags=["#일회성"])
    history = [
        _make_doc("H1", "2026-07", "일회성 광고 1", tags=["#일회성"]),
        _make_doc("H2", "2026-09", "일회성 광고 2", tags=["#일회성"]),
    ]
    with pytest.raises(ValueError, match="query_embedding"):
        audit_explanation(
            curr,
            claimed_nature=ImpactNature.ONE_OFF,
            monthly_pnl=[_make_pnl("2026-10", 10_000)],
            history_docs=history,
        )


def test_zombie_timing_ignores_zero_gap_recovery_and_uses_pnl_sign() -> None:
    curr = _make_doc("CURR", "2026-10", "집행 이연", gap_amount=-10_000, tags=["#집행이연"])
    history = [
        _make_doc("H_07", "2026-07", "집행 이연 7월", gap_amount=-8_000, tags=["#집행이연"]),
        _make_doc("H_08", "2026-08", "집행 이연 8월", gap_amount=-9_000, tags=["#집행이연"]),
        _make_doc("H_09_ZERO", "2026-09", "회수 태그이나 갭 0", gap_amount=5_000, tags=["#이연회수"]),
    ]
    pnl = [
        _make_pnl("2026-07", -8_000),
        _make_pnl("2026-08", -9_000),
        _make_pnl("2026-09", 0),  # 0원은 회수로 인정하지 않음
        _make_pnl("2026-10", -10_000),
    ]
    result = audit_explanation(
        curr,
        claimed_nature=ImpactNature.TIMING,
        monthly_pnl=pnl,
        history_docs=history,
    )
    assert result.alert_codes == (AuditAlertCode.ZOMBIE_TIMING,)
    assert result.audited_nature is ImpactNature.RECURRING
    assert result.is_reclassified_to_structural is True
    assert result.evidence_doc_ids == ("H_07", "H_08")


def test_combined_chronic_one_off_and_phantom_reversal() -> None:
    curr = _make_doc(
        "CURR",
        "2026-10",
        "전월 추정 비용 역분개로 일회성 광고비가 1,000만원 하회했습니다.",
        gap_amount=-10_000,
        tags=["#일회성"],
    )
    history = [
        _make_doc("H1", "2026-06", "일회성 광고 1", tags=["#일회성"]),
        _make_doc("H2", "2026-08", "일회성 광고 2", tags=["#일회성"]),
    ]
    result = audit_explanation(
        curr,
        claimed_nature=ImpactNature.ONE_OFF,
        monthly_pnl=[_make_pnl("2026-10", -10_000)],
        history_docs=history,
        query_embedding=[1.0, 0.0],
        history_embeddings={"H1": [1.0, 0.0], "H2": [0.95, 0.31]},
    )
    assert result.alert_codes == (
        AuditAlertCode.CHRONIC_ONE_OFF,
        AuditAlertCode.PHANTOM_REVERSAL,
    )
    assert result.audited_nature is ImpactNature.RECURRING
    assert result.is_reclassified_to_structural is True
    assert result.reversal_gate_decision is ReversalGateDecision.PRIOR_MONTH_ACCRUAL_TRUEUP
    assert result.exempt_missing_recovery_month is True
    assert result.evidence_doc_ids == ("H1", "H2")


def test_phantom_reversal_alert_rejects_non_empty_history() -> None:
    with pytest.raises(ValueError, match="비어 있어야"):
        AuditAlert(
            code=AuditAlertCode.PHANTOM_REVERSAL,
            severity=AuditSeverity.MEDIUM,
            message="테스트",
            matched_history=(
                AuditHistoryRef(
                    doc_id="H1",
                    year_month="2026-09",
                    gap_amount=1000,
                    text="과거 이력",
                ),
            ),
        )


def test_cell_key_isolation_in_history_docs_for_org_and_account() -> None:
    curr_one_off = _make_doc("CURR_O", "2026-10", "일회성 배너 광고", org_id="ORG_MKT", account_code="OPEX_02")
    other_cell_one_off = [
        _make_doc("OTHER_ORG_1", "2026-08", "타조직 동일계정 1", org_id="ORG_SALES", account_code="OPEX_02"),
        _make_doc("OTHER_ORG_2", "2026-09", "타조직 동일계정 2", org_id="ORG_SALES", account_code="OPEX_02"),
        _make_doc("OTHER_ACC_1", "2026-08", "동일조직 타계정 1", org_id="ORG_MKT", account_code="OPEX_01"),
        _make_doc("OTHER_ACC_2", "2026-09", "동일조직 타계정 2", org_id="ORG_MKT", account_code="OPEX_01"),
    ]
    res_one_off = audit_explanation(
        curr_one_off,
        claimed_nature=ImpactNature.ONE_OFF,
        monthly_pnl=[_make_pnl("2026-10", 10_000, org_id="ORG_MKT", account_code="OPEX_02")],
        history_docs=other_cell_one_off,
        query_embedding=[1.0, 0.0],
        history_embeddings={d.doc_id: [1.0, 0.0] for d in other_cell_one_off},
    )
    assert res_one_off.alert_codes == ()

    curr_zombie = _make_doc(
        "CURR_Z", "2026-10", "집행 이연", org_id="ORG_MKT", account_code="OPEX_02",
        gap_amount=-10_000, tags=["#집행이연"],
    )
    other_cell_zombie = [
        _make_doc(
            "OTHER_ORG_Z1", "2026-08", "타조직 이연 1", org_id="ORG_SALES", account_code="OPEX_02",
            gap_amount=-10_000, tags=["#집행이연"],
        ),
        _make_doc(
            "OTHER_ORG_Z2", "2026-09", "타조직 이연 2", org_id="ORG_SALES", account_code="OPEX_02",
            gap_amount=-10_000, tags=["#집행이연"],
        ),
    ]
    pnl = [
        _make_pnl("2026-08", -10_000, org_id="ORG_SALES", account_code="OPEX_02"),
        _make_pnl("2026-09", -10_000, org_id="ORG_SALES", account_code="OPEX_02"),
        _make_pnl("2026-08", -10_000, org_id="ORG_MKT", account_code="OPEX_02"),
        _make_pnl("2026-09", -10_000, org_id="ORG_MKT", account_code="OPEX_02"),
        _make_pnl("2026-10", -10_000, org_id="ORG_MKT", account_code="OPEX_02"),
    ]
    res_zombie = audit_explanation(
        curr_zombie, claimed_nature=ImpactNature.TIMING, monthly_pnl=pnl, history_docs=other_cell_zombie,
    )
    assert res_zombie.alert_codes == ()


def test_chronic_one_off_window_boundary_t6_included_t7_excluded() -> None:
    curr = _make_doc("CURR", "2026-10", "일회성 배너", tags=["#일회성"])
    pnl = [_make_pnl("2026-10", 10_000)]

    # t-6(2026-04) + t-1(2026-09) -> 2건 포함으로 발동
    hist_t6 = [
        _make_doc("H_T6", "2026-04", "일회성 배너 t-6", tags=["#일회성"]),
        _make_doc("H_T1", "2026-09", "일회성 배너 t-1", tags=["#일회성"]),
    ]
    res_in = audit_explanation(
        curr, claimed_nature=ImpactNature.ONE_OFF, monthly_pnl=pnl, history_docs=hist_t6,
        query_embedding=[1.0, 0.0], history_embeddings={"H_T6": [1.0, 0.0], "H_T1": [1.0, 0.0]},
    )
    assert res_in.alert_codes == (AuditAlertCode.CHRONIC_ONE_OFF,)
    assert res_in.evidence_doc_ids == ("H_T1", "H_T6")

    # t-7(2026-03) + t-1(2026-09) -> t-7 제외로 1건만 남아 미발동
    hist_t7 = [
        _make_doc("H_T7", "2026-03", "일회성 배너 t-7", tags=["#일회성"]),
        _make_doc("H_T1", "2026-09", "일회성 배너 t-1", tags=["#일회성"]),
    ]
    res_out = audit_explanation(
        curr, claimed_nature=ImpactNature.ONE_OFF, monthly_pnl=pnl, history_docs=hist_t7,
        query_embedding=[1.0, 0.0], history_embeddings={"H_T7": [1.0, 0.0], "H_T1": [1.0, 0.0]},
    )
    assert res_out.alert_codes == ()


def test_zombie_timing_window_boundary_t4_excluded_t3_t2_included() -> None:
    curr = _make_doc("CURR", "2026-10", "집행 이연", gap_amount=-10_000, tags=["#집행이연"])
    pnl = [
        _make_pnl("2026-06", -10_000),
        _make_pnl("2026-07", -10_000),
        _make_pnl("2026-08", -10_000),
        _make_pnl("2026-10", -10_000),
    ]

    # t-4(2026-06) + t-3(2026-07): t-4는 창 밖이므로 t-3 단건만 남아 미발동
    hist_t4 = [
        _make_doc("H_T4", "2026-06", "집행 이연 t-4", gap_amount=-10_000, tags=["#집행이연"]),
        _make_doc("H_T3", "2026-07", "집행 이연 t-3", gap_amount=-10_000, tags=["#집행이연"]),
    ]
    res_out = audit_explanation(curr, claimed_nature=ImpactNature.TIMING, monthly_pnl=pnl, history_docs=hist_t4)
    assert res_out.alert_codes == ()

    # t-3(2026-07) + t-2(2026-08): 창 안 인접 2개월 -> 발동
    hist_t3_t2 = [
        _make_doc("H_T3", "2026-07", "집행 이연 t-3", gap_amount=-10_000, tags=["#집행이연"]),
        _make_doc("H_T2", "2026-08", "집행 이연 t-2", gap_amount=-10_000, tags=["#집행이연"]),
    ]
    res_in = audit_explanation(curr, claimed_nature=ImpactNature.TIMING, monthly_pnl=pnl, history_docs=hist_t3_t2)
    assert res_in.alert_codes == (AuditAlertCode.ZOMBIE_TIMING,)
    assert res_in.evidence_doc_ids == ("H_T2", "H_T3")


def test_phantom_reversal_window_boundary_t3_excluded_t2_included() -> None:
    curr = _make_doc(
        "CURR", "2026-10", "전월 추정 비용 역분개로 1,000만원 하회했습니다.",
        gap_amount=-10_000, tags=["#광고비"],
    )
    # t-3(2026-07)에만 반대 부호 갭 -> 창(t-2~t-1) 밖이므로 PHANTOM_REVERSAL 발동
    res_t3 = audit_explanation(
        curr,
        claimed_nature=ImpactNature.ONE_OFF,
        monthly_pnl=[_make_pnl("2026-07", 10_000), _make_pnl("2026-10", -10_000)],
    )
    assert res_t3.alert_codes == (AuditAlertCode.PHANTOM_REVERSAL,)

    # t-2(2026-08)에 반대 부호 50% 이상 갭 -> 정상 역분개(미발동)
    res_t2 = audit_explanation(
        curr,
        claimed_nature=ImpactNature.ONE_OFF,
        monthly_pnl=[_make_pnl("2026-08", 5_000), _make_pnl("2026-10", -10_000)],
    )
    assert res_t2.alert_codes == ()


def test_sim_threshold_rejects_float() -> None:
    curr = _make_doc("CURR", "2026-10", "일회성 배너", tags=["#일회성"])
    with pytest.raises(TypeError, match="Decimal"):
        audit_explanation(
            curr,
            claimed_nature=ImpactNature.ONE_OFF,
            monthly_pnl=[_make_pnl("2026-10", 10_000)],
            sim_threshold=0.62,  # type: ignore[arg-type]
        )


def test_current_tags_do_not_trigger_chronic_or_zombie_when_claimed_nature_unknown() -> None:
    # 주장 판단불가 + 당월 태그 #일회성 -> CHRONIC 미발동
    curr_one_off_tag = _make_doc("CURR_U1", "2026-10", "일회성 배너", tags=["#일회성"])
    hist_one_off = [
        _make_doc("H_U1", "2026-07", "일회성 배너 1", tags=["#일회성"]),
        _make_doc("H_U2", "2026-09", "일회성 배너 2", tags=["#일회성"]),
    ]
    res_chronic = audit_explanation(
        curr_one_off_tag,
        claimed_nature=ImpactNature.UNKNOWN,
        monthly_pnl=[_make_pnl("2026-10", 10_000)],
        history_docs=hist_one_off,
        query_embedding=[1.0, 0.0],
        history_embeddings={"H_U1": [1.0, 0.0], "H_U2": [1.0, 0.0]},
    )
    assert res_chronic.alert_codes == ()
    assert res_chronic.audited_nature is ImpactNature.UNKNOWN
    assert res_chronic.is_reclassified_to_structural is False

    # 주장 판단불가 + 당월 태그 #매출이연 -> ZOMBIE 미발동
    curr_timing_tag = _make_doc(
        "CURR_U2", "2026-10", "검수 지연 매출이연", gap_amount=-10_000, tags=["#매출이연"],
    )
    hist_timing = [
        _make_doc("H_Z1", "2026-08", "검수 지연 1", gap_amount=-10_000, tags=["#매출이연"]),
        _make_doc("H_Z2", "2026-09", "검수 지연 2", gap_amount=-10_000, tags=["#매출이연"]),
    ]
    pnl = [
        _make_pnl("2026-08", -10_000),
        _make_pnl("2026-09", -10_000),
        _make_pnl("2026-10", -10_000),
    ]
    res_zombie = audit_explanation(
        curr_timing_tag,
        claimed_nature=ImpactNature.UNKNOWN,
        monthly_pnl=pnl,
        history_docs=hist_timing,
    )
    assert res_zombie.alert_codes == ()
    assert res_zombie.audited_nature is ImpactNature.UNKNOWN
    assert res_zombie.is_reclassified_to_structural is False


def test_chronic_one_off_triggers_at_exact_similarity_threshold() -> None:
    curr = _make_doc("CURR_EQ", "2026-10", "일회성 배너", tags=["#일회성"])
    history = [
        _make_doc("H_EQ1", "2026-07", "일회성 배너 1", tags=["#일회성"]),
        _make_doc("H_EQ2", "2026-09", "일회성 배너 2", tags=["#일회성"]),
    ]
    exact_vec = [0.62, math.sqrt(1.0 - 0.62**2)]
    res_exact = audit_explanation(
        curr,
        claimed_nature=ImpactNature.ONE_OFF,
        monthly_pnl=[_make_pnl("2026-10", 10_000)],
        history_docs=history,
        query_embedding=[1.0, 0.0],
        history_embeddings={"H_EQ1": exact_vec, "H_EQ2": exact_vec},
    )
    assert res_exact.alert_codes == (AuditAlertCode.CHRONIC_ONE_OFF,)
    assert res_exact.audited_nature is ImpactNature.RECURRING
    assert res_exact.is_reclassified_to_structural is True
    assert res_exact.evidence_doc_ids == ("H_EQ1", "H_EQ2")

    below_vec = [0.6199, math.sqrt(1.0 - 0.6199**2)]
    res_below = audit_explanation(
        curr,
        claimed_nature=ImpactNature.ONE_OFF,
        monthly_pnl=[_make_pnl("2026-10", 10_000)],
        history_docs=history,
        query_embedding=[1.0, 0.0],
        history_embeddings={"H_EQ1": below_vec, "H_EQ2": below_vec},
    )
    assert res_below.alert_codes == ()
