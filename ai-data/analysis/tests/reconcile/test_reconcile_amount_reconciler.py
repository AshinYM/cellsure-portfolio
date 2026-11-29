"""P2 F5 금액 정산기(`reconcile/amount_reconciler.py`) 단위·경계·개발셋 테스트 (담당 A, CELL-207).

`labeling.py` → 정산 경계(`tuple[MentionedAmountItem, ...]`) fixture로
5종 상태 판정, 소계·NEUTRAL 제외, 범위 구간 일치·최근접 경계 잔액, 중요성 허용오차 분리,
거절 사유·비율 참고 전달, 다중 셀 분기, 결정론 보완 질문, 패키지 경계를 검증한다.
LLM 호출 0회, `OPENAI_API_KEY` 불필요.
"""
from __future__ import annotations

import ast
import json
from decimal import Decimal
from pathlib import Path

import pytest

from contracts import (
    AmountDirection,
    AmountUnit,
    CellKey,
    MentionedAmountItem,
    PercentReferenceItem,
    ReconciliationStatus,
)
from reconcile.amount_reconciler import (
    DEFAULT_MATERIALITY_ABS_KRW_THOUSAND,
    DEFAULT_MATERIALITY_RATE,
    _format_eok,
    reconcile_amounts,
)

ANALYSIS_DIR = Path(__file__).resolve().parents[2]
DEV_EVAL_PATH = ANALYSIS_DIR / "mock_data" / "p2_f5_eval" / "cases.json"
EOK = 100_000


def _item(
    amount_krw_thousand: int | None = None,
    *,
    raw_text: str = "프로모션 집행",
    amount_str: str = "10",
    unit: AmountUnit = AmountUnit.KRW_100M,
    direction: AmountDirection = AmountDirection.INCREASE,
    is_duplicate_or_subtotal: bool = False,
    is_approximate: bool = False,
    min_krw_thousand: int | None = None,
    max_krw_thousand: int | None = None,
    target_cell: CellKey | None = None,
    percent_base: str | None = None,
) -> MentionedAmountItem:
    return MentionedAmountItem(
        raw_text=raw_text,
        amount_str=amount_str,
        unit=unit,
        direction=direction,
        is_duplicate_or_subtotal=is_duplicate_or_subtotal,
        normalized_krw_thousand=amount_krw_thousand,
        is_approximate=is_approximate,
        normalized_min_krw_thousand=min_krw_thousand,
        normalized_max_krw_thousand=max_krw_thousand,
        target_cell=target_cell,
        percent_base=percent_base,
    )


def _pct_ref(raw_text: str = "단가 10% 상승", percent_str: str = "10") -> PercentReferenceItem:
    return PercentReferenceItem(
        raw_text=raw_text,
        percent_str=percent_str,
        direction=AmountDirection.INCREASE,
        percent_base="PY",
    )


# ---------- 1. 기본 5종 상태 판정 & 소계·NEUTRAL 제외 ----------


def test_단일_및_복수_leaf_항목_합산이_갭과_정확히_일치하면_MATCHED다() -> None:
    items = (
        _item(12 * EOK, raw_text="프로모션 12억 증가"),
        _item(8 * EOK, raw_text="외주비 8억 증가"),
    )

    summary = reconcile_amounts(20 * EOK, items)

    assert summary.status is ReconciliationStatus.MATCHED
    assert (summary.explained_sum, summary.unexplained_gap) == (20 * EOK, 0)
    assert summary.coverage_rate == Decimal("1.0000")
    assert summary.is_range_match is False
    assert summary.has_approximate_item is False
    assert summary.explained_min_krw_thousand is None
    assert summary.explained_max_krw_thousand is None
    assert summary.followup_questions == ()


def test_증가와_감소_상쇄_합산이_정확히_계산되고_이중_부호_반전이_없다() -> None:
    items = (
        _item(30 * EOK, raw_text="신규 캠페인 30억 증가", direction=AmountDirection.INCREASE),
        _item(10 * EOK, raw_text="고정비 10억 절감", direction=AmountDirection.DECREASE),
        _item(-5 * EOK, raw_text="임차료 △5억 감소", direction=AmountDirection.DECREASE),
    )

    summary = reconcile_amounts(15 * EOK, items)

    assert summary.status is ReconciliationStatus.MATCHED
    assert (summary.explained_sum, summary.unexplained_gap) == (15 * EOK, 0)
    assert summary.coverage_rate == Decimal("1.0000")


