"""P1 갭 상위 N개·기여도·추세·캘린더·3단 손익 (담당 A). 계산은 전부 파이썬이다(LLM 없음).

- 금액은 천원 정수, 비중·증감률은 Decimal.
- 갭 축은 연초 계획 대비(PLAN_VS_CURRENT): `base_amount`는 계획, `curr_amount`는 현재 값이다.
- 갭 행 판정: 임계를 주지 않으면 갭이 0이 아닌 행, 주면 금액 또는 증감률이 임계를 *초과*(>)하는 행(갭 정의서 GD-20).
- 비중 반올림은 소수 첫째 자리(%)이고, 합이 정확히 100.0이 아닐 수 있다.
"""
from __future__ import annotations

import calendar
import datetime as dt
from collections import defaultdict
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Iterable, Sequence

import holidays

from contracts import MonthlyPnl, SheetType, gap_rate_of

PCT_QUANT = Decimal("0.1")


# ---------- 갭 행 선택 · 상위 N개 ----------
def _is_gap(row: MonthlyPnl, min_abs_amount: int | None, min_abs_rate: Decimal | None) -> bool:
    if min_abs_amount is None and min_abs_rate is None:
        return row.gap_amount != 0
    amount_hit = min_abs_amount is not None and abs(row.gap_amount) > min_abs_amount
    rate_hit = min_abs_rate is not None and row.gap_rate is not None and abs(row.gap_rate) > min_abs_rate
    return amount_hit or rate_hit


def _select_gaps(rows: Iterable[MonthlyPnl], year_month: str, sheet_type, min_abs_amount, min_abs_rate) -> list[MonthlyPnl]:
    wanted = SheetType(sheet_type) if sheet_type is not None else None
    return [
        r for r in rows
        if r.year_month == year_month
        and (wanted is None or r.sheet_type is wanted)
        and _is_gap(r, min_abs_amount, min_abs_rate)
    ]


def top_n_gaps(rows: Iterable[MonthlyPnl], year_month: str, n: int, *, sheet_type=None,
               min_abs_amount: int | None = None, min_abs_rate: Decimal | None = None) -> list[MonthlyPnl]:
    """갭 절댓값이 큰 순서로 상위 n개. 같으면 조직·계정 코드 순."""
    if n <= 0:
        raise ValueError("n은 1 이상이어야 합니다")
    picked = _select_gaps(rows, year_month, sheet_type, min_abs_amount, min_abs_rate)
    picked.sort(key=lambda r: (-abs(r.gap_amount), r.org_id, r.account_code))
    return picked[:n]


# ---------- 기여도 ----------
@dataclass(frozen=True)
class ShareRow:
    key: tuple[str, ...]
    count: int
    count_share_pct: Decimal
    amount: int            # 갭 절댓값의 합(천원)
    amount_share_pct: Decimal


@dataclass(frozen=True)
class Contribution:
    year_month: str
    total_count: int
    total_abs_amount: int
    by_org: tuple[ShareRow, ...]
    by_account: tuple[ShareRow, ...]
    by_org_account: tuple[ShareRow, ...]


def _pct(part: int, total: int) -> Decimal:
    return (Decimal(part) * 100 / Decimal(total)).quantize(PCT_QUANT, rounding=ROUND_HALF_UP)


def _shares(gaps: Sequence[MonthlyPnl], key_of, total_count: int, total_amount: int) -> tuple[ShareRow, ...]:
    counts: dict[tuple[str, ...], int] = defaultdict(int)
    amounts: dict[tuple[str, ...], int] = defaultdict(int)
    for r in gaps:
        k = key_of(r)
        counts[k] += 1
        amounts[k] += abs(r.gap_amount)
    rows = [ShareRow(k, counts[k], _pct(counts[k], total_count), amounts[k], _pct(amounts[k], total_amount)) for k in counts]
    return tuple(sorted(rows, key=lambda s: (-s.amount, s.key)))


def contribution(rows: Iterable[MonthlyPnl], year_month: str, *, sheet_type=None,
                 min_abs_amount: int | None = None, min_abs_rate: Decimal | None = None) -> Contribution:
    """조직·계정·조직×계정별 갭 기여도(건수 비중, 액수 비중). 액수는 부호가 상쇄되지 않게 절댓값 합이다."""
    gaps = _select_gaps(rows, year_month, sheet_type, min_abs_amount, min_abs_rate)
    total_count = len(gaps)
    total_amount = sum(abs(r.gap_amount) for r in gaps)
    if total_count == 0 or total_amount == 0:
        return Contribution(year_month, total_count, total_amount, (), (), ())
    return Contribution(
        year_month, total_count, total_amount,
        _shares(gaps, lambda r: (r.org_id,), total_count, total_amount),
        _shares(gaps, lambda r: (r.account_code,), total_count, total_amount),
        _shares(gaps, lambda r: (r.org_id, r.account_code), total_count, total_amount),
    )


