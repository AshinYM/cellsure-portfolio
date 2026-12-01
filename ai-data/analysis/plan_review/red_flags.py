"""4.16.3(CELL-192) P3 차년도 계획 Red Flags RF-01~10 (PR 2 + RF-10 lite, 100% Python · LLM 호출 0회).

판정 단계는 04 문서 §1.2 2단(AMBER 발동, RED 격상)이고, 단일 임계만 있는 RF-02 YoY·04·05·08·09·10은 AMBER만 둔다.
F8과 공유하는 하키스틱·12월 털기·1월 절벽 임계는 `plan_thresholds`에서 읽고, 지표 계산은 이 모듈이 따로 한다
(`annual_plan/diagnostics.py`와 산식 정의만 맞추고 import하지 않는다). 비율은 `Decimal`, 금액은 천원 `int`만 쓴다.
"""
from __future__ import annotations

from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal
from typing import NamedTuple

from contracts import SheetType, gap_rate_of
from gap_ranker_contrib import CALENDAR_SHIFT_DAYS, calendar_meta
import plan_thresholds
from plan_review.baseline import InsufficientHistoryError, validate_plan_baseline
from plan_review.schemas import (
    AccountRedFlagResult,
    AlertStage,
    BasisType,
    NotEvaluatedReason,
    PlanBaselineResult,
    PlanRedFlagResult,
    PlanReviewAccount,
    RedFlagCode,
    RedFlagEvidence,
    RedFlagFinding,
    RedFlagMetric,
    RedFlagNotEvaluated,
)

# 04 §1.2 중 P3 전용 2단 임계(F8과 공유하지 않아 `plan_thresholds` 밖에 둔다)
ANNUAL_GAP_AMBER = Decimal("0.05")
ANNUAL_GAP_RED = Decimal("0.08")
BAND80_AMBER_MONTHS = 3
BAND95_RED_MONTHS = 2
# 04 §2.2 단일 임계(AMBER만, F8에도 대응 2단 임계 없음)
YOY_GAP_AMBER_PP = Decimal("3.0")
OPEX_H1_AMBER = Decimal("0.53")
REVENUE_H1_AMBER = Decimal("0.47")
VARCOST_REVENUE_YOY_AMBER = Decimal("-0.02")
VARCOST_ACCOUNT_YOY_AMBER = Decimal("0.03")
SHIFT_SAME_SHARE_PP = Decimal("0.1")  # RF-05: 이동 월 비중이 전년과 이보다 덜 다르면 "동일"

# 반올림 단위는 `annual_plan/diagnostics.py`와 같게 둔다(비중 0.0001, %p 0.1, 배율 0.01).
SHARE_QUANT = Decimal("0.0001")
PP_QUANT = Decimal("0.1")
RATIO_QUANT = Decimal("0.01")
Q4_MONTHS = (10, 11, 12)
H1_MONTHS = 6
FULL_YEAR_MONTHS = 12
JAN_CLIFF_PRIOR_MONTHS = 15  # 전년 1월 + 전전년 10~12월
PLAN_YEAR_LAST_HISTORY_MONTH = "12"

REVENUE, OPEX = SheetType.REVENUE, SheetType.OPEX
FACT_BASIS_TYPES: frozenset[BasisType] = frozenset(
    {BasisType.FACT_CONTRACT, BasisType.FACT_FIXED_COST, BasisType.FACT_CALENDAR}
)
_Eval = tuple[list[RedFlagEvidence], NotEvaluatedReason | None]
_NOTHING: _Eval = ([], None)


class _Department(NamedTuple):
    shift_months: tuple[int, ...]
    revenue_yoy: Decimal | None
    revenue_yoy_reason: NotEvaluatedReason | None  # revenue_yoy가 None인 이유


