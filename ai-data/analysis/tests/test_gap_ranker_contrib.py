"""gap_ranker_contrib.py 시험. 계산은 전부 파이썬이고 LLM·네트워크는 쓰지 않는다."""
import datetime as dt
from decimal import Decimal

import pytest

from contracts import MonthlyPnl, gap_rate_of
from data_adapter import LocalJsonSource
from gap_ranker_contrib import (
    calendar_meta, contribution, three_tier_gap, top_n_gaps, trend_comparison,
)


def row(org="ORG_A", acct="OPEX_01", sheet="OPEX", ym="2026-10", base=1_000, curr=1_500):
    gap = curr - base
    return MonthlyPnl(
        fiscal_year=int(ym[:4]), month=int(ym[5:]), year_month=ym, version_kind="ACTUAL",
        org_id=org, org_name=org, sheet_type=sheet, account_code=acct, account_name=acct,
        base_amount=base, curr_amount=curr, gap_amount=gap, gap_rate=gap_rate_of(base, gap),
    )


# ---------- 상위 N개 ----------
def test_상위_N개는_갭_절댓값_큰_순서이고_0은_뺀다():
    rows = [row(acct="A", curr=1_100), row(acct="B", curr=700), row(acct="C", curr=1_200), row(acct="D", curr=1_000)]
    assert [r.account_code for r in top_n_gaps(rows, "2026-10", 2)] == ["B", "C"]


def test_절댓값이_같으면_조직_계정_순으로_정렬한다():
    rows = [row(org="ORG_B", acct="A", curr=1_100), row(org="ORG_A", acct="Z", curr=900), row(org="ORG_A", acct="B", curr=1_100)]
    got = [(r.org_id, r.account_code) for r in top_n_gaps(rows, "2026-10", 3)]
    assert got == [("ORG_A", "B"), ("ORG_A", "Z"), ("ORG_B", "A")]


def test_다른_달과_다른_시트는_제외한다():
    rows = [row(ym="2026-09", curr=9_000), row(sheet="REVENUE", acct="R", curr=2_000), row(acct="O", curr=1_100)]
    assert [r.account_code for r in top_n_gaps(rows, "2026-10", 5, sheet_type="OPEX")] == ["O"]


def test_N이_0_이하이면_오류():
    with pytest.raises(ValueError):
        top_n_gaps([row()], "2026-10", 0)


def test_임계는_초과일_때만_통과하고_금액_또는_증감률_중_하나면_된다():
    rows = [
        row(acct="EQ", base=1_000_000, curr=1_030_000),     # 금액 30,000 = 임계 → 제외, 증감률 3%
        row(acct="AMT", base=1_000_000, curr=1_030_001),    # 금액 초과
        row(acct="RATE", base=100, curr=108),               # 증감률 8% 초과(금액은 작음)
    ]
    got = {r.account_code for r in top_n_gaps(rows, "2026-10", 5, min_abs_amount=30_000, min_abs_rate=Decimal("0.07"))}
    assert got == {"AMT", "RATE"}


# ---------- 기여도 ----------
def test_기여도는_건수와_액수_비중을_따로_계산한다():
    rows = [row(org="A", acct="X", curr=1_300), row(org="A", acct="Y", curr=900), row(org="B", acct="X", curr=1_600)]
    c = contribution(rows, "2026-10")
    by_org = {s.key[0]: s for s in c.by_org}
    assert (by_org["A"].count, by_org["A"].count_share_pct) == (2, Decimal("66.7"))
    assert (by_org["A"].amount, by_org["A"].amount_share_pct) == (400, Decimal("40.0"))
    assert (by_org["B"].count, by_org["B"].amount_share_pct) == (1, Decimal("60.0"))
    by_acct = {s.key[0]: s for s in c.by_account}
    assert by_acct["X"].amount == 900 and by_acct["X"].amount_share_pct == Decimal("90.0")
    cell = {s.key: s for s in c.by_org_account}[("A", "X")]
    assert (cell.count, cell.amount, cell.amount_share_pct) == (1, 300, Decimal("30.0"))


