"""리포트 R 수치 계산 도우미 시험(담당 A): 3단 손익 계획·실적, 억원 변환·대조, 휴일 이름, 추천 비교 기준.

계산은 전부 파이썬이고 LLM·네트워크는 쓰지 않는다.
"""
import datetime as dt
from decimal import Decimal

import pytest

from contracts import BaselineChoice, MonthlyPnl, gap_rate_of
from data_adapter import LocalJsonSource
from gap_ranker_contrib import (
    CALENDAR_SHIFT_DAYS, BaselineRecommendation, CalendarMeta, TrendComparison, calendar_meta, eok_matches,
    recommended_baseline, three_tier_gap, to_eok, trend_comparison,
)


def row(org="ORG_A", acct="OPEX_01", sheet="OPEX", ym="2026-10", base=1_000, curr=1_500):
    gap = curr - base
    return MonthlyPnl(
        fiscal_year=int(ym[:4]), month=int(ym[5:]), year_month=ym, value_type="ACTUAL",
        org_id=org, org_name=org, sheet_type=sheet, account_code=acct, account_name=acct,
        base_amount=base, curr_amount=curr, gap_amount=gap, gap_rate=gap_rate_of(base, gap),
    )


# ---------- 3단 손익: 계획·실적·갭·증감률 ----------
def sample_rows():
    return [
        row(sheet="REVENUE", acct="R1", base=10_000, curr=9_000),   # 매출 계획 10,000 → 실적 9,000
        row(sheet="OPEX", acct="O1", base=3_000, curr=3_500),
        row(sheet="OPEX", acct="O2", base=2_000, curr=1_900),
    ]


def test_3단_손익은_계획_실적_갭_증감률을_함께_계산한다():
    t = three_tier_gap(sample_rows(), "2026-10")
    assert (t.revenue_base, t.revenue_curr, t.revenue_gap, t.revenue_rate) == (10_000, 9_000, -1_000, Decimal("-0.1000"))
    assert (t.opex_base, t.opex_curr, t.opex_gap, t.opex_rate) == (5_000, 5_400, 400, Decimal("0.0800"))
    assert (t.operating_profit_base, t.operating_profit_curr) == (5_000, 3_600)
    assert (t.operating_profit_gap, t.operating_profit_rate) == (-1_400, Decimal("-0.2800"))


def test_영업이익은_매출에서_영업비용을_뺀_값이고_갭과_맞아떨어진다():
    t = three_tier_gap(sample_rows(), "2026-10")
    assert t.operating_profit_base == t.revenue_base - t.opex_base
    assert t.operating_profit_curr == t.revenue_curr - t.opex_curr
    assert t.operating_profit_curr - t.operating_profit_base == t.operating_profit_gap


def test_계획이_0이면_증감률은_없다():
    t = three_tier_gap([row(sheet="REVENUE", acct="R1", base=0, curr=500)], "2026-10")
    assert t.revenue_gap == 500 and t.revenue_rate is None


def test_영업이익_계획이_음수여도_증감률_분모는_절댓값이다():
    rows = [row(sheet="REVENUE", acct="R1", base=1_000, curr=1_000), row(sheet="OPEX", acct="O1", base=3_000, curr=2_500)]
    t = three_tier_gap(rows, "2026-10")
    assert (t.operating_profit_base, t.operating_profit_curr, t.operating_profit_gap) == (-2_000, -1_500, 500)
    assert t.operating_profit_rate == Decimal("0.2500")


def test_다른_달은_3단_손익에_합산하지_않는다():
    rows = sample_rows() + [row(ym="2026-09", sheet="REVENUE", acct="R1", base=7_000, curr=1_000)]
    t = three_tier_gap(rows, "2026-10")
    assert (t.revenue_base, t.revenue_curr) == (10_000, 9_000)


def test_합성_데이터_2026_10_3단_합계는_갭과_맞아떨어진다():
    t = three_tier_gap(LocalJsonSource().monthly_pnl(), "2026-10")
    assert t.revenue_gap == -190_000
    assert t.revenue_curr - t.revenue_base == t.revenue_gap
    assert t.opex_curr - t.opex_base == t.opex_gap
    assert t.operating_profit_curr - t.operating_profit_base == t.operating_profit_gap


