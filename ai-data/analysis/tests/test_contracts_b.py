"""담당 B 확장 계약 모델 단위 테스트 (기존 A test_contracts.py 미수정)."""
from __future__ import annotations

from decimal import Decimal

import pytest
from pydantic import ValidationError

from contracts import (
    AmountDirection,
    AmountUnit,
    BaselineChoice,
    BoundSlot,
    CellKey,
    ClusterGroup,
    ClusterScope,
    ContribSummaryRow,
    ImpactNature,
    MentionedAmountItem,
    ReasonTag,
    ReconciliationStatus,
    ReconciliationSummary,
    ReportR,
    ReportSection1Gap,
    ReportSection2Trend,
    ReportSection3Insights,
    SheetType,
    SlotDirection,
    SlotFavorability,
    TagAggregateRow,
    TaggingResult,
    ThreeTierSummaryRow,
    TopGapSummaryRow,
)


def test_reason_tag_closed_enum_count() -> None:
    assert len(ReasonTag) == 11
    assert ReasonTag.OTHER.value == "#기타_보완필요"
    assert ReasonTag.PLAN_ASSUMPTION.value == "#계획가정_오차"
    assert all(tag.value.startswith("#") for tag in ReasonTag)


def test_tagging_result_valid_and_frozen() -> None:
    item = TaggingResult(
        doc_id="EXP_202610_ORG_MKT_OPEX_01",
        evidence_quote="추석 프로모션 집행 대금이 10월에 정산",
        normalized_cause="명절 연계 프로모션 집행 정산 반영",
        primary_tag=ReasonTag.PROMOTION_MKT,
        secondary_tags=(ReasonTag.SEASONAL_CALENDAR,),
        impact_nature=ImpactNature.ONE_OFF,
        needs_followup=False,
        followup_reason=None,
    )
    assert item.primary_tag is ReasonTag.PROMOTION_MKT
    with pytest.raises(ValidationError):
        item.needs_followup = True  # type: ignore[misc]


def test_tagging_result_timing_defer_requires_timing_nature() -> None:
    with pytest.raises(ValidationError, match="TIMING_DEFER"):
        TaggingResult(
            doc_id="EXP_202610_ORG_SALES_REV_01",
            evidence_quote="납품 일정이 11월로 이연",
            normalized_cause="대형 거래처 납품 일정 익월 이연",
            primary_tag=ReasonTag.TIMING_DEFER,
            impact_nature=ImpactNature.RECURRING,
            needs_followup=False,
        )

    ok = TaggingResult(
        doc_id="EXP_202610_ORG_SALES_REV_01",
        evidence_quote="납품 일정이 11월로 이연",
        normalized_cause="대형 거래처 납품 일정 익월 이연",
        primary_tag=ReasonTag.TIMING_DEFER,
        impact_nature=ImpactNature.TIMING,
        needs_followup=False,
    )
    assert ok.impact_nature is ImpactNature.TIMING


def test_tagging_result_secondary_and_followup_validators() -> None:
    # primary_tag와 secondary_tags 중복 금지
    with pytest.raises(ValidationError, match="중복"):
        TaggingResult(
            doc_id="DOC_1",
            evidence_quote="광고 집행",
            normalized_cause="프로모션 광고비 증가",
            primary_tag=ReasonTag.PROMOTION_MKT,
            secondary_tags=(ReasonTag.PROMOTION_MKT,),
            impact_nature=ImpactNature.ONE_OFF,
            needs_followup=False,
        )

    # secondary_tags 3개 초과 금지
    with pytest.raises(ValidationError, match="최대 2개"):
        TaggingResult(
            doc_id="DOC_2",
            evidence_quote="복합 사유",
            normalized_cause="복합 비용 변동",
            primary_tag=ReasonTag.PROMOTION_MKT,
            secondary_tags=(
                ReasonTag.SEASONAL_CALENDAR,
                ReasonTag.OUTSOURCING_FEE,
                ReasonTag.OVERHEAD_ADMIN,
            ),
            impact_nature=ImpactNature.ONE_OFF,
            needs_followup=False,
        )

    # needs_followup=True인데 사유 누락
    with pytest.raises(ValidationError, match="followup_reason"):
        TaggingResult(
            doc_id="DOC_3",
            evidence_quote="",
            normalized_cause="원인 미기재",
            primary_tag=ReasonTag.OTHER,
            impact_nature=ImpactNature.UNKNOWN,
            needs_followup=True,
            followup_reason=None,
        )

    # needs_followup=False인데 사유 존재
    with pytest.raises(ValidationError, match="None"):
        TaggingResult(
            doc_id="DOC_4",
            evidence_quote="채용 조기 입사",
            normalized_cause="신규 인력 조기 입사",
            primary_tag=ReasonTag.HEADCOUNT_LABOR,
            impact_nature=ImpactNature.RECURRING,
            needs_followup=False,
            followup_reason="불필요한 사유",
        )