def test_기여도_목록은_액수_비중_큰_순서다():
    rows = [row(org="A", acct="X", curr=1_100), row(org="B", acct="X", curr=1_900)]
    assert [s.key[0] for s in contribution(rows, "2026-10").by_org] == ["B", "A"]


def test_갭이_없으면_기여도는_빈_목록():
    c = contribution([row(curr=1_000)], "2026-10")
    assert c.by_org == () and c.by_account == () and c.by_org_account == ()


def test_갭_합계는_부호를_상쇄하지_않고_절댓값으로_센다():
    rows = [row(org="A", curr=1_500), row(org="B", acct="Y", curr=500)]
    assert contribution(rows, "2026-10").total_abs_amount == 1_000


# ---------- 추세 ----------
def monthly_series():
    rows = []
    for i in range(24):
        y, m = 2025 + i // 12, i % 12 + 1
        rows.append(row(ym=f"{y}-{m:02d}", base=1_000, curr=1_000 + 10 * i))
    return rows


def test_전년동월비와_전분기비를_계산한다():
    t = trend_comparison(monthly_series(), "ORG_A", "OPEX_01", "2026-06")
    assert (t.prev_year_amount, t.yoy_change, t.yoy_rate) == (1_050, 120, Decimal("0.1143"))
    assert (t.quarter_amount, t.prev_quarter_amount, t.qoq_change, t.qoq_rate) == (3_480, 3_390, 90, Decimal("0.0265"))


def test_비교할_과거_자료가_없으면_None():
    t = trend_comparison(monthly_series(), "ORG_A", "OPEX_01", "2025-03")
    assert t.prev_year_amount is None and t.yoy_change is None and t.yoy_rate is None
    assert t.prev_quarter_amount is None and t.qoq_change is None


def test_분기_석_달이_다_없으면_전분기비는_None():
    rows = [r for r in monthly_series() if r.year_month != "2026-02"]
    t = trend_comparison(rows, "ORG_A", "OPEX_01", "2026-06")
    assert t.prev_quarter_amount is None and t.qoq_rate is None
    assert t.yoy_change == 120  # 전년비는 영향 없음


# ---------- 캘린더 ----------
def test_영업일수는_평일에서_공휴일과_대체공휴일을_뺀다():
    m = calendar_meta("2026-10")
    assert m.business_days == 20                       # 평일 22 − 대체(10/5)·한글날(10/9)
    assert dt.date(2026, 10, 9) in m.holiday_dates
    assert m.prev_year_business_days == 18             # 2025-10: 추석 연휴·개천절·한글날
    assert m.business_days_diff == 2


def test_추석이_9월인_해는_9월_영업일이_줄어든다():
    m = calendar_meta("2026-09")
    assert m.business_days == 20 and m.prev_year_business_days == 22 and m.business_days_diff == -2


# ---------- 3단 손익 ----------
def test_3단_갭은_매출_영업비용_영업이익_순서로_파이썬이_계산한다():
    rows = [
        row(sheet="REVENUE", acct="R1", base=10_000, curr=9_000),   # 매출 −1,000
        row(sheet="OPEX", acct="O1", base=3_000, curr=3_500),       # 비용 +500
        row(sheet="OPEX", acct="O2", base=2_000, curr=1_900),       # 비용 −100
    ]
    t = three_tier_gap(rows, "2026-10")
    assert (t.revenue_gap, t.opex_gap, t.operating_profit_gap) == (-1_000, 400, -1_400)


# ---------- 합성 데이터 위에서 끝까지 ----------
def test_합성_데이터_2026_10_상위_3건과_3단_갭():
    rows = LocalJsonSource().monthly_pnl()
    top = top_n_gaps(rows, "2026-10", 3)
    assert [(r.org_id, r.account_code, r.gap_amount) for r in top] == [
        ("ORG_MKT", "OPEX_01", 500_000), ("ORG_SALES", "REV_01", -400_000), ("ORG_SALES", "OPEX_02", 210_000),
    ]
    tier = three_tier_gap(rows, "2026-10")
    assert tier.revenue_gap == -190_000
    assert tier.operating_profit_gap == tier.revenue_gap - tier.opex_gap