# ---------- 억원 변환·대조 ----------
@pytest.mark.parametrize("krw_thousand, expected", [
    (100_000, "1.00"), (3_000_000, "30.00"), (0, "0.00"),
    (1_234_567, "12.35"),   # 12.34567 → 소수 둘째 자리 반올림
    (-50_000, "-0.50"),
    (500, "0.01"), (-500, "-0.01"),   # 정확히 반(0.005)은 0에서 먼 쪽으로
    (499, "0.00"),
])
def test_천원을_억원으로_바꿔_소수_둘째_자리까지_반올림한다(krw_thousand, expected):
    got = to_eok(krw_thousand)
    assert got == Decimal(expected) and str(got) == expected


@pytest.mark.parametrize("bad", [1.5, "100000", True, None])
def test_억원_변환은_정수_천원만_받는다(bad):
    with pytest.raises(TypeError):
        to_eok(bad)


def test_억원_대조는_반올림_뒤_0_01억원_차이까지_맞는_것으로_본다():
    assert eok_matches(3_000_000, "30.00")
    assert eok_matches(3_000_000, "30.01") and eok_matches(3_000_000, "29.99")
    assert not eok_matches(3_000_000, "30.02") and not eok_matches(3_000_000, "29.98")


def test_억원_대조는_반올림한_값끼리_비교한다():
    assert eok_matches(3_000_499, "30.01")        # 30.00499 → 30.00, 답 30.01과 0.01 차이
    assert not eok_matches(3_000_500, "29.99")    # 30.005 → 30.01, 답 29.99와 0.02 차이
    assert eok_matches(3_000_000, "30.004")       # 답안지 쪽도 소수 둘째 자리로 반올림


def test_억원_대조는_음수도_같은_규칙이다():
    assert eok_matches(-400_000, "-4.00") and eok_matches(-400_000, "-3.99")
    assert not eok_matches(-400_000, "-3.98")


@pytest.mark.parametrize("answer", [30.0, None, [30]])
def test_억원_대조의_답안지_값은_실수형을_받지_않는다(answer):
    with pytest.raises(TypeError):
        eok_matches(3_000_000, answer)


# ---------- 캘린더: 휴일 이름과 설날·추석 ----------
def test_휴일_이름은_날짜와_같은_순서로_나온다():
    m = calendar_meta("2026-10")
    assert len(m.holiday_names) == len(m.holiday_dates) > 0
    assert m.holiday_dates[-1] == dt.date(2026, 10, 9) and "한글" in m.holiday_names[-1]


def test_추석이_있는_9월은_설날_추석_포함으로_표시한다():
    m = calendar_meta("2026-09")
    assert m.has_lunar_holiday is True and any("추석" in n for n in m.holiday_names)


def test_설날이_있는_2월은_설날_추석_포함으로_표시한다():
    assert calendar_meta("2026-02").has_lunar_holiday is True


def test_명절이_없는_10월은_설날_추석_미포함이다():
    assert calendar_meta("2026-10").has_lunar_holiday is False


# ---------- 캘린더: 명절 월 이동(전년 동월과 당월의 설날·추석 포함 여부가 다른가) ----------
@pytest.mark.parametrize("year_month", ["2027-09", "2027-02"])
def test_전년과_당년이_같은_달에_명절이_있으면_이동이_아니다(year_month):
    m = calendar_meta(year_month)
    assert m.has_lunar_holiday is True and m.has_lunar_shift is False
    assert abs(m.business_days_diff) < CALENDAR_SHIFT_DAYS   # 영업일수 차이로 걸리는 경우를 배제한다


@pytest.mark.parametrize("year_month, has_lunar_holiday", [
    ("2026-09", True),    # 2025-10 추석 → 2026-09: 당월에 명절이 생긴 쪽
    ("2026-10", False),   # 당월에는 명절이 없지만 전년 10월에 추석이 있었던 쪽
])
def test_전년_10월_추석이_당년_9월로_이동하면_9월과_10월_모두_이동이다(year_month, has_lunar_holiday):
    m = calendar_meta(year_month)
    assert m.has_lunar_holiday is has_lunar_holiday
    assert m.has_lunar_shift is True


def test_전년에만_명절이_있던_달도_이동이다():
    m = calendar_meta("2025-02")   # 2024-02 설날 → 2025-01 설날
    assert m.has_lunar_holiday is False and m.has_lunar_shift is True


def test_명절_이동_필드는_기본값이_False라_기존_생성_방식이_그대로_동작한다():
    m = CalendarMeta("2026-06", 20, (), 20, 0)
    assert m.has_lunar_holiday is False and m.has_lunar_shift is False


# ---------- 추천 비교 기준(PLAN / YOY / MULTI_MONTH_SUM) ----------
def cal(diff=0, shift=False, lunar=False):
    return CalendarMeta("2026-06", 20, (), 20 - diff, diff, (), lunar, shift)


