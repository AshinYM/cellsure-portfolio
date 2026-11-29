"""F8 결정론 계산: 12개월 창 · 계정 추이 · 정상화 경상 체력 · 계획 편향/계절 진단 · 차년도 캘린더."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from decimal import ROUND_HALF_UP, Decimal

from pydantic import TypeAdapter

from contracts import ImpactNature, MonthlyPnl, SheetType, YearMonth, gap_rate_of
from gap_ranker_contrib import CALENDAR_SHIFT_DAYS, calendar_meta, shift_month

from .models import (
    AccountBiasDiagnosis,
    AccountPlanActualTrend,
    AlertLevel,
    MonthlyPlanActualPoint,
    NextYearCalendarSummary,
)

MONTH_VALIDATOR = TypeAdapter(YearMonth)
WINDOW_MONTH_COUNT = 12

# FP&A 실무 정량 진단 임계치 (04_p3_plan_challenge_whatif.md 기준, Decimal 전용)
BIAS_MIN_MONTHS = 6
BIAS_SHARE_THRESHOLD = Decimal("0.75")
HOCKEY_AMBER_PP = Decimal("3.0")
HOCKEY_RED_PP = Decimal("5.0")
DEC_FLUSH_AMBER = Decimal("1.20")
DEC_FLUSH_RED = Decimal("1.30")
JAN_CLIFF_AMBER = Decimal("0.88")
JAN_CLIFF_RED = Decimal("0.82")
PP_QUANT = Decimal("0.1")
RATIO_QUANT = Decimal("0.01")
SHARE_QUANT = Decimal("0.0001")
Q4_MONTHS = (10, 11, 12)

NATURE_PRIORITY: tuple[ImpactNature, ...] = (
    ImpactNature.RECURRING,
    ImpactNature.TIMING,
    ImpactNature.ONE_OFF,
    ImpactNature.UNKNOWN,
)


def build_window_months(end_month: str) -> tuple[str, ...]:
    validated = MONTH_VALIDATOR.validate_python(end_month)
    return tuple(shift_month(validated, -offset) for offset in range(WINDOW_MONTH_COUNT - 1, -1, -1))


def build_next_year_calendar_summary(end_month: str) -> NextYearCalendarSummary:
    """기준 연도 대비 차년도 1~12월 영업일수 증감과 설·추석 이동 월을 계산한다."""
    base_year = int(end_month[:4])
    next_year = base_year + 1
    base_total = 0
    next_total = 0
    shifted: list[int] = []
    lunar_shifted: list[int] = []

    for month in range(1, 13):
        meta = calendar_meta(f"{next_year}-{month:02d}")
        base_total += meta.prev_year_business_days
        next_total += meta.business_days
        if abs(meta.business_days_diff) >= CALENDAR_SHIFT_DAYS:
            shifted.append(month)
        if meta.has_lunar_shift:
            lunar_shifted.append(month)

    diff = next_total - base_total
    shifted_text = ", ".join(f"{m}월" for m in shifted) if shifted else "없음"
    lunar_text = ", ".join(f"{m}월" for m in lunar_shifted) if lunar_shifted else "없음"
    note = (
        f"{next_year}년 연간 영업일수는 {base_year}년 대비 {diff:+d}일({next_total}일 vs {base_total}일)이며, "
        f"영업일수 변동이 큰 월({shifted_text})과 명절 월 이동({lunar_text})을 차년도 월별 배분에 선반영할 필요가 있습니다."
    )
    return NextYearCalendarSummary(
        base_year=base_year,
        next_year=next_year,
        base_year_business_days=base_total,
        next_year_business_days=next_total,
        annual_business_days_diff=diff,
        shifted_months=tuple(shifted),
        lunar_shift_months=tuple(lunar_shifted),
        summary_note=note,
    )


def index_pnl_by_cell(
    monthly_pnl: Sequence[MonthlyPnl],
    window_set: set[str],
) -> dict[tuple[str, str, str], MonthlyPnl]:
    return {
        (row.org_id, row.account_code, row.year_month): row
        for row in monthly_pnl
        if row.year_month in window_set
    }


def dominant_nature(counts: Mapping[ImpactNature, int]) -> ImpactNature:
    return max(NATURE_PRIORITY, key=lambda nature: (counts.get(nature, 0), -NATURE_PRIORITY.index(nature)))


def _alert(value: Decimal, red: Decimal, amber: Decimal, *, higher_is_worse: bool) -> AlertLevel:
    if higher_is_worse:
        return "RED" if value >= red else "AMBER" if value >= amber else "NONE"
    return "RED" if value <= red else "AMBER" if value <= amber else "NONE"


def _average(values: Sequence[int]) -> Decimal:
    return Decimal(sum(values)) / Decimal(len(values))


def _full_fiscal_year_rows(window_rows: Sequence[MonthlyPnl]) -> list[MonthlyPnl] | None:
    """12개월 창 안에 1~12월이 모두 있는 회계연도 행(월 순)을 돌려준다. 없으면 None."""
    by_year: dict[int, list[MonthlyPnl]] = defaultdict(list)
    for row in window_rows:
        by_year[row.fiscal_year].append(row)
    full_years = [fy for fy, rows in by_year.items() if {r.month for r in rows} == set(range(1, 13))]
    if not full_years:
        return None
    return sorted(by_year[max(full_years)], key=lambda r: r.month)


def _chronic_bias(sheet_type: SheetType, month_count: int, over_months: int, under_months: int):
    if month_count < BIAS_MIN_MONTHS:
        return "BALANCED", None
    if Decimal(over_months) / Decimal(month_count) >= BIAS_SHARE_THRESHOLD:
        return "CHRONIC_OVER_PLAN", "상습 비용 초과 패턴" if sheet_type is SheetType.OPEX else "보수적 매출 목표 편향"
    if Decimal(under_months) / Decimal(month_count) >= BIAS_SHARE_THRESHOLD:
        return "CHRONIC_UNDER_PLAN", "예산 패딩 또는 미집행 편향" if sheet_type is SheetType.OPEX else "상습 매출 목표 미달 패턴"
    return "BALANCED", None


def _hockey_stick(fy_rows: Sequence[MonthlyPnl] | None):
    """같은 회계연도 Q4 실적 비중 − Q4 계획 비중(%p)."""
    if fy_rows is None:
        return None, None, None, "NONE"
    total_curr = sum(r.curr_amount for r in fy_rows)
    total_base = sum(r.base_amount for r in fy_rows)
    if total_curr <= 0 or total_base <= 0:
        return None, None, None, "NONE"
    q4 = [r for r in fy_rows if r.month in Q4_MONTHS]
    actual = (Decimal(sum(r.curr_amount for r in q4)) / Decimal(total_curr)).quantize(SHARE_QUANT, rounding=ROUND_HALF_UP)
    plan = (Decimal(sum(r.base_amount for r in q4)) / Decimal(total_base)).quantize(SHARE_QUANT, rounding=ROUND_HALF_UP)
    delta = ((actual - plan) * Decimal(100)).quantize(PP_QUANT, rounding=ROUND_HALF_UP)
    return actual, plan, delta, _alert(delta, HOCKEY_RED_PP, HOCKEY_AMBER_PP, higher_is_worse=True)


def _dec_flush(sheet_type: SheetType, fy_rows: Sequence[MonthlyPnl] | None):
    """OPEX 전용: 같은 회계연도 12월 실적 / 1~11월 월평균."""
    if sheet_type is not SheetType.OPEX or fy_rows is None:
        return None, "NONE"
    jan_to_nov = _average([r.curr_amount for r in fy_rows if r.month != 12])
    if jan_to_nov <= 0:
        return None, "NONE"
    ratio = (Decimal(fy_rows[-1].curr_amount) / jan_to_nov).quantize(RATIO_QUANT, rounding=ROUND_HALF_UP)
    return ratio, _alert(ratio, DEC_FLUSH_RED, DEC_FLUSH_AMBER, higher_is_worse=True)


def _jan_cliff(window_rows: Sequence[MonthlyPnl], history_rows: Sequence[MonthlyPnl]):
    """창 안의 최근 1월 실적 / 직전 회계연도 10~12월 월평균 (직전 Q4는 창 밖이어도 전체 이력에서 찾는다)."""
    januaries = [r for r in window_rows if r.month == 1]
    if not januaries:
        return None, "NONE"
    jan = max(januaries, key=lambda r: r.fiscal_year)
    by_month = {r.year_month: r for r in history_rows}
    prior_q4 = [by_month.get(f"{jan.fiscal_year - 1}-{m:02d}") for m in Q4_MONTHS]
    if any(row is None for row in prior_q4):
        return None, "NONE"
    q4_avg = _average([row.curr_amount for row in prior_q4 if row is not None])
    if q4_avg <= 0:
        return None, "NONE"
    ratio = (Decimal(jan.curr_amount) / q4_avg).quantize(RATIO_QUANT, rounding=ROUND_HALF_UP)
    return ratio, _alert(ratio, JAN_CLIFF_RED, JAN_CLIFF_AMBER, higher_is_worse=False)


def diagnose_account_bias(
    window_rows: Sequence[MonthlyPnl],
    history_rows: Sequence[MonthlyPnl],
    *,
    over_months: int,
    under_months: int,
) -> AccountBiasDiagnosis:
    sheet_type = window_rows[0].sheet_type
    fy_rows = _full_fiscal_year_rows(window_rows)

    bias_pattern, bias_flag = _chronic_bias(sheet_type, len(window_rows), over_months, under_months)
    q4_actual, q4_plan, q4_delta, hockey = _hockey_stick(fy_rows)
    dec_ratio, dec_alert = _dec_flush(sheet_type, fy_rows)
    jan_ratio, jan_alert = _jan_cliff(window_rows, history_rows)

    flags = [bias_flag] if bias_flag else []
    flags += {"RED": ["연말 분기 쏠림 경고"], "AMBER": ["연말 분기 쏠림 경향"]}.get(hockey, [])
    flags += {"RED": ["연말 예산 집중 집행 경고"], "AMBER": ["연말 예산 집중 집행 경향"]}.get(dec_alert, [])
    flags += {"RED": ["연초 실적 급감 경고"], "AMBER": ["연초 실적 급감 경향"]}.get(jan_alert, [])

    return AccountBiasDiagnosis(
        bias_pattern=bias_pattern,
        q4_actual_share=q4_actual,
        q4_plan_share=q4_plan,
        q4_share_delta_pp=q4_delta,
        hockey_stick_alert=hockey,
        dec_flush_ratio=dec_ratio,
        dec_flush_alert=dec_alert,
        jan_cliff_ratio=jan_ratio,
        jan_cliff_alert=jan_alert,
        qualitative_flags=tuple(flags),
    )


def _compute_non_recurring_gaps(
    org_id: str,
    account_code: str,
    ordered_rows: Sequence[MonthlyPnl],
    month_natures_by_cell: Mapping[tuple[str, str, str], Counter[ImpactNature]],
) -> tuple[int, int]:
    """월별 대표 지속성이 ONE_OFF / TIMING인 월의 P&L 갭 합계를 이중 차감 없이 산출한다."""
    one_off_gap = 0
    timing_gap = 0
    for row in ordered_rows:
        counts = month_natures_by_cell.get((org_id, account_code, row.year_month))
        if not counts:
            continue
        dominant = dominant_nature(counts)
        if dominant is ImpactNature.ONE_OFF:
            one_off_gap += row.gap_amount
        elif dominant is ImpactNature.TIMING:
            timing_gap += row.gap_amount
    return one_off_gap, timing_gap


def build_account_trend(
    org_id: str,
    account_code: str,
    rows: Sequence[MonthlyPnl],
    month_natures_by_cell: Mapping[tuple[str, str, str], Counter[ImpactNature]] | None = None,
    history_rows: Sequence[MonthlyPnl] | None = None,
) -> AccountPlanActualTrend:
    """`rows`는 12개월 창 안의 행, `history_rows`는 1월 급감 진단용 전체 이력(없으면 `rows`)."""
    ordered = sorted(rows, key=lambda r: r.year_month)
    first = ordered[0]
    annual_base = sum(r.base_amount for r in ordered)
    annual_curr = sum(r.curr_amount for r in ordered)
    annual_gap = sum(r.gap_amount for r in ordered)
    over_months = sum(1 for r in ordered if r.gap_amount > 0)
    under_months = sum(1 for r in ordered if r.gap_amount < 0)

    one_off_gap, timing_gap = _compute_non_recurring_gaps(
        org_id, account_code, ordered, month_natures_by_cell or {},
    )
    normalized_curr = annual_curr - one_off_gap - timing_gap
    normalized_gap = normalized_curr - annual_base

    points = tuple(
        MonthlyPlanActualPoint(
            year_month=r.year_month,
            base_amount=r.base_amount,
            curr_amount=r.curr_amount,
            gap_amount=r.gap_amount,
            gap_rate=r.gap_rate,
        )
        for r in ordered
    )
    return AccountPlanActualTrend(
        org_id=org_id,
        org_name=first.org_name,
        account_code=account_code,
        account_name=first.account_name,
        sheet_type=first.sheet_type,
        month_count=len(ordered),
        annual_base_amount=annual_base,
        annual_curr_amount=annual_curr,
        annual_gap_amount=annual_gap,
        annual_gap_rate=gap_rate_of(annual_base, annual_gap),
        over_plan_months=over_months,
        under_plan_months=under_months,
        one_off_gap_amount=one_off_gap,
        timing_gap_amount=timing_gap,
        normalized_curr_amount=normalized_curr,
        normalized_gap_amount=normalized_gap,
        normalized_gap_rate=gap_rate_of(annual_base, normalized_gap),
        bias_diagnosis=diagnose_account_bias(
            ordered, history_rows or ordered, over_months=over_months, under_months=under_months,
        ),
        monthly_points=points,
    )