def test_상위_소계와_NEUTRAL_기준치는_합산에서_제외된다() -> None:
    items = (
        _item(50 * EOK, raw_text="연간 예산 50억 중", direction=AmountDirection.NEUTRAL),
        _item(20 * EOK, raw_text="총 20억 초과", is_duplicate_or_subtotal=True),
        _item(12 * EOK, raw_text="광고비 12억"),
        _item(8 * EOK, raw_text="제작비 8억"),
    )

    summary = reconcile_amounts(20 * EOK, items)

    assert summary.status is ReconciliationStatus.MATCHED
    assert (summary.explained_sum, summary.unexplained_gap) == (20 * EOK, 0)


def test_유효_금액_항목이_0건이면_NO_AMOUNT_MENTIONED와_보완_질문을_반환한다() -> None:
    items = (
        _item(50 * EOK, raw_text="연간 예산 50억 중", direction=AmountDirection.NEUTRAL),
        _item(10 * EOK, raw_text="소계 10억", is_duplicate_or_subtotal=True),
    )
    rejections = ("3천: 단위가 모호하여 금액 확인 필요",)
    pct_refs = (_pct_ref(),)

    summary = reconcile_amounts(
        15 * EOK, items, unit_check_rejections=rejections, percent_reference_items=pct_refs,
    )

    assert summary.status is ReconciliationStatus.NO_AMOUNT_MENTIONED
    assert (summary.explained_sum, summary.unexplained_gap) == (0, 15 * EOK)
    assert summary.coverage_rate == Decimal("0.0000")
    assert summary.unit_check_rejections == rejections
    assert summary.percent_reference_items == pct_refs
    assert summary.within_materiality_tolerance is False
    assert any("15.00억원" in q for q in summary.followup_questions)
    assert any("단위 확인" in q for q in summary.followup_questions)


def test_소명_합계가_갭보다_작으면_UNDER_EXPLAINED고_중요성_이내여도_상태는_유지된다() -> None:
    # 갭 +50억, 소명 +46억 → 잔액 +4억 <= max(50억*10%=5억, 0.5억) → 중요성 이내이나 UNDER_EXPLAINED 유지
    within = reconcile_amounts(50 * EOK, (_item(46 * EOK),))
    assert within.status is ReconciliationStatus.UNDER_EXPLAINED
    assert (within.explained_sum, within.unexplained_gap) == (46 * EOK, 4 * EOK)
    assert within.coverage_rate == Decimal("0.9200")
    assert within.within_materiality_tolerance is True
    assert within.followup_questions == ()

    # 갭 +50억, 소명 +30억 → 잔액 +20억 > 5억 → 중요성 초과, 보완 질문 생성
    outside = reconcile_amounts(50 * EOK, (_item(30 * EOK),))
    assert outside.status is ReconciliationStatus.UNDER_EXPLAINED
    assert (outside.explained_sum, outside.unexplained_gap) == (30 * EOK, 20 * EOK)
    assert outside.within_materiality_tolerance is False
    assert any("20.00억원" in q for q in outside.followup_questions)


def test_소명_합계가_갭을_초과하면_OVER_EXPLAINED고_음수_갭에서도_대칭으로_판정한다() -> None:
    pos_over = reconcile_amounts(10 * EOK, (_item(15 * EOK),))
    assert pos_over.status is ReconciliationStatus.OVER_EXPLAINED
    assert (pos_over.explained_sum, pos_over.unexplained_gap) == (15 * EOK, -5 * EOK)
    assert pos_over.within_materiality_tolerance is False
    assert any("초과" in q for q in pos_over.followup_questions)

    neg_over = reconcile_amounts(-10 * EOK, (_item(15 * EOK, direction=AmountDirection.DECREASE),))
    assert neg_over.status is ReconciliationStatus.OVER_EXPLAINED
    assert (neg_over.explained_sum, neg_over.unexplained_gap) == (-15 * EOK, 5 * EOK)
    assert neg_over.coverage_rate == Decimal("1.5000")

    neg_under = reconcile_amounts(-10 * EOK, (_item(6 * EOK, direction=AmountDirection.DECREASE),))
    assert neg_under.status is ReconciliationStatus.UNDER_EXPLAINED
    assert (neg_under.explained_sum, neg_under.unexplained_gap) == (-6 * EOK, -4 * EOK)
    assert neg_under.coverage_rate == Decimal("0.6000")