def trend(yoy=None, qoq=None):
    return TrendComparison("2026-06", "ORG_A", "OPEX_01", 1_000, 900, 100, yoy, None, None, None, qoq)


@pytest.mark.parametrize("diff", [2, -2, 3])
def test_영업일수_차이가_2일_이상이면_여러_달_합산을_추천한다(diff):
    got = recommended_baseline(trend(), cal(diff=diff))
    assert got == BaselineRecommendation(BaselineChoice.MULTI_MONTH_SUM, "CALENDAR_OR_HOLIDAY_SHIFT")


def test_영업일수_차이가_1일이면_캘린더_기준은_걸리지_않는다():
    assert recommended_baseline(trend(), cal(diff=1)).choice is BaselineChoice.PLAN


def test_명절이_다른_달로_이동했으면_영업일수_차이가_없어도_여러_달_합산을_추천한다():
    got = recommended_baseline(trend(), cal(diff=0, shift=True))
    assert (got.choice, got.reason_code) == (BaselineChoice.MULTI_MONTH_SUM, "CALENDAR_OR_HOLIDAY_SHIFT")


def test_명절이_들어있어도_전년과_같은_달이면_영업일수_차이가_없을_때_계획_대비를_추천한다():
    got = recommended_baseline(trend(), cal(diff=0, lunar=True, shift=False))
    assert got == BaselineRecommendation(BaselineChoice.PLAN, "STANDARD_PLAN_CONTROL")


def test_전년_당년_같은_달_명절인_2027_09는_여러_달_합산이_뜨지_않는다():
    meta = calendar_meta("2027-09")
    got = recommended_baseline(trend(), meta)
    assert meta.has_lunar_holiday is True and meta.business_days_diff == -1
    assert got.choice is BaselineChoice.PLAN


@pytest.mark.parametrize("year_month", ["2026-09", "2026-10"])
def test_추석이_2025_10에서_2026_09로_이동한_9월과_10월은_여러_달_합산을_추천한다(year_month):
    got = recommended_baseline(trend(), calendar_meta(year_month))
    assert got == BaselineRecommendation(BaselineChoice.MULTI_MONTH_SUM, "CALENDAR_OR_HOLIDAY_SHIFT")


def test_영업일수_차이가_작아도_전년에만_명절이_있던_달은_여러_달_합산을_추천한다():
    meta = calendar_meta("2025-02")
    got = recommended_baseline(trend(), meta)
    assert abs(meta.business_days_diff) < CALENDAR_SHIFT_DAYS and meta.has_lunar_holiday is False
    assert got.choice is BaselineChoice.MULTI_MONTH_SUM


@pytest.mark.parametrize("yoy, qoq", [("0.15", None), ("-0.20", None), (None, "0.15"), (None, "-0.15"), ("0.05", "0.30")])
def test_전년비_또는_전분기비가_15퍼센트_이상이면_전년_동월비를_추천한다(yoy, qoq):
    t = trend(Decimal(yoy) if yoy else None, Decimal(qoq) if qoq else None)
    got = recommended_baseline(t, cal())
    assert got == BaselineRecommendation(BaselineChoice.YOY, "STRONG_TREND_SHIFT")


@pytest.mark.parametrize("yoy, qoq", [("0.1499", None), (None, "-0.1499"), (None, None), ("0.10", "0.14")])
def test_추세가_15퍼센트_미만이거나_없으면_계획_대비를_추천한다(yoy, qoq):
    t = trend(Decimal(yoy) if yoy else None, Decimal(qoq) if qoq else None)
    got = recommended_baseline(t, cal())
    assert got == BaselineRecommendation(BaselineChoice.PLAN, "STANDARD_PLAN_CONTROL")


def test_캘린더_기준이_추세_기준보다_먼저다():
    got = recommended_baseline(trend(yoy=Decimal("0.90")), cal(diff=2))
    assert got.choice is BaselineChoice.MULTI_MONTH_SUM


def test_합성_데이터_2026_10은_영업일수_차이가_2일이라_모든_항목이_여러_달_합산이다():
    rows = LocalJsonSource().monthly_pnl()
    meta = calendar_meta("2026-10")
    picked = {recommended_baseline(trend_comparison(rows, r.org_id, r.account_code, "2026-10"), meta).choice
              for r in rows if r.year_month == "2026-10"}
    assert picked == {BaselineChoice.MULTI_MONTH_SUM}