def evaluate_plan_red_flags(
    accounts: Sequence[PlanReviewAccount], *, basis_types: Sequence[BasisType] = ()
) -> PlanRedFlagResult:
    """한 부서의 계정별 계획을 Baseline·전년 실적과 비교해 Red Flags(RF-01~10)를 판정한다.

    accounts: 계정 1개 이상, 계정코드 중복 불가. 모든 계정의 이력은 같은 해 12월로 끝나야 한다(계획 = 다음 해 1~12월).
    basis_types: 부서 차년도 계획 근거 유형 라벨(04 §2.1 `BasisType` 7종, RF-10 lite 부서 단위).
        1건 이상이고 확정 사실(`FACT_*`)이 0건이면 `RF-10_NO_FACT_BASIS` AMBER, 미입력이면 `MISSING_INPUT` 미평가.
    PR 1 `validate_plan_baseline`은 종료 월 제약이 없고, 이 함수(RF 평가)만 12월 종료를 요구한다.
    이력은 실적과 전망(ESTIMATE)을 구분하지 않으므로, 연중 편성 때 호출부가 붙인 전망치는 "전년 실적"
    (RF-02 YoY·04·05·06·07·09, 계절성 예외 비율)에 그대로 섞인다.
    RF-06·07 계절성 예외: 전년 실적 비율을 계산할 수 없으면(RF-06 이력 12개월 미만 또는 전년 1~11월 평균 ≤ 0,
    RF-07 이력 15개월 미만 또는 전전년 10~12월 평균 ≤ 0) 예외 없이 계획 비율만으로 판정한다.

    Raises:
        ValueError: 계정 없음·계정코드 중복·이력이 12월로 끝나지 않음·계정 간 계획 연도 불일치,
            이력 월 형식·순서·결측·중복, 유효하지 않은 `basis_types`(데이터 오류는 삼키지 않는다).
            이력 6개월 미만(`InsufficientHistoryError`)은 예외로 전파하지 않고 해당 계정을 `INSUFFICIENT_HISTORY_6M` 미평가로 기록한다.
    """
    plan_year = _check_accounts(accounts)
    validated_bases = tuple(BasisType(b) for b in basis_types)
    department = _department(accounts, plan_year)
    evaluated = [_evaluate_account(account, department) for account in accounts]
    dept_findings, dept_skipped = _department_flags(accounts, department, validated_bases)
    results = tuple(result for result, _ in evaluated)
    findings = [f for result in results for f in result.findings] + dept_findings
    ordered = sorted(findings, key=lambda f: (f.level != "RED", f.code.value))  # 안정 정렬: 같은 키는 입력 순
    skipped = [s for _, account_skipped in evaluated for s in account_skipped] + dept_skipped
    return PlanRedFlagResult(accounts=results, findings=tuple(ordered), not_evaluated=tuple(skipped))


def _check_accounts(accounts: Sequence[PlanReviewAccount]) -> int:
    """입력 검증 후 계획 연도를 돌려준다."""
    if not accounts:
        raise ValueError("계정이 1개 이상 필요합니다")
    codes = [a.account_code for a in accounts]
    if len(set(codes)) != len(codes):
        raise ValueError("계정코드가 중복되었습니다")
    for account in accounts:
        if not account.history or account.history[-1][0][5:] != PLAN_YEAR_LAST_HISTORY_MONTH:
            raise ValueError(f"계획 연도(1~12월) 평가는 이력이 12월로 끝나야 합니다: {account.account_code}")
    years = {int(a.history[-1][0][:4]) + 1 for a in accounts}
    if len(years) != 1:
        raise ValueError(f"계정들의 계획 연도가 서로 다릅니다: {sorted(years)}")
    return years.pop()


def _prior_total(history: Sequence[int]) -> int:
    return sum(history[-FULL_YEAR_MONTHS:])


def _values(account: PlanReviewAccount) -> list[int]:
    return [value for _, value in account.history]


def _yoy(plan_total: int, prior_total: int) -> Decimal | None:
    """(계획 합계 − 전년 실적 합계) / 전년 실적 합계. 전년 합계가 0 이하면 None."""
    return None if prior_total <= 0 else gap_rate_of(prior_total, plan_total - prior_total)