def test_갭과_소명_합계의_부호가_반대면_SIGN_MISMATCH다() -> None:
    summary = reconcile_amounts(
        40 * EOK,
        (_item(35 * EOK, raw_text="비용 35억 감소", direction=AmountDirection.DECREASE),),
    )

    assert summary.status is ReconciliationStatus.SIGN_MISMATCH
    assert (summary.explained_sum, summary.unexplained_gap) == (-35 * EOK, 75 * EOK)
    assert summary.coverage_rate == Decimal("-0.8750")
    assert summary.within_materiality_tolerance is False
    assert any("방향 불일치" in q for q in summary.followup_questions)


def test_갭이_0원일_때_상쇄_합산이_0이면_MATCHED고_0이_아니면_OVER_EXPLAINED다() -> None:
    matched = reconcile_amounts(
        0,
        (_item(10 * EOK, direction=AmountDirection.INCREASE), _item(10 * EOK, direction=AmountDirection.DECREASE)),
    )
    assert matched.status is ReconciliationStatus.MATCHED
    assert (matched.explained_sum, matched.unexplained_gap, matched.coverage_rate) == (0, 0, None)

    over = reconcile_amounts(0, (_item(10 * EOK),))
    assert over.status is ReconciliationStatus.OVER_EXPLAINED
    assert (over.explained_sum, over.unexplained_gap, over.coverage_rate) == (10 * EOK, -10 * EOK, None)


# ---------- 2. 범위 항목(구간 일치 · 최근접 경계 잔액 · 근사 플래그) ----------


def test_범위_구간에_갭이_포함되면_MATCHED와_is_range_match가_설정되고_잔액은_0이다() -> None:
    items = (
        _item(
            raw_text="프로모션 약 18~22억", amount_str="18~22",
            is_approximate=True, min_krw_thousand=18 * EOK, max_krw_thousand=22 * EOK,
        ),
    )

    summary = reconcile_amounts(20 * EOK, items)

    assert summary.status is ReconciliationStatus.MATCHED
    assert summary.is_range_match is True
    assert summary.has_approximate_item is True
    assert (summary.explained_sum, summary.unexplained_gap) == (20 * EOK, 0)
    assert (summary.explained_min_krw_thousand, summary.explained_max_krw_thousand) == (18 * EOK, 22 * EOK)
    assert summary.coverage_rate == Decimal("1.0000")
    assert summary.followup_questions == ()


def test_범위_구간_밖_갭은_가까운_경계를_기준으로_explained_sum과_잔액을_계산한다() -> None:
    ranged = _item(
        raw_text="약 18~22억", amount_str="18~22",
        is_approximate=True, min_krw_thousand=18 * EOK, max_krw_thousand=22 * EOK,
    )

    under = reconcile_amounts(30 * EOK, (ranged,))
    assert under.status is ReconciliationStatus.UNDER_EXPLAINED
    assert under.is_range_match is False
    assert (under.explained_min_krw_thousand, under.explained_max_krw_thousand) == (18 * EOK, 22 * EOK)
    assert (under.explained_sum, under.unexplained_gap) == (22 * EOK, 8 * EOK)

    over = reconcile_amounts(15 * EOK, (ranged,))
    assert over.status is ReconciliationStatus.OVER_EXPLAINED
    assert over.is_range_match is False
    assert (over.explained_sum, over.unexplained_gap) == (18 * EOK, -3 * EOK)

    # 음수 방향 범위(18~22억 감소 → -22억..-18억)도 대칭 동작
    dec_ranged = _item(
        raw_text="약 18~22억 절감", amount_str="18~22", direction=AmountDirection.DECREASE,
        is_approximate=True, min_krw_thousand=18 * EOK, max_krw_thousand=22 * EOK,
    )
    neg_match = reconcile_amounts(-20 * EOK, (dec_ranged,))
    assert neg_match.status is ReconciliationStatus.MATCHED and neg_match.is_range_match is True
    assert (neg_match.explained_min_krw_thousand, neg_match.explained_max_krw_thousand) == (-22 * EOK, -18 * EOK)
    assert (neg_match.explained_sum, neg_match.unexplained_gap) == (-20 * EOK, 0)

    neg_under = reconcile_amounts(-30 * EOK, (dec_ranged,))
    assert neg_under.status is ReconciliationStatus.UNDER_EXPLAINED
    assert (neg_under.explained_sum, neg_under.unexplained_gap) == (-22 * EOK, -8 * EOK)