def test_cluster_group_enforces_strict_int_and_unique_cell_keys() -> None:
    ck1 = CellKey(org_id="ORG_MKT", account_code="OPEX_01", year_month="2026-10")
    ck2 = CellKey(org_id="ORG_SALES", account_code="OPEX_02", year_month="2026-10")

    group = ClusterGroup(
        cluster_id="CL_01",
        scope=ClusterScope.ENTERPRISE_COMMON,
        title="명절 프로모션 집행",
        common_cause="추석 연계 프로모션·광고비 정산 집중",
        primary_tag=ReasonTag.PROMOTION_MKT,
        impact_nature=ImpactNature.ONE_OFF,
        org_ids=("ORG_MKT", "ORG_SALES"),
        org_names=("마케팅본부", "영업본부"),
        doc_ids=("DOC_1", "DOC_2"),
        cell_keys=(ck1, ck2),
        total_abs_gap=710000,
        max_org_gap_share=Decimal("0.704"),
    )
    assert group.total_abs_gap == 710000

    # float 금액 거부 (StrictInt)
    with pytest.raises(ValidationError):
        ClusterGroup(
            cluster_id="CL_02",
            scope=ClusterScope.LOCAL_ISSUE,
            title="테스트",
            common_cause="테스트",
            primary_tag=ReasonTag.OTHER,
            impact_nature=ImpactNature.UNKNOWN,
            org_ids=("ORG_MKT",),
            org_names=("마케팅본부",),
            doc_ids=("DOC_1",),
            cell_keys=(ck1,),
            total_abs_gap=710000.0,  # type: ignore[arg-type]
            max_org_gap_share=Decimal("1.0"),
        )

    # 중복 cell_key 거부
    with pytest.raises(ValidationError, match="중복 제거"):
        ClusterGroup(
            cluster_id="CL_03",
            scope=ClusterScope.LOCAL_ISSUE,
            title="중복 테스트",
            common_cause="중복 테스트",
            primary_tag=ReasonTag.OTHER,
            impact_nature=ImpactNature.UNKNOWN,
            org_ids=("ORG_MKT",),
            org_names=("마케팅본부",),
            doc_ids=("DOC_1", "DOC_2"),
            cell_keys=(ck1, ck1),
            total_abs_gap=500000,
            max_org_gap_share=Decimal("1.0"),
        )