def _department(accounts: Sequence[PlanReviewAccount], plan_year: int) -> _Department:
    shift = tuple(m for m in range(1, 13) if _is_calendar_shift(f"{plan_year}-{m:02d}"))
    revenue = [a for a in accounts if a.sheet_type is REVENUE]
    if not revenue:
        return _Department(shift, None, NotEvaluatedReason.NO_REVENUE_ACCOUNT)
    if any(len(a.history) < FULL_YEAR_MONTHS for a in revenue):
        return _Department(shift, None, NotEvaluatedReason.INSUFFICIENT_HISTORY_12M)
    plan_total = sum(sum(a.plan_monthly) for a in revenue)
    yoy = _yoy(plan_total, sum(_prior_total(_values(a)) for a in revenue))
    return _Department(shift, yoy, None if yoy is not None else NotEvaluatedReason.NON_POSITIVE_DENOMINATOR)


def _is_calendar_shift(year_month: str) -> bool:
    meta = calendar_meta(year_month)
    return abs(meta.business_days_diff) >= CALENDAR_SHIFT_DAYS or meta.has_lunar_shift


# ---------------------------------------------------------------------------
# 계정 단위
# ---------------------------------------------------------------------------
def _account_codes(account: PlanReviewAccount) -> tuple[RedFlagCode, ...]:
    if account.sheet_type is REVENUE:
        return (
            RedFlagCode.RF_01_REVENUE_SANDBAGGING,
            RedFlagCode.RF_03_HOCKEY_STICK,
            RedFlagCode.RF_05_CALENDAR_NOT_REFLECTED,
            RedFlagCode.RF_07_JAN_CLIFF_RESET,
        )
    base = (RedFlagCode.RF_02_OPEX_PADDING, RedFlagCode.RF_04_PY_ONEOFF_NOT_STRIPPED, RedFlagCode.RF_06_DEC_BUDGET_FLUSH)
    variable = (RedFlagCode.RF_05_CALENDAR_NOT_REFLECTED, RedFlagCode.RF_09_REVENUE_VARCOST_DIVERGENCE)
    return base + variable if account.is_variable_cost else base


def _evaluate_account(
    account: PlanReviewAccount, department: _Department
) -> tuple[AccountRedFlagResult, list[RedFlagNotEvaluated]]:
    try:
        baseline = validate_plan_baseline(account.history, account.plan_monthly)
    except InsufficientHistoryError:
        reason = NotEvaluatedReason.INSUFFICIENT_HISTORY_6M
        skipped = [_skip(code, account.account_code, reason) for code in _account_codes(account)]
        return _account_result(account, None, ()), skipped
    evals = _account_evals(account, baseline, department)
    findings = tuple(_finding(code, account.account_code, ev) for code, (ev, _) in evals if ev)
    skipped = [_skip(code, account.account_code, reason) for code, (_, reason) in evals if reason]
    return _account_result(account, baseline, findings), skipped


def _account_result(account, baseline, findings) -> AccountRedFlagResult:
    return AccountRedFlagResult(
        account_code=account.account_code, sheet_type=account.sheet_type, baseline=baseline, findings=findings
    )


def _account_evals(
    account: PlanReviewAccount, baseline: PlanBaselineResult, department: _Department
) -> list[tuple[RedFlagCode, _Eval]]:
    history, plan = _values(account), list(account.plan_monthly)
    if account.sheet_type is REVENUE:
        return [
            (RedFlagCode.RF_01_REVENUE_SANDBAGGING, _sandbagging(baseline, plan)),
            (RedFlagCode.RF_03_HOCKEY_STICK, _hockey(history, plan)),
            (RedFlagCode.RF_05_CALENDAR_NOT_REFLECTED, _calendar(account, history, plan, department)),
            (RedFlagCode.RF_07_JAN_CLIFF_RESET, _jan_cliff(history, plan)),
        ]
    return [
        (RedFlagCode.RF_02_OPEX_PADDING, _padding(baseline, history, plan, department)),
        (RedFlagCode.RF_04_PY_ONEOFF_NOT_STRIPPED, _one_off(account, history, plan)),
        (RedFlagCode.RF_05_CALENDAR_NOT_REFLECTED, _calendar(account, history, plan, department)),
        (RedFlagCode.RF_06_DEC_BUDGET_FLUSH, _dec_flush(history, plan)),
        (RedFlagCode.RF_09_REVENUE_VARCOST_DIVERGENCE, _varcost(account, history, plan, department)),
    ]