def test_단일_항목의_근사_플래그는_상태를_바꾸지_않고_제외된_소계의_근사_표시는_전파되지_않는다() -> None:
    approx_leaf = reconcile_amounts(20 * EOK, (_item(20 * EOK, is_approximate=True),))
    assert approx_leaf.status is ReconciliationStatus.MATCHED
    assert approx_leaf.has_approximate_item is True
    assert approx_leaf.is_range_match is False

    approx_subtotal_only = reconcile_amounts(
        20 * EOK,
        (_item(20 * EOK, is_duplicate_or_subtotal=True, is_approximate=True), _item(20 * EOK, is_approximate=False)),
    )
    assert approx_subtotal_only.status is ReconciliationStatus.MATCHED
    assert approx_subtotal_only.has_approximate_item is False


# ---------- 3. 항목 내 PERCENT·UNKNOWN 방어, 다중 셀 분기, 결함 보완 질문 ----------


def test_items_안의_PERCENT와_UNKNOWN_항목은_합산에서_제외하고_참고_및_거절로_분리한다() -> None:
    items = (
        _item(10 * EOK, raw_text="프로모션 10억"),
        _item(None, raw_text="단가 10% 상승", amount_str="10", unit=AmountUnit.PERCENT, percent_base="PY"),
        _item(None, raw_text="기타 3천", amount_str="3천", unit=AmountUnit.UNKNOWN),
    )

    summary = reconcile_amounts(10 * EOK, items)

    assert summary.status is ReconciliationStatus.MATCHED
    assert summary.explained_sum == 10 * EOK
    assert len(summary.percent_reference_items) == 1
    assert summary.percent_reference_items[0].percent_str == "10"
    assert len(summary.unit_check_rejections) == 1
    assert "3천" in summary.unit_check_rejections[0]


def test_다중_셀_연결에서_미지정_항목과_부호_상쇄를_감지하고_보완_질문을_생성한다() -> None:
    cell_a = CellKey(org_id="ORG_MKT", account_code="OPEX_01", year_month="2026-10")
    unassigned = reconcile_amounts(
        10 * EOK,
        (_item(10 * EOK, target_cell=None),),
        linked_cell_gaps=(15 * EOK, -5 * EOK),
        detected_defects=("원인불명_추상표현", "MISSING_RECOVERY_MONTH"),
    )
    assert unassigned.needs_cell_split_followup is True
    assert unassigned.combined_gap_has_offset is True
    assert any("셀 분리" in q for q in unassigned.followup_questions)
    assert any("구체화" in q for q in unassigned.followup_questions)
    assert any("이연 시점" in q for q in unassigned.followup_questions)

    assigned = reconcile_amounts(10 * EOK, (_item(10 * EOK, target_cell=cell_a),), linked_cell_gaps=(6 * EOK, 4 * EOK))
    assert assigned.needs_cell_split_followup is False
    assert assigned.combined_gap_has_offset is False


def test_잘못된_숫자_타입과_음수_INCREASE_항목을_거부한다() -> None:
    with pytest.raises(TypeError):
        reconcile_amounts(True, ())  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        reconcile_amounts(10.5, ())  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        reconcile_amounts(10 * EOK, (), tolerance_rate=0.1)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        reconcile_amounts(10 * EOK, (), tolerance_rate=Decimal("-0.01"))
    with pytest.raises(ValueError):
        reconcile_amounts(10 * EOK, (), tolerance_abs_krw_thousand=-1)
    with pytest.raises(ValueError):
        reconcile_amounts(10 * EOK, (_item(-5 * EOK, direction=AmountDirection.INCREASE),))
    with pytest.raises(ValueError):
        reconcile_amounts(
            -10 * EOK,
            (_item(direction=AmountDirection.DECREASE, min_krw_thousand=-5 * EOK, max_krw_thousand=5 * EOK),),
        )
    assert DEFAULT_MATERIALITY_RATE == Decimal("0.10")
    assert DEFAULT_MATERIALITY_ABS_KRW_THOUSAND == 50_000