def test_p2_reconciliation_and_report_r_models() -> None:
    amt = MentionedAmountItem(
        raw_text="프로모션 30억 증가",
        amount_str="30",
        unit=AmountUnit.KRW_100M,
        direction=AmountDirection.INCREASE,
        is_duplicate_or_subtotal=False,
        normalized_krw_thousand=3000000,
    )
    rec = ReconciliationSummary(
        target_gap=5000000,
        explained_sum=3000000,
        unexplained_gap=2000000,
        coverage_rate=Decimal("0.6000"),
        status=ReconciliationStatus.UNDER_EXPLAINED,
    )
    assert amt.normalized_krw_thousand == 3000000
    assert rec.status is ReconciliationStatus.UNDER_EXPLAINED

    slot = BoundSlot(
        slot_id="OP_GAP",
        formatted="-15.00억원",
        amount_krw_thousand=-1500000,
        unit="억원",
        numeric_direction=SlotDirection.DOWN,
        business_favorability=SlotFavorability.UNFAVORABLE,
        semantic_hint="영업이익 계획 미달(불리)",
        required=True,
    )
    report = ReportR(
        year_month="2026-10",
        executive_headline="전사 영업이익은 계획 대비 -15.00억원 하회했습니다.",
        section1_gap_summary=ReportSection1Gap(
            three_tier=(
                ThreeTierSummaryRow(
                    metric_name="영업이익",
                    base_amount=5000000,
                    curr_amount=3500000,
                    gap_amount=-1500000,
                    gap_rate=Decimal("-0.3000"),
                ),
            ),
            top_gaps=(
                TopGapSummaryRow(
                    org_id="ORG_MKT",
                    org_name="마케팅본부",
                    sheet_type=SheetType.OPEX,
                    account_code="OPEX_01",
                    account_name="판매촉진비",
                    base_amount=1000000,
                    curr_amount=1500000,
                    gap_amount=500000,
                    gap_rate=Decimal("0.5000"),
                ),
            ),
            contrib_by_org_account=(
                ContribSummaryRow(
                    label="마케팅본부 / 판매촉진비",
                    count=1,
                    count_share_pct=Decimal("10.0"),
                    abs_amount=500000,
                    amount_share_pct=Decimal("25.0"),
                ),
            ),
            narrative_bullets=("마케팅본부 판매촉진비 초과 집행이 주요 악화 요인입니다.",),
        ),
        section2_trend_baseline=ReportSection2Trend(
            recommended_baseline=BaselineChoice.MULTI_MONTH_SUM,
            baseline_reason_code="CALENDAR_OR_HOLIDAY_SHIFT",
            business_days=19,
            prev_year_business_days=21,
            business_days_diff=-2,
            yoy_rate=Decimal("-0.1200"),
            qoq_rate=Decimal("0.0400"),
            narrative_bullets=("영업일수 차이로 9~10월 합산 병행 비교를 권장합니다.",),
        ),
        section3_reason_insights=ReportSection3Insights(
            tag_aggregates=(
                TagAggregateRow(
                    tag=ReasonTag.PROMOTION_MKT,
                    doc_count=3,
                    total_abs_gap=750000,
                ),
            ),
            common_clusters=(),
            local_clusters=(),
            followup_doc_ids=(),
            narrative_bullets=("추석 프로모션 집행이 전사 공통 이슈로 탐지되었습니다.",),
        ),
        slots={"OP_GAP": slot},
        verification_passed=True,
        used_fallback=False,
        markdown="# 2026-10 전사 월간 손익 갭 요약 리포트",
    )
    assert report.comparison_kind == "PLAN_VS_CURRENT"
    assert report.verification_passed is True


# ---------- P2 선제 예약 필드 (11/25 하위호환 보강: 기본값이 있어 기존 호출은 그대로 동작) ----------
def _amount_item(**extra) -> MentionedAmountItem:
    return MentionedAmountItem(
        raw_text="프로모션 약 30억 증가",
        amount_str="30",
        unit=AmountUnit.KRW_100M,
        direction=AmountDirection.INCREASE,
        is_duplicate_or_subtotal=False,
        **extra,
    )


def test_reconciliation_status_adds_sign_mismatch_and_keeps_existing_members() -> None:
    assert ReconciliationStatus.SIGN_MISMATCH.value == "SIGN_MISMATCH"
    assert {"MATCHED", "UNDER_EXPLAINED", "OVER_EXPLAINED", "NO_AMOUNT_MENTIONED"} <= {s.value for s in ReconciliationStatus}
    summary = ReconciliationSummary(
        target_gap=4_000_000,
        explained_sum=-3_500_000,
        unexplained_gap=7_500_000,
        coverage_rate=Decimal("-0.8750"),
        status=ReconciliationStatus.SIGN_MISMATCH,
    )
    assert summary.status is ReconciliationStatus.SIGN_MISMATCH


def test_mentioned_amount_item_new_fields_default_to_exact_amount_without_reversal() -> None:
    item = _amount_item()
    assert item.is_approximate is False
    assert item.expected_reversal_month is None
    assert item.normalized_krw_thousand is None


def test_mentioned_amount_item_accepts_approximate_flag_and_reversal_month() -> None:
    item = _amount_item(is_approximate=True, expected_reversal_month="2026-11", normalized_krw_thousand=3_000_000)
    assert (item.is_approximate, item.expected_reversal_month) == (True, "2026-11")
    assert MentionedAmountItem.model_validate_json(item.model_dump_json()) == item
    with pytest.raises(ValidationError):
        item.is_approximate = False  # type: ignore[misc]


def test_mentioned_amount_item_still_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        _amount_item(linked_cells=())