def _skip(code: RedFlagCode, account_code: str | None, reason: NotEvaluatedReason) -> RedFlagNotEvaluated:
    return RedFlagNotEvaluated(code=code, account_code=account_code, reason=reason)


def _finding(code: RedFlagCode, account_code: str | None, evidence: list[RedFlagEvidence]) -> RedFlagFinding:
    level: AlertStage = "RED" if any(e.level == "RED" for e in evidence) else "AMBER"
    return RedFlagFinding(code=code, account_code=account_code, level=level, evidence=tuple(evidence))


def _evidence(metric: RedFlagMetric, value: Decimal, level: str, months: tuple[int, ...] = ()) -> list[RedFlagEvidence]:
    return [] if level == "NONE" else [RedFlagEvidence(metric=metric, value=value, level=level, months=months)]


def _band(baseline: PlanBaselineResult, plan: list[int], *, below: bool) -> _Eval:
    """밴드 이탈 개월 수(엄격 부등호). 밴드가 퇴화(폭 0)했으면 평가하지 않는다."""
    if baseline.degenerate_band:
        return [], NotEvaluatedReason.DEGENERATE_BAND
    if below:
        n80 = sum(p < m.lo80 for m, p in zip(baseline.months, plan))
        n95 = sum(p < m.lo95 for m, p in zip(baseline.months, plan))
        metrics = (RedFlagMetric.BELOW_BAND80_MONTHS, RedFlagMetric.BELOW_BAND95_MONTHS)
    else:
        n80 = sum(p > m.hi80 for m, p in zip(baseline.months, plan))
        n95 = sum(p > m.hi95 for m, p in zip(baseline.months, plan))
        metrics = (RedFlagMetric.ABOVE_BAND80_MONTHS, RedFlagMetric.ABOVE_BAND95_MONTHS)
    return [
        *_evidence(metrics[0], Decimal(n80), "AMBER" if n80 >= BAND80_AMBER_MONTHS else "NONE"),
        *_evidence(metrics[1], Decimal(n95), "RED" if n95 >= BAND95_RED_MONTHS else "NONE"),
    ], None


def _annual(baseline: PlanBaselineResult, *, higher_is_worse: bool) -> list[RedFlagEvidence]:
    gap = baseline.gap_rate
    if gap is None:
        return []
    sign = Decimal(1) if higher_is_worse else Decimal(-1)
    level = plan_thresholds.alert_level(
        gap, sign * ANNUAL_GAP_RED, sign * ANNUAL_GAP_AMBER, higher_is_worse=higher_is_worse
    )
    return _evidence(RedFlagMetric.ANNUAL_GAP_RATE, gap, level)


def _sandbagging(baseline: PlanBaselineResult, plan: list[int]) -> _Eval:
    """RF-01: 연간 갭률 ≤ −5% / −8%, 또는 하단 이탈 80% ≥ 3개월 / 95% ≥ 2개월."""
    band, reason = _band(baseline, plan, below=True)
    return _annual(baseline, higher_is_worse=False) + band, reason


def _padding(baseline: PlanBaselineResult, history: list[int], plan: list[int], department: _Department) -> _Eval:
    """RF-02: §1.2(연간 ≥ +5% / +8%, 상단 이탈) + 비용 계정 YoY − 부서 매출 YoY ≥ +3%p(AMBER)."""
    band, band_reason = _band(baseline, plan, below=False)
    yoy, yoy_reason = _yoy_gap(history, plan, department)
    return _annual(baseline, higher_is_worse=True) + band + yoy, band_reason or yoy_reason


