"""P1 갭 상위 N개·기여도·추세·캘린더·3단 손익 (담당 A). 계산은 전부 파이썬이다(LLM 없음).

- 금액은 천원 정수, 비중·증감률은 Decimal.
- 갭 축은 연초 계획 대비(PLAN_VS_CURRENT): `base_amount`는 계획, `curr_amount`는 현재 값이다.
- 갭 행 판정: 임계를 주지 않으면 갭이 0이 아닌 행, 주면 금액 또는 증감률이 임계를 *초과*(>)하는 행(갭 정의서 GD-20).
- 비중 반올림은 소수 첫째 자리(%)이고, 합이 정확히 100.0이 아닐 수 있다.
- 억원은 리포트 표시와 답안지 대조에서만 쓴다(`to_eok`, `eok_matches`). 저장·계산은 천원 정수다.
- 추천 비교 기준(`recommended_baseline`)의 판정 조건은 11/25 담당 B 기준안이다. 명절은 당월 포함 여부(`has_lunar_holiday`)가
  아니라 전년 동월 대비 이동 여부(`has_lunar_shift`)로 판정한다(11/25 담당 B 확인).
"""
from __future__ import annotations

import calendar
import datetime as dt
from collections import defaultdict
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Iterable, Sequence

import holidays

from contracts import BaselineChoice, MonthlyPnl, SheetType, gap_rate_of

PCT_QUANT = Decimal("0.1")
KRW_THOUSAND_PER_EOK = 100_000                 # 1억원 = 100,000천원
EOK_QUANT = Decimal("0.01")                    # 억원 표시·대조는 소수 둘째 자리
EOK_TOLERANCE = Decimal("0.01")                # 답안지(억원) 대조 허용 오차 ±0.01억원(= ±1,000천원)
LUNAR_HOLIDAY_KEYWORDS = ("설날", "추석")       # `holidays` KR 이름에 들어 있는 말
CALENDAR_SHIFT_DAYS = 2                        # 영업일수 차이가 이 값 이상이면 캘린더 이동으로 본다
STRONG_TREND_RATE = Decimal("0.15")            # 전년 동월비·전분기비가 이 값 이상이면 강한 추세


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
    holiday_names: tuple[str, ...] = ()      # holiday_dates와 같은 순서의 휴일 이름
    has_lunar_holiday: bool = False          # 당월에 설날·추석(전날·다음날·대체 휴일 포함)이 있는가
    has_lunar_shift: bool = False            # 전년 동월과 당월의 설날·추석 포함 여부가 다른가(명절이 다른 달로 이동)


def _month_calendar(year_month: str) -> tuple[int, tuple[dt.date, ...], tuple[str, ...]]:
    year, month = int(year_month[:4]), int(year_month[5:])
    kr = holidays.country_holidays("KR", years=[year], language="ko")
    days = [dt.date(year, month, d) for d in range(1, calendar.monthrange(year, month)[1] + 1)]
    month_holidays = tuple(d for d in days if d in kr)
    names = tuple(kr.get(d) for d in month_holidays)
    business = sum(1 for d in days if d.weekday() < 5 and d not in kr)
    return business, month_holidays, names


def _has_lunar_holiday(names: Iterable[str]) -> bool:
    return any(keyword in name for name in names for keyword in LUNAR_HOLIDAY_KEYWORDS)


def calendar_meta(year_month: str) -> CalendarMeta:
    """영업일수(평일 − 공휴일·대체공휴일), 전년 동월 영업일수 차이, 휴일 이름, 설날·추석 포함 여부와 전년 대비 이동 여부."""
    business, month_holidays, names = _month_calendar(year_month)
    prev_business, _, prev_names = _month_calendar(shift_month(year_month, -12))
    lunar = _has_lunar_holiday(names)
    lunar_shift = lunar != _has_lunar_holiday(prev_names)
    return CalendarMeta(
        year_month, business, month_holidays, prev_business, business - prev_business, names, lunar, lunar_shift,
    )


# ---------- 3단 손익 갭 ----------
@dataclass(frozen=True)
class ThreeTierGap:
    """매출액·영업비용·영업이익의 갭과, 리포트 ① 표에 필요한 계획(base)·실적(curr)·증감률.

    기존 필드(앞 4개)는 그대로이고 뒤의 필드는 기본값이 있다. 증감률은 기준(계획)이 0이면 None이다.
    """

    year_month: str
    revenue_gap: int
    opex_gap: int
    operating_profit_gap: int
    revenue_base: int = 0
    revenue_curr: int = 0
    revenue_rate: Decimal | None = None
    opex_base: int = 0
    opex_curr: int = 0
    opex_rate: Decimal | None = None
    operating_profit_base: int = 0
    operating_profit_curr: int = 0
    operating_profit_rate: Decimal | None = None