# ---------- P2 계약 확장 (CELL-207, 담당 A·B 합의 11/26): 모두 기본값이 있어 기존 호출은 그대로 동작 ----------
def test_mentioned_amount_item_range_nature_and_target_cell_default_to_none() -> None:
    item = _amount_item()
    assert (item.normalized_min_krw_thousand, item.normalized_max_krw_thousand) == (None, None)
    assert item.impact_nature is None and item.target_cell is None


def test_mentioned_amount_item_accepts_integer_range_and_item_nature() -> None:
    from contracts import CellKey, ImpactNature
    cell = CellKey(org_id="ORG_1", account_code="OPEX_01", year_month="2026-10")
    item = _amount_item(
        is_approximate=True, normalized_min_krw_thousand=1_800_000, normalized_max_krw_thousand=2_200_000,
        impact_nature=ImpactNature.ONE_OFF, target_cell=cell,
    )
    assert (item.normalized_min_krw_thousand, item.normalized_max_krw_thousand) == (1_800_000, 2_200_000)
    assert item.impact_nature is ImpactNature.ONE_OFF and item.target_cell == cell
    assert MentionedAmountItem.model_validate_json(item.model_dump_json()) == item


def test_mentioned_amount_item_rejects_float_range_and_inverted_range() -> None:
    with pytest.raises(ValidationError):
        _amount_item(normalized_min_krw_thousand=1.5)
    with pytest.raises(ValidationError):
        _amount_item(normalized_min_krw_thousand=2_200_000, normalized_max_krw_thousand=1_800_000)


def test_reconciliation_summary_has_approximate_item_flag_does_not_change_status() -> None:
    base = dict(target_gap=2_000_000, explained_sum=2_000_000, unexplained_gap=0, status=ReconciliationStatus.MATCHED)
    assert ReconciliationSummary(**base).has_approximate_item is False
    flagged = ReconciliationSummary(**base, has_approximate_item=True)
    assert flagged.has_approximate_item is True and flagged.status is ReconciliationStatus.MATCHED


def test_approval_status_defaults_to_approved_and_accepts_unapproved_and_rejected() -> None:
    from contracts import ApprovalStatus, ExplanationMeta, SheetType
    assert {s.value for s in ApprovalStatus} == {"APPROVED", "UNAPPROVED", "REJECTED"}
    fields = dict(org_id="O", org_name="조직", account_code="A", sheet_type=SheetType.OPEX,
                  year_month="2026-10", gap_amount=1000, tags=["#태그"])
    assert ExplanationMeta(**fields).approval_status is ApprovalStatus.APPROVED
    assert ExplanationMeta(**fields, approval_status=ApprovalStatus.REJECTED).approval_status is ApprovalStatus.REJECTED


def test_amount_unit_adds_krw1_percent_and_unknown_keeping_existing_units() -> None:
    assert {u.value for u in AmountUnit} == {
        "KRW_THOUSAND",
        "KRW_MILLION",
        "KRW_100M",
        "KRW_TRILLION",
        "KRW_1",
        "PERCENT",
        "UNKNOWN",
    }


def test_mentioned_amount_item_p2_extra_fields_default_to_none_and_roundtrip() -> None:
    default_item = _amount_item()
    assert default_item.amount_min_str is None
    assert default_item.amount_max_str is None
    assert default_item.placeholder_id is None
    assert default_item.percent_base is None

    ranged = MentionedAmountItem(
        raw_text="가을 캠페인 약 18~22억 수준 집행",
        amount_str="18~22",
        unit=AmountUnit.KRW_100M,
        direction=AmountDirection.INCREASE,
        is_duplicate_or_subtotal=False,
        amount_min_str="18",
        amount_max_str="22",
        placeholder_id="DOC_01:AMT_01",
        is_approximate=True,
        normalized_min_krw_thousand=1_800_000,
        normalized_max_krw_thousand=2_200_000,
    )
    assert (ranged.amount_min_str, ranged.amount_max_str) == ("18", "22")
    assert ranged.placeholder_id == "DOC_01:AMT_01"
    assert MentionedAmountItem.model_validate_json(ranged.model_dump_json()) == ranged

    pct = MentionedAmountItem(
        raw_text="전년비 단가 10% 상승",
        amount_str="10",
        unit=AmountUnit.PERCENT,
        direction=AmountDirection.INCREASE,
        is_duplicate_or_subtotal=False,
        percent_base="PY",
        placeholder_id="DOC_02:AMT_01",
    )
    assert pct.unit is AmountUnit.PERCENT and pct.percent_base == "PY"
    assert MentionedAmountItem.model_validate_json(pct.model_dump_json()) == pct

    # amount_min_str / amount_max_str은 쌍으로만 허용
    with pytest.raises(ValidationError, match="쌍"):
        _amount_item(amount_min_str="18")
    with pytest.raises(ValidationError, match="쌍"):
        _amount_item(amount_max_str="22")
    with pytest.raises(ValidationError):
        _amount_item(placeholder_id="")