def _yoy_gap(history: list[int], plan: list[int], department: _Department) -> _Eval:
    if department.revenue_yoy is None:
        return _NOTHING  # 부서 단위 사유로 한 번만 기록한다
    if len(history) < FULL_YEAR_MONTHS:
        return [], NotEvaluatedReason.INSUFFICIENT_HISTORY_12M
    account_yoy = _yoy(sum(plan), _prior_total(history))
    if account_yoy is None:
        return [], NotEvaluatedReason.NON_POSITIVE_DENOMINATOR
    diff = ((account_yoy - department.revenue_yoy) * Decimal(100)).quantize(PP_QUANT, rounding=ROUND_HALF_UP)
    return _evidence(RedFlagMetric.YOY_GAP_PP, diff, "AMBER" if diff >= YOY_GAP_AMBER_PP else "NONE"), None


def _q4_share(values: list[int]) -> Decimal | None:
    """1~12월 값의 Q4(10~12월) 비중. 합계가 0 이하면 None."""
    total = sum(values)
    if total <= 0:
        return None
    q4 = sum(values[m - 1] for m in Q4_MONTHS)
    return (Decimal(q4) / Decimal(total)).quantize(SHARE_QUANT, rounding=ROUND_HALF_UP)


def _hockey(history: list[int], plan: list[int]) -> _Eval:
    """RF-03: 계획 Q4 비중 − 전년(이력 마지막 1~12월) Q4 비중(%p)."""
    if len(history) < FULL_YEAR_MONTHS:
        return [], NotEvaluatedReason.INSUFFICIENT_HISTORY_12M
    past, planned = _q4_share(history[-FULL_YEAR_MONTHS:]), _q4_share(plan)
    if past is None or planned is None:
        return [], NotEvaluatedReason.NON_POSITIVE_DENOMINATOR
    delta = ((planned - past) * Decimal(100)).quantize(PP_QUANT, rounding=ROUND_HALF_UP)
    level = plan_thresholds.alert_level(
        delta, plan_thresholds.HOCKEY_RED_PP, plan_thresholds.HOCKEY_AMBER_PP, higher_is_worse=True
    )
    return _evidence(RedFlagMetric.Q4_SHARE_DELTA_PP, delta, level), None


def _ratio(numerator: int, denominator_values: Sequence[int]) -> Decimal | None:
    """numerator / 평균(denominator_values), 0.01 반올림. 평균이 0 이하면 None."""
    average = Decimal(sum(denominator_values)) / Decimal(len(denominator_values))
    if average <= 0:
        return None
    return (Decimal(numerator) / average).quantize(RATIO_QUANT, rounding=ROUND_HALF_UP)


def _dec_flush(history: list[int], plan: list[int]) -> _Eval:
    """RF-06: 계획 12월 / 계획 1~11월 평균. 전년 실적 비율보다 클 때만 발동(D3 계절성 예외)."""
    planned = _ratio(plan[11], plan[:11])
    if planned is None:
        return [], NotEvaluatedReason.NON_POSITIVE_DENOMINATOR
    past = _ratio(history[-1], history[-12:-1]) if len(history) >= FULL_YEAR_MONTHS else None
    level = plan_thresholds.alert_level(
        planned, plan_thresholds.DEC_FLUSH_RED, plan_thresholds.DEC_FLUSH_AMBER, higher_is_worse=True
    )
    if past is not None and planned <= past:
        return _NOTHING
    return _evidence(RedFlagMetric.DEC_FLUSH_RATIO, planned, level), None


def _jan_cliff(history: list[int], plan: list[int]) -> _Eval:
    """RF-07: 계획 1월 / 직전 10~12월 실적 평균. 전년 1월 비율보다 낮을 때만 발동(D3 계절성 예외)."""
    planned = _ratio(plan[0], history[-3:])
    if planned is None:
        return [], NotEvaluatedReason.NON_POSITIVE_DENOMINATOR
    past = _ratio(history[-12], history[-15:-12]) if len(history) >= JAN_CLIFF_PRIOR_MONTHS else None
    level = plan_thresholds.alert_level(
        planned, plan_thresholds.JAN_CLIFF_RED, plan_thresholds.JAN_CLIFF_AMBER, higher_is_worse=False
    )
    if past is not None and planned >= past:
        return _NOTHING
    return _evidence(RedFlagMetric.JAN_CLIFF_RATIO, planned, level), None