def test_중요성_경계_절대5천만원_비율10퍼센트_범위부호반대_및_결함중복을_처리한다() -> None:
    # 소액 갭(2억)은 10%(2천만)보다 절대 5천만원(50,000)이 커서 5천만원까지 중요성 이내
    at_abs_tol = reconcile_amounts(2 * EOK, (_item(150_000),))
    over_abs_tol = reconcile_amounts(2 * EOK, (_item(149_999),))
    assert at_abs_tol.within_materiality_tolerance is True and at_abs_tol.followup_questions == ()
    assert over_abs_tol.within_materiality_tolerance is False and len(over_abs_tol.followup_questions) == 1

    # 반대 부호 범위는 SIGN_MISMATCH
    opp_range = reconcile_amounts(
        20 * EOK,
        (_item(direction=AmountDirection.DECREASE, min_krw_thousand=18 * EOK, max_krw_thousand=22 * EOK),),
    )
    assert opp_range.status is ReconciliationStatus.SIGN_MISMATCH
    assert (opp_range.explained_sum, opp_range.unexplained_gap) == (-18 * EOK, 38 * EOK)

    # 중복 결함·미등록 결함·단일 셀 linked_cell_gaps 처리
    dedup = reconcile_amounts(
        10 * EOK, (_item(10 * EOK),),
        linked_cell_gaps=(10 * EOK,),
        detected_defects=("회수시점_누락_이연", "MISSING_RECOVERY_MONTH", "UNKNOWN_DEFECT"),
    )
    assert dedup.needs_cell_split_followup is False
    assert len(dedup.followup_questions) == 1 and "이연 시점" in dedup.followup_questions[0]


@pytest.mark.parametrize("gap,expected_status,expected_range_match,expected_sum,expected_unexplained", [
    (18 * EOK, ReconciliationStatus.MATCHED, True, 18 * EOK, 0),
    (22 * EOK, ReconciliationStatus.MATCHED, True, 22 * EOK, 0),
    (18 * EOK - 1, ReconciliationStatus.OVER_EXPLAINED, False, 18 * EOK, -1),
    (22 * EOK + 1, ReconciliationStatus.UNDER_EXPLAINED, False, 22 * EOK, 1),
])
def test_양수_범위_경계_하한_상한_포함과_1천원_이탈을_정확히_판정한다(
    gap: int,
    expected_status: ReconciliationStatus,
    expected_range_match: bool,
    expected_sum: int,
    expected_unexplained: int,
) -> None:
    ranged = _item(
        raw_text="약 18~22억", amount_str="18~22",
        is_approximate=True, min_krw_thousand=18 * EOK, max_krw_thousand=22 * EOK,
    )

    summary = reconcile_amounts(gap, (ranged,))

    assert summary.status is expected_status
    assert summary.is_range_match is expected_range_match
    assert (summary.explained_sum, summary.unexplained_gap) == (expected_sum, expected_unexplained)


@pytest.mark.parametrize("gap,expected_status,expected_range_match,expected_sum,expected_unexplained", [
    (-22 * EOK, ReconciliationStatus.MATCHED, True, -22 * EOK, 0),
    (-18 * EOK, ReconciliationStatus.MATCHED, True, -18 * EOK, 0),
    (-22 * EOK - 1, ReconciliationStatus.UNDER_EXPLAINED, False, -22 * EOK, -1),
    (-18 * EOK + 1, ReconciliationStatus.OVER_EXPLAINED, False, -18 * EOK, 1),
])
def test_음수_감소_범위_경계_하한_상한_포함과_1천원_이탈을_정확히_판정한다(
    gap: int,
    expected_status: ReconciliationStatus,
    expected_range_match: bool,
    expected_sum: int,
    expected_unexplained: int,
) -> None:
    dec_ranged = _item(
        raw_text="약 18~22억 감소", amount_str="18~22", direction=AmountDirection.DECREASE,
        is_approximate=True, min_krw_thousand=18 * EOK, max_krw_thousand=22 * EOK,
    )

    summary = reconcile_amounts(gap, (dec_ranged,))

    assert summary.status is expected_status
    assert summary.is_range_match is expected_range_match
    assert (summary.explained_sum, summary.unexplained_gap) == (expected_sum, expected_unexplained)