def test_percent_reference_item_is_frozen_strict_int_and_estimate_only() -> None:
    from contracts import PercentReferenceItem

    ref = PercentReferenceItem(
        raw_text="전년비 단가 10% 상승 영향",
        percent_str="10",
        direction=AmountDirection.INCREASE,
        percent_base="PY",
        estimated_krw_thousand=250_000,
    )
    assert ref.is_estimate is True
    assert ref.estimated_krw_thousand == 250_000
    assert PercentReferenceItem.model_validate_json(ref.model_dump_json()) == ref

    minimal = PercentReferenceItem(
        raw_text="단가 5% 하락",
        percent_str="5",
        direction=AmountDirection.DECREASE,
    )
    assert minimal.percent_base is None and minimal.estimated_krw_thousand is None and minimal.is_estimate is True

    with pytest.raises(ValidationError):
        ref.percent_str = "20"  # type: ignore[misc]
    with pytest.raises(ValidationError):
        PercentReferenceItem(
            raw_text="단가 10% 상승",
            percent_str="10",
            direction=AmountDirection.INCREASE,
            estimated_krw_thousand=250_000.5,  # type: ignore[arg-type]
        )
    with pytest.raises(ValidationError):
        PercentReferenceItem(
            raw_text="단가 10% 상승",
            percent_str="10",
            direction=AmountDirection.INCREASE,
            is_estimate=False,  # type: ignore[arg-type]
        )


def test_reconciliation_summary_p2_fields_defaults_and_tuple_immutability() -> None:
    summary = ReconciliationSummary(
        target_gap=5_000_000,
        explained_sum=5_000_000,
        unexplained_gap=0,
        coverage_rate=Decimal("1.0000"),
        status=ReconciliationStatus.MATCHED,
    )
    assert summary.is_range_match is False
    assert summary.within_materiality_tolerance is False
    assert summary.explained_min_krw_thousand is None
    assert summary.explained_max_krw_thousand is None
    assert summary.unit_check_rejections == ()
    assert summary.percent_reference_items == ()
    assert summary.needs_cell_split_followup is False
    assert summary.combined_gap_has_offset is False
    assert summary.followup_questions == ()
    assert isinstance(summary.unit_check_rejections, tuple)
    assert isinstance(summary.percent_reference_items, tuple)
    assert isinstance(summary.followup_questions, tuple)


def test_reconciliation_summary_within_materiality_tolerance_does_not_change_status() -> None:
    from contracts import PercentReferenceItem

    ref = PercentReferenceItem(
        raw_text="전년비 단가 10% 상승",
        percent_str="10",
        direction=AmountDirection.INCREASE,
        percent_base="PY",
        estimated_krw_thousand=300_000,
    )
    # 갭 +50억, 소명 +46억 → 잔액 +4억(중요성 이내)이어도 상태는 UNDER_EXPLAINED 유지
    under = ReconciliationSummary(
        target_gap=5_000_000,
        explained_sum=4_600_000,
        unexplained_gap=400_000,
        coverage_rate=Decimal("0.9200"),
        status=ReconciliationStatus.UNDER_EXPLAINED,
        within_materiality_tolerance=True,
        explained_min_krw_thousand=4_600_000,
        explained_max_krw_thousand=4_600_000,
        unit_check_rejections=("1,500원: 천원 단위 정수가 아니므로 단위 확인 필요",),
        percent_reference_items=(ref,),
        needs_cell_split_followup=True,
        combined_gap_has_offset=True,
        followup_questions=("[셀 분리 요청] 다중 셀 연결 항목의 셀별 금액을 기재해 주세요.",),
    )
    assert under.status is ReconciliationStatus.UNDER_EXPLAINED
    assert under.within_materiality_tolerance is True
    assert under.is_range_match is False
    assert ReconciliationSummary.model_validate_json(under.model_dump_json()) == under

    # 범위 구간 일치 시 MATCHED + is_range_match=True
    range_matched = ReconciliationSummary(
        target_gap=2_000_000,
        explained_sum=2_000_000,
        unexplained_gap=0,
        coverage_rate=Decimal("1.0000"),
        status=ReconciliationStatus.MATCHED,
        has_approximate_item=True,
        is_range_match=True,
        explained_min_krw_thousand=1_800_000,
        explained_max_krw_thousand=2_200_000,
    )
    assert range_matched.status is ReconciliationStatus.MATCHED
    assert range_matched.is_range_match is True and range_matched.has_approximate_item is True
    with pytest.raises(ValidationError):
        range_matched.is_range_match = False  # type: ignore[misc]