def _one_off(account: PlanReviewAccount, history: list[int], plan: list[int]) -> _Eval:
    """RF-04: 전년 일회성이 있는데 계획 합계 ≥ 전년 실적 합계(일회성 전액 잔존)면 AMBER."""
    one_off = account.prior_year_one_off_amount
    if one_off == 0:
        return [], NotEvaluatedReason.MISSING_INPUT
    if len(history) < FULL_YEAR_MONTHS:
        return [], NotEvaluatedReason.INSUFFICIENT_HISTORY_12M
    prior = _prior_total(history)
    if sum(plan) < prior:
        return _NOTHING
    return [
        *_evidence(RedFlagMetric.PRIOR_YEAR_ONE_OFF_AMOUNT, Decimal(one_off), "AMBER"),
        *_evidence(RedFlagMetric.STRIPPED_BASE, Decimal(prior - one_off), "AMBER"),
    ], None


def _month_shares(values: list[int]) -> list[Decimal] | None:
    total = sum(values)
    if total <= 0:
        return None
    return [(Decimal(v) / Decimal(total)).quantize(SHARE_QUANT, rounding=ROUND_HALF_UP) for v in values]


def _calendar(account: PlanReviewAccount, history: list[int], plan: list[int], department: _Department) -> _Eval:
    """RF-05: 이동 월(영업일 ±2일·명절 이동)이 있는데 계획이 평탄하거나 이동 월 비중이 전년과 0.1%p 미만 차이.

    고정비 OpEx는 평탄 배분이 정상이라 제외한다(04 §2.2보다 범위를 좁힘, A·B 합의).
    """
    if account.sheet_type is OPEX and not account.is_variable_cost:
        return [], NotEvaluatedReason.FIXED_COST_EXCLUDED
    shift = department.shift_months
    if not shift:
        return _NOTHING
    planned = _month_shares(plan)
    if planned is None:
        return [], NotEvaluatedReason.NON_POSITIVE_DENOMINATOR
    if len(set(plan)) == 1:
        return _evidence(RedFlagMetric.FLAT_PLAN_SHIFT_MONTHS, Decimal(len(shift)), "AMBER", shift), None
    if len(history) < FULL_YEAR_MONTHS:
        return [], NotEvaluatedReason.INSUFFICIENT_HISTORY_12M
    past = _month_shares(history[-FULL_YEAR_MONTHS:])
    if past is None:
        return [], NotEvaluatedReason.NON_POSITIVE_DENOMINATOR
    same = tuple(m for m in shift if abs(planned[m - 1] - past[m - 1]) * Decimal(100) < SHIFT_SAME_SHARE_PP)
    return _evidence(RedFlagMetric.UNADJUSTED_SHIFT_MONTHS, Decimal(len(same)), "AMBER" if same else "NONE", same), None


def _varcost(account: PlanReviewAccount, history: list[int], plan: list[int], department: _Department) -> _Eval:
    """RF-09: 부서 매출 YoY ≤ −2%인데 변동비 계정 YoY ≥ +3%면 AMBER."""
    if not account.is_variable_cost or department.revenue_yoy is None:
        return _NOTHING  # 변동비가 아니면 대상 아님, 매출 YoY가 없으면 부서 단위 사유로 기록
    if len(history) < FULL_YEAR_MONTHS:
        return [], NotEvaluatedReason.INSUFFICIENT_HISTORY_12M
    account_yoy = _yoy(sum(plan), _prior_total(history))
    if account_yoy is None:
        return [], NotEvaluatedReason.NON_POSITIVE_DENOMINATOR
    if department.revenue_yoy > VARCOST_REVENUE_YOY_AMBER or account_yoy < VARCOST_ACCOUNT_YOY_AMBER:
        return _NOTHING
    return [
        *_evidence(RedFlagMetric.REVENUE_YOY, department.revenue_yoy, "AMBER"),
        *_evidence(RedFlagMetric.ACCOUNT_YOY, account_yoy, "AMBER"),
    ], None