def test_빈_문자열과_공백만_있는_거절_사유는_필터링한다() -> None:
    summary = reconcile_amounts(10 * EOK, (), unit_check_rejections=("", "  ", "단위 미상: 3천"))

    assert len(summary.unit_check_rejections) == 1
    assert summary.unit_check_rejections == ("단위 미상: 3천",)


def test_1억_미만_금액은_보완_질문에서_천원_단위로_표기하고_0점00억원이_나오지_않는다() -> None:
    assert _format_eok(0) == "0천원"
    assert _format_eok(-50_000, signed=False) == "50,000천원"

    sign_mis = reconcile_amounts(-300, (_item(1 * EOK),))
    assert any("-300천원" in q and "+1.00억원" in q for q in sign_mis.followup_questions)
    assert all("0.00억원" not in q for q in sign_mis.followup_questions)

    small_under = reconcile_amounts(12_500, ())
    assert any("+12,500천원" in q for q in small_under.followup_questions)
    assert all("0.00억원" not in q for q in small_under.followup_questions)

    zero_gap = reconcile_amounts(0, ())
    assert any("0천원" in q for q in zero_gap.followup_questions)
    assert all("0.00억원" not in q for q in zero_gap.followup_questions)

    small_over = reconcile_amounts(0, (_item(50_000),), tolerance_abs_krw_thousand=0)
    assert any("50,000천원" in q for q in small_over.followup_questions)
    assert all("0.00억원" not in q for q in small_over.followup_questions)


def test_입력_계약_a에서_d의_현재_동작을_고정한다() -> None:
    # a. 마스킹 거절 사유와 items UNKNOWN을 중복 전달하면 거절이 2건으로 집계됨
    dup_rej = reconcile_amounts(
        10 * EOK,
        (_item(None, raw_text="3천", amount_str="3천", unit=AmountUnit.UNKNOWN),),
        unit_check_rejections=("단위 미상: 3천",),
    )
    assert len(dup_rej.unit_check_rejections) == 2

    # b. percent_reference_items와 items PERCENT를 중복 전달하면 2건으로 집계됨
    dup_pct = reconcile_amounts(
        10 * EOK,
        (_item(None, raw_text="단가 10% 상승", amount_str="10", unit=AmountUnit.PERCENT),),
        percent_reference_items=(_pct_ref(),),
    )
    assert len(dup_pct.percent_reference_items) == 2

    # c. has_approximate_item은 항목의 is_approximate만 본다(범위여도 False면 False)
    ranged_not_approx = _item(
        raw_text="18~22억", amount_str="18~22",
        is_approximate=False, min_krw_thousand=18 * EOK, max_krw_thousand=22 * EOK,
    )
    res_c = reconcile_amounts(20 * EOK, (ranged_not_approx,))
    assert res_c.is_range_match is True and res_c.has_approximate_item is False

    # d. 소계만 있고 leaf가 없으면 NO_AMOUNT_MENTIONED
    subtotal_only = reconcile_amounts(10 * EOK, (_item(10 * EOK, is_duplicate_or_subtotal=True),))
    assert subtotal_only.status is ReconciliationStatus.NO_AMOUNT_MENTIONED