def test_reconciliation_summary_rejects_float_bounds_inverted_range_and_unknown_fields() -> None:
    base = dict(target_gap=2_500_000, explained_sum=2_200_000, unexplained_gap=300_000, status=ReconciliationStatus.UNDER_EXPLAINED)
    with pytest.raises(ValidationError):
        ReconciliationSummary(**base, explained_min_krw_thousand=1_800_000.5)  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        ReconciliationSummary(**base, explained_max_krw_thousand=2_200_000.5)  # type: ignore[arg-type]
    with pytest.raises(ValidationError, match="하한"):
        ReconciliationSummary(**base, explained_min_krw_thousand=2_200_000, explained_max_krw_thousand=1_800_000)
    with pytest.raises(ValidationError):
        ReconciliationSummary(**base, unit_check_rejections=("",))
    with pytest.raises(ValidationError):
        ReconciliationSummary(**base, followup_questions=("",))
    with pytest.raises(ValidationError):
        ReconciliationSummary(**base, unknown_extra=True)  # type: ignore[call-arg]


def test_reconciliation_summary_range_match_requires_matched_status() -> None:
    for bad_status in (
        ReconciliationStatus.UNDER_EXPLAINED,
        ReconciliationStatus.OVER_EXPLAINED,
        ReconciliationStatus.SIGN_MISMATCH,
        ReconciliationStatus.NO_AMOUNT_MENTIONED,
    ):
        with pytest.raises(ValidationError, match="MATCHED"):
            ReconciliationSummary(
                target_gap=2_000_000,
                explained_sum=1_500_000,
                unexplained_gap=500_000,
                status=bad_status,
                is_range_match=True,
            )


def test_mentioned_amount_item_percent_forbids_normalized_krw_amounts() -> None:
    base = dict(
        raw_text="전년비 단가 10% 상승",
        amount_str="10",
        unit=AmountUnit.PERCENT,
        direction=AmountDirection.INCREASE,
        is_duplicate_or_subtotal=False,
        percent_base="PY",
    )
    ok = MentionedAmountItem(**base)
    assert ok.normalized_krw_thousand is None

    with pytest.raises(ValidationError, match="PERCENT"):
        MentionedAmountItem(**base, normalized_krw_thousand=100_000)
    with pytest.raises(ValidationError, match="PERCENT"):
        MentionedAmountItem(**base, normalized_min_krw_thousand=100_000, normalized_max_krw_thousand=200_000)


def test_mentioned_amount_item_placeholder_id_pattern() -> None:
    assert _amount_item(placeholder_id="DOC_01:AMT_01").placeholder_id == "DOC_01:AMT_01"
    assert _amount_item(placeholder_id="DOC_100:AMT_12").placeholder_id == "DOC_100:AMT_12"
    for bad in ("DOC_1:AMT_01", "DOC_01:AMT_1", "AMT_01", "doc_01:amt_01", "DOC_01:AMT_01 "):
        with pytest.raises(ValidationError):
            _amount_item(placeholder_id=bad)


def test_min_max_integer_bounds_require_pairs() -> None:
    with pytest.raises(ValidationError, match="쌍"):
        _amount_item(normalized_min_krw_thousand=1_800_000)
    with pytest.raises(ValidationError, match="쌍"):
        _amount_item(normalized_max_krw_thousand=2_200_000)

    base = dict(target_gap=2_500_000, explained_sum=2_200_000, unexplained_gap=300_000, status=ReconciliationStatus.UNDER_EXPLAINED)
    with pytest.raises(ValidationError, match="쌍"):
        ReconciliationSummary(**base, explained_min_krw_thousand=1_800_000)
    with pytest.raises(ValidationError, match="쌍"):
        ReconciliationSummary(**base, explained_max_krw_thousand=2_200_000)