# ---------------------------------------------------------------------------
# 부서 단위
# ---------------------------------------------------------------------------
def _department_flags(
    accounts: Sequence[PlanReviewAccount], department: _Department, basis_types: Sequence[BasisType]
) -> tuple[list[RedFlagFinding], list[RedFlagNotEvaluated]]:
    findings: list[RedFlagFinding] = []
    skipped: list[RedFlagNotEvaluated] = []
    if any(a.sheet_type is OPEX for a in accounts):
        # 비용 계정이 없으면 RF-02 YoY·08·09는 대상이 아니라 사유도 남기지 않는다
        reason = department.revenue_yoy_reason
        if reason:
            skipped.append(_skip(RedFlagCode.RF_02_OPEX_PADDING, None, reason))
        varcost_reason = _varcost_department_reason(accounts, reason)
        if varcost_reason:
            skipped.append(_skip(RedFlagCode.RF_09_REVENUE_VARCOST_DIVERGENCE, None, varcost_reason))
        evidence, frontload_reason = _frontload(accounts)
        if frontload_reason:
            skipped.append(_skip(RedFlagCode.RF_08_OPEX_FRONTLOADED, None, frontload_reason))
        if evidence:
            findings.append(_finding(RedFlagCode.RF_08_OPEX_FRONTLOADED, None, evidence))
    rf10_evidence, rf10_reason = _fact_basis(basis_types)
    if rf10_reason:
        skipped.append(_skip(RedFlagCode.RF_10_NO_FACT_BASIS, None, rf10_reason))
    if rf10_evidence:
        findings.append(_finding(RedFlagCode.RF_10_NO_FACT_BASIS, None, rf10_evidence))
    return findings, skipped


def _fact_basis(basis_types: Sequence[BasisType]) -> _Eval:
    """RF-10 lite: 부서 계획 근거 라벨이 1건 이상이고 확정 사실(FACT_*)이 0건이면 AMBER, 없으면 MISSING_INPUT."""
    if not basis_types:
        return [], NotEvaluatedReason.MISSING_INPUT
    if any(basis in FACT_BASIS_TYPES for basis in basis_types):
        return _NOTHING
    return [
        *_evidence(RedFlagMetric.FACT_BASIS_COUNT, Decimal(0), "AMBER"),
        *_evidence(RedFlagMetric.ASSUMPTION_BASIS_COUNT, Decimal(len(basis_types)), "AMBER"),
    ], None


def _varcost_department_reason(
    accounts: Sequence[PlanReviewAccount], revenue_reason: NotEvaluatedReason | None
) -> NotEvaluatedReason | None:
    if revenue_reason is NotEvaluatedReason.NO_REVENUE_ACCOUNT:
        return revenue_reason
    if not any(a.sheet_type is OPEX and a.is_variable_cost for a in accounts):
        return NotEvaluatedReason.MISSING_INPUT
    return revenue_reason


def _h1_share(accounts: Sequence[PlanReviewAccount], sheet_type: SheetType) -> Decimal | None:
    plans = [a.plan_monthly for a in accounts if a.sheet_type is sheet_type]
    total = sum(sum(p) for p in plans)
    if total <= 0:
        return None
    h1 = sum(sum(p[:H1_MONTHS]) for p in plans)
    return (Decimal(h1) / Decimal(total)).quantize(SHARE_QUANT, rounding=ROUND_HALF_UP)


def _frontload(accounts: Sequence[PlanReviewAccount]) -> _Eval:
    """RF-08: 부서 비용 H1 비중 ≥ 53%이면서 부서 매출 H1 비중 ≤ 47%면 AMBER."""
    if not any(a.sheet_type is REVENUE for a in accounts):
        return [], NotEvaluatedReason.NO_REVENUE_ACCOUNT
    opex, revenue = _h1_share(accounts, OPEX), _h1_share(accounts, REVENUE)
    if opex is None or revenue is None:
        return [], NotEvaluatedReason.NON_POSITIVE_DENOMINATOR
    if opex < OPEX_H1_AMBER or revenue > REVENUE_H1_AMBER:
        return _NOTHING
    return [
        *_evidence(RedFlagMetric.OPEX_H1_SHARE, opex, "AMBER"),
        *_evidence(RedFlagMetric.REVENUE_H1_SHARE, revenue, "AMBER"),
    ], None