def _tier_totals(month_rows: Sequence[MonthlyPnl], sheet_type: SheetType) -> tuple[int, int]:
    picked = [r for r in month_rows if r.sheet_type is sheet_type]
    return sum(r.base_amount for r in picked), sum(r.curr_amount for r in picked)


def three_tier_gap(rows: Iterable[MonthlyPnl], year_month: str) -> ThreeTierGap:
    """매출액·영업비용·영업이익의 계획·실적·갭·증감률. 영업이익 = 매출액 − 영업비용(계획·실적 각각)."""
    month_rows = [r for r in rows if r.year_month == year_month]
    revenue_base, revenue_curr = _tier_totals(month_rows, SheetType.REVENUE)
    opex_base, opex_curr = _tier_totals(month_rows, SheetType.OPEX)
    profit_base, profit_curr = revenue_base - opex_base, revenue_curr - opex_curr
    revenue_gap, opex_gap, profit_gap = revenue_curr - revenue_base, opex_curr - opex_base, profit_curr - profit_base
    return ThreeTierGap(
        year_month, revenue_gap, opex_gap, profit_gap,
        revenue_base, revenue_curr, gap_rate_of(revenue_base, revenue_gap),
        opex_base, opex_curr, gap_rate_of(opex_base, opex_gap),
        profit_base, profit_curr, gap_rate_of(profit_base, profit_gap),
    )


# ---------- 억원 변환·답안지 대조 (표시·대조 전용, 저장·계산에는 쓰지 않는다) ----------
def _require_krw_thousand(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"천원 정수만 받습니다: {value!r}")
    return value


def to_eok(krw_thousand: int) -> Decimal:
    """천원 정수를 억원으로 바꿔 소수 둘째 자리까지 반올림한다(반은 0에서 먼 쪽). 1억원 = 100,000천원."""
    amount = _require_krw_thousand(krw_thousand)
    return (Decimal(amount) / KRW_THOUSAND_PER_EOK).quantize(EOK_QUANT, rounding=ROUND_HALF_UP)


def _answer_to_decimal(answer: object) -> Decimal:
    if isinstance(answer, bool) or not isinstance(answer, (Decimal, str, int)):
        raise TypeError(f"답안지 억원 값은 Decimal·문자열·정수만 받습니다(실수형 금지): {answer!r}")
    try:
        value = Decimal(answer)
    except InvalidOperation as exc:
        raise ValueError(f"억원 숫자가 아닙니다: {answer!r}") from exc
    if not value.is_finite():
        raise ValueError(f"억원 숫자가 아닙니다: {answer!r}")
    return value


def eok_matches(krw_thousand: int, answer_eok: Decimal | str | int) -> bool:
    """천원 값을 억원으로 반올림한 값이 답안지(억원, 소수 둘째 자리로 반올림)와 ±0.01억원 안에서 맞는가."""
    expected = _answer_to_decimal(answer_eok).quantize(EOK_QUANT, rounding=ROUND_HALF_UP)
    return abs(to_eok(krw_thousand) - expected) <= EOK_TOLERANCE


# ---------- 추천 비교 기준 (담당 B 기준안, 11/25) ----------
@dataclass(frozen=True)
class BaselineRecommendation:
    choice: BaselineChoice
    reason_code: str


def _strong_trend(trend: TrendComparison) -> bool:
    return any(rate is not None and abs(rate) >= STRONG_TREND_RATE for rate in (trend.yoy_rate, trend.qoq_rate))


def recommended_baseline(trend: TrendComparison, calendar_info: CalendarMeta) -> BaselineRecommendation:
    """항목(조직×계정) 하나의 추천 비교 기준.

    1순위: 전년 동월과 영업일수 차이가 `CALENDAR_SHIFT_DAYS`(2일) 이상이거나 설날·추석이 다른 달로 이동(`has_lunar_shift`)했으면 여러 달 합산.
    2순위: 전년 동월비·전분기비 중 하나라도 절댓값이 `STRONG_TREND_RATE`(15%) 이상이면 전년 동월 대비. 3순위: 연초 계획 대비.
    당월에 명절이 있다는 사실만으로(`has_lunar_holiday`)는 1순위가 되지 않는다. 전년 동월도 같은 달에 명절이 있으면 이동이 아니다.
    """
    if abs(calendar_info.business_days_diff) >= CALENDAR_SHIFT_DAYS or calendar_info.has_lunar_shift:
        return BaselineRecommendation(BaselineChoice.MULTI_MONTH_SUM, "CALENDAR_OR_HOLIDAY_SHIFT")
    if _strong_trend(trend):
        return BaselineRecommendation(BaselineChoice.YOY, "STRONG_TREND_SHIFT")
    return BaselineRecommendation(BaselineChoice.PLAN, "STANDARD_PLAN_CONTROL")