# ---------- 전년 동월비 · 전분기비 ----------
@dataclass(frozen=True)
class TrendComparison:
    year_month: str
    org_id: str
    account_code: str
    amount: int | None
    prev_year_amount: int | None
    yoy_change: int | None
    yoy_rate: Decimal | None
    quarter_amount: int | None
    prev_quarter_amount: int | None
    qoq_change: int | None
    qoq_rate: Decimal | None


def shift_month(year_month: str, delta: int) -> str:
    year, month = int(year_month[:4]), int(year_month[5:])
    index = year * 12 + (month - 1) + delta
    return f"{index // 12}-{index % 12 + 1:02d}"


def _quarter_months(year_month: str) -> list[str]:
    month = int(year_month[5:])
    first = f"{year_month[:4]}-{((month - 1) // 3) * 3 + 1:02d}"
    return [shift_month(first, i) for i in range(3)]


def _sum_months(series: dict[str, int], months: list[str]) -> int | None:
    values = [series.get(m) for m in months]
    return None if any(v is None for v in values) else sum(values)


def _change(now: int | None, before: int | None) -> tuple[int | None, Decimal | None]:
    if now is None or before is None:
        return None, None
    change = now - before
    return change, gap_rate_of(before, change)


def trend_comparison(rows: Iterable[MonthlyPnl], org_id: str, account_code: str, year_month: str) -> TrendComparison:
    """같은 조직·계정의 현재 값(curr_amount)으로 전년 동월비와, 달력 분기 합 기준 전분기비를 계산한다."""
    series = {r.year_month: r.curr_amount for r in rows if r.org_id == org_id and r.account_code == account_code}
    amount = series.get(year_month)
    prev_year = series.get(shift_month(year_month, -12))
    quarter = _quarter_months(year_month)
    quarter_amount = _sum_months(series, quarter)
    prev_quarter_amount = _sum_months(series, [shift_month(m, -3) for m in quarter])
    yoy_change, yoy_rate = _change(amount, prev_year)
    qoq_change, qoq_rate = _change(quarter_amount, prev_quarter_amount)
    return TrendComparison(year_month, org_id, account_code, amount, prev_year, yoy_change, yoy_rate,
                           quarter_amount, prev_quarter_amount, qoq_change, qoq_rate)


# ---------- 경량 한국 캘린더 ----------
@dataclass(frozen=True)
class CalendarMeta:
    year_month: str
    business_days: int
    holiday_dates: tuple[dt.date, ...]
    prev_year_business_days: int
    business_days_diff: int


def _month_calendar(year_month: str) -> tuple[int, tuple[dt.date, ...]]:
    year, month = int(year_month[:4]), int(year_month[5:])
    kr = holidays.country_holidays("KR", years=[year])
    days = [dt.date(year, month, d) for d in range(1, calendar.monthrange(year, month)[1] + 1)]
    month_holidays = tuple(d for d in days if d in kr)
    business = sum(1 for d in days if d.weekday() < 5 and d not in kr)
    return business, month_holidays


def calendar_meta(year_month: str) -> CalendarMeta:
    """영업일수(평일 − 공휴일·대체공휴일)와 전년 동월 영업일수 차이."""
    business, month_holidays = _month_calendar(year_month)
    prev_business, _ = _month_calendar(shift_month(year_month, -12))
    return CalendarMeta(year_month, business, month_holidays, prev_business, business - prev_business)


# ---------- 3단 손익 갭 ----------
@dataclass(frozen=True)
class ThreeTierGap:
    year_month: str
    revenue_gap: int
    opex_gap: int
    operating_profit_gap: int


def three_tier_gap(rows: Iterable[MonthlyPnl], year_month: str) -> ThreeTierGap:
    """매출액 갭, 영업비용 갭, 영업이익 갭(= 매출 갭 − 영업비용 갭)."""
    month_rows = [r for r in rows if r.year_month == year_month]
    revenue = sum(r.gap_amount for r in month_rows if r.sheet_type is SheetType.REVENUE)
    opex = sum(r.gap_amount for r in month_rows if r.sheet_type is SheetType.OPEX)
    return ThreeTierGap(year_month, revenue, opex, revenue - opex)