def test_raw_text가_전월_추정_역분개이면_MISSING_RECOVERY_MONTH를_면제하고_그_외는_유지한다() -> None:
    base_item = (_item(1 * EOK, direction=AmountDirection.DECREASE),)
    defects = ("MISSING_RECOVERY_MONTH", "회수시점_누락_이연", "원인불명_추상표현")

    # PRIOR_MONTH_ACCRUAL_TRUEUP → 이연 회수월 결함만 면제, 다른 결함(원인불명_추상표현)은 유지
    exempted = reconcile_amounts(
        -1 * EOK, base_item,
        raw_text="전월 추정 비용 과대 계상분 환입으로 비용이 1억 감소했습니다.",
        detected_defects=defects,
    )
    assert all("이연 시점" not in q for q in exempted.followup_questions)
    assert any("구체화 요청" in q for q in exempted.followup_questions)

    # ONEOFF_EXCLUDED · 부정어(NOT_APPLICABLE) · 혼재(CONFLICT_MIXED_ACCOUNTING_REVIEW) · raw_text=None → 면제 안 함
    non_exempt_texts: tuple[str | None, ...] = (
        "거래처 분쟁 합의금 및 대손충당금 일회성 회계조정으로 1억 증가했습니다.",
        "전월 미지급비용 역분개 없음, 운영비 1억 증가했습니다.",
        "전월 추정 비용 환입 반영 및 하자보증 충당부채 추가 적립으로 1억 초과했습니다.",
        "",
        None,
    )
    for text in non_exempt_texts:
        res = reconcile_amounts(-1 * EOK, base_item, raw_text=text, detected_defects=("MISSING_RECOVERY_MONTH",))
        assert any("이연 시점" in q for q in res.followup_questions), repr(text)

    with pytest.raises(TypeError):
        reconcile_amounts(-1 * EOK, base_item, raw_text=123)  # type: ignore[arg-type]


# ---------- 4. 패키지 경계·코드 가드 & F5 개발 세트 검증 ----------


def test_amount_reconciler는_패키지_경계와_함수_길이_제한을_지킨다() -> None:
    src = (ANALYSIS_DIR / "reconcile" / "amount_reconciler.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    forbidden_roots = {"audit", "qna", "llm_client", "vector_store", "data_adapter", "openai"}

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            assert all(alias.name.split(".")[0] not in forbidden_roots for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert node.module.split(".")[0] not in forbidden_roots
        elif isinstance(node, ast.While):
            raise AssertionError("amount_reconciler.py에는 while 루프를 두지 않는다")
        elif isinstance(node, ast.FunctionDef):
            assert (node.end_lineno - node.lineno + 1) < 50, node.name


def test_F5_개발_세트_14건이_정답표와_100퍼센트_일치한다() -> None:
    cases = json.loads(DEV_EVAL_PATH.read_text(encoding="utf-8"))
    assert len(cases) == 14

    for case in cases:
        items = tuple(MentionedAmountItem.model_validate(raw) for raw in case["items"])
        pct_refs = tuple(PercentReferenceItem.model_validate(raw) for raw in case.get("percent_reference_items", ()))
        summary = reconcile_amounts(
            case["target_gap"],
            items,
            unit_check_rejections=tuple(case.get("unit_check_rejections", ())),
            percent_reference_items=pct_refs,
            detected_defects=tuple(case.get("detected_defects", ())),
            linked_cell_gaps=tuple(case["linked_cell_gaps"]) if "linked_cell_gaps" in case else None,
        )
        exp = case["expected"]
        assert summary.status is ReconciliationStatus(exp["status"]), case["case_id"]
        assert summary.explained_sum == exp["explained_sum"], case["case_id"]
        assert summary.unexplained_gap == exp["unexplained_gap"], case["case_id"]
        assert summary.is_range_match is exp["is_range_match"], case["case_id"]
        assert summary.has_approximate_item is exp["has_approximate_item"], case["case_id"]
        assert summary.within_materiality_tolerance is exp["within_materiality_tolerance"], case["case_id"]
        assert summary.explained_min_krw_thousand == exp["explained_min_krw_thousand"], case["case_id"]
        assert summary.explained_max_krw_thousand == exp["explained_max_krw_thousand"], case["case_id"]
        assert len(summary.unit_check_rejections) == exp["expected_unit_rejection_count"], case["case_id"]
        assert len(summary.percent_reference_items) == exp["expected_percent_reference_count"], case["case_id"]
        assert summary.needs_cell_split_followup is exp.get("needs_cell_split_followup", False), case["case_id"]
        assert summary.combined_gap_has_offset is exp.get("combined_gap_has_offset", False), case["case_id"]
