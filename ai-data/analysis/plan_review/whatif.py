"""4.16.3(CELL-192) P3 계획 What-if 시뮬레이터 (PR 3, 100% Python · LLM 호출 0회).

04 문서 §3.1의 레버 4개(대상 범위·기간 범위·조정 방식·변동비 연동)만 둔다. 계획(Plan)만 조정하고
실적(Actual) 수정·PQ 분해·목표 미달 보완 계획은 다루지 않는다(`AGENTS.md` 3장). 금액은 천원 `int`,
비율은 `Decimal`만 쓰고, 배분은 큰 나머지 방식으로 합계를 정확히 맞춘다.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import ROUND_HALF_UP, Decimal

from contracts import SheetType
from plan_review.baseline import InsufficientHistoryError, validate_plan_baseline
from plan_review.red_flags import evaluate_plan_red_flags
from plan_review.schemas import (
    NotEvaluatedReason,
    PlanDepartment,
    PlanRedFlagResult,
    PlanReviewAccount,
    PlanWhatIfResult,
    RedFlagRef,
    WhatIfAccountPlan,
    WhatIfAction,
    WhatIfAdjustment,
    WhatIfDepartmentImpact,
    WhatIfSkip,
    WhatIfTotals,
)

OPM_QUANT = Decimal("0.0001")
FULL_YEAR_MONTHS = 12
REVENUE, OPEX = SheetType.REVENUE, SheetType.OPEX

_Key = tuple[str, str]  # (department_id, account_code)
_Plans = Mapping[_Key, tuple[int, ...]]
_Target = tuple[str, PlanReviewAccount]


def simulate_plan_whatif(
    departments: Sequence[PlanDepartment], adjustments: Sequence[WhatIfAdjustment]
) -> PlanWhatIfResult:
    """계획에 조정을 입력 순서대로 누적 적용하고 원안·조정안의 손익과 Red Flags 변화를 비교한다.

    적용하지 못한 조정(이력 부족·일회성 없음·변동비 계정 없음 등)은 예외 없이 `skipped`에 사유로 남긴다.
    변동비 연동은 부서별 전년 실적 기준 변동비율(변동비 계정 합계 / 매출 합계)을 매출 증감에 곱한다.

    Raises:
        ValueError: 부서 ID 중복, 조정 대상 계정 없음, 그리고 `evaluate_plan_red_flags`의 입력 오류
            (계정코드 중복·이력이 12월로 끝나지 않음·이력 월 결측 등).
    """
    ids = [d.department_id for d in departments]
    if len(set(ids)) != len(ids):
        raise ValueError("부서 ID가 중복되었습니다")
    plans: _Plans = {(d.department_id, a.account_code): a.plan_monthly for d in departments for a in d.accounts}
    skipped: list[WhatIfSkip] = []
    for adjustment in adjustments:
        plans, adjustment_skipped = _apply_adjustment(departments, plans, adjustment)
        skipped = [*skipped, *adjustment_skipped]
    simulated = tuple(_with_plans(d, plans) for d in departments)
    return PlanWhatIfResult(
        company=_totals(departments, simulated),
        departments=tuple(_impact(d, s) for d, s in zip(departments, simulated)),
        accounts=tuple(_account_plan(d, a, plans) for d in departments for a in d.accounts),
        original_monthly_operating_profit=_monthly_operating_profit(departments),
        simulated_monthly_operating_profit=_monthly_operating_profit(simulated),
        skipped=tuple(skipped),
    )


# ---------------------------------------------------------------------------
# 조정 적용
# ---------------------------------------------------------------------------
def _targets(departments: Sequence[PlanDepartment], adjustment: WhatIfAdjustment) -> list[_Target]:
    targets = [
        (d.department_id, a)
        for d in departments
        if adjustment.department_id in (None, d.department_id)
        for a in d.accounts
        if a.sheet_type is adjustment.sheet_type and adjustment.account_code in (None, a.account_code)
    ]
    if not targets:
        raise ValueError(f"조정 대상 계정이 없습니다: {adjustment.adjustment_id}")
    return targets


def _skip(adjustment: WhatIfAdjustment, department_id: str, account_code: str | None, reason) -> WhatIfSkip:
    return WhatIfSkip(
        adjustment_id=adjustment.adjustment_id, department_id=department_id, account_code=account_code, reason=reason
    )


def _apply_adjustment(
    departments: Sequence[PlanDepartment], plans: _Plans, adjustment: WhatIfAdjustment
) -> tuple[_Plans, list[WhatIfSkip]]:
    targets = _targets(departments, adjustment)
    skipped: list[WhatIfSkip] = []
    if adjustment.action is WhatIfAction.AMOUNT:
        updated = _amount(plans, targets, adjustment)
    else:
        updated = {}
        for department_id, account in targets:
            key = (department_id, account.account_code)
            plan, reason = _apply_account(adjustment, account, plans[key])
            updated = {**updated, key: plan}
            if reason:
                skipped = [*skipped, _skip(adjustment, department_id, account.account_code, reason)]
    after = {**plans, **updated}
    if not adjustment.auto_var_opex_link:
        return after, skipped
    linked, link_skipped = _link_variable_opex(departments, plans, after, targets, adjustment)
    return {**after, **linked}, skipped + link_skipped


def _apply_account(
    adjustment: WhatIfAdjustment, account: PlanReviewAccount, plan: tuple[int, ...]
) -> tuple[tuple[int, ...], NotEvaluatedReason | None]:
    months = adjustment.months
    if adjustment.action is WhatIfAction.PCT:
        factor = Decimal(1) + adjustment.value / Decimal(100)
        return tuple(_round(Decimal(v) * factor) if m in months else v for m, v in enumerate(plan, start=1)), None
    if adjustment.action is WhatIfAction.SNAP_BAU:
        return _snap_bau(account, plan, months)
    if adjustment.action is WhatIfAction.STRIP_ONEOFF:
        return _strip_one_off(account, plan, months)
    return _smooth(account, plan, months)


def _round(value: Decimal) -> int:
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _distribute(total: int, weights: Sequence[int]) -> list[int]:
    """total을 weights 비례로 나눈 정수 목록(합계 = total). 큰 나머지 우선, 같으면 앞 칸. 가중치 합 ≤ 0이면 균등."""
    clipped = [max(w, 0) for w in weights]
    if sum(clipped) <= 0:
        clipped = [1] * len(weights)
    amount, denominator = abs(total), Decimal(sum(clipped))
    raw = [Decimal(amount) * Decimal(w) / denominator for w in clipped]
    floors = [int(r) for r in raw]
    order = sorted(range(len(raw)), key=lambda i: (floors[i] - raw[i], i))
    bonus = set(order[: amount - sum(floors)])
    sign = -1 if total < 0 else 1
    return [sign * (f + (1 if i in bonus else 0)) for i, f in enumerate(floors)]


def _add(plan: tuple[int, ...], months: Sequence[int], deltas: Sequence[int]) -> tuple[int, ...]:
    by_month = dict(zip(months, deltas))
    return tuple(v + by_month.get(m, 0) for m, v in enumerate(plan, start=1))


def _amount(plans: _Plans, targets: list[_Target], adjustment: WhatIfAdjustment) -> dict[_Key, tuple[int, ...]]:
    keys = [(department_id, account.account_code) for department_id, account in targets]
    cells = [(key, m) for key in keys for m in adjustment.months]
    deltas = _distribute(int(adjustment.value), [plans[key][m - 1] for key, m in cells])
    per_key = {key: [d for (cell_key, _), d in zip(cells, deltas) if cell_key == key] for key in keys}
    return {key: _add(plans[key], adjustment.months, per_key[key]) for key in keys}


def _snap_bau(account: PlanReviewAccount, plan: tuple[int, ...], months: Sequence[int]):
    try:
        baseline = validate_plan_baseline(account.history, plan)
    except InsufficientHistoryError:
        return plan, NotEvaluatedReason.INSUFFICIENT_HISTORY_6M
    values = [m.baseline for m in baseline.months]
    return tuple(values[m - 1] if m in months else v for m, v in enumerate(plan, start=1)), None


def _strip_one_off(account: PlanReviewAccount, plan: tuple[int, ...], months: Sequence[int]):
    one_off = account.prior_year_one_off_amount
    if one_off == 0:
        return plan, NotEvaluatedReason.MISSING_INPUT
    return _add(plan, months, _distribute(-one_off, [plan[m - 1] for m in months])), None


def _smooth(account: PlanReviewAccount, plan: tuple[int, ...], months: Sequence[int]):
    history = [value for _, value in account.history]
    if len(history) < FULL_YEAR_MONTHS:
        return plan, NotEvaluatedReason.INSUFFICIENT_HISTORY_12M
    past = history[-FULL_YEAR_MONTHS:]
    weights = [past[m - 1] for m in months]
    if sum(max(w, 0) for w in weights) <= 0:
        return plan, NotEvaluatedReason.NON_POSITIVE_DENOMINATOR
    values = dict(zip(months, _distribute(sum(plan[m - 1] for m in months), weights)))
    return tuple(values.get(m, v) for m, v in enumerate(plan, start=1)), None


# ---------------------------------------------------------------------------
# 변동비 연동
# ---------------------------------------------------------------------------
def _prior_total(accounts: Sequence[PlanReviewAccount]) -> int:
    return sum(sum(value for _, value in a.history[-FULL_YEAR_MONTHS:]) for a in accounts)


def _variable_ratio(department: PlanDepartment) -> tuple[Decimal | None, NotEvaluatedReason | None]:
    revenue = [a for a in department.accounts if a.sheet_type is REVENUE]
    variable = [a for a in department.accounts if a.sheet_type is OPEX and a.is_variable_cost]
    if not variable:
        return None, NotEvaluatedReason.MISSING_INPUT
    if any(len(a.history) < FULL_YEAR_MONTHS for a in [*revenue, *variable]):
        return None, NotEvaluatedReason.INSUFFICIENT_HISTORY_12M
    revenue_total = _prior_total(revenue)
    if revenue_total <= 0:
        return None, NotEvaluatedReason.NON_POSITIVE_DENOMINATOR
    return Decimal(_prior_total(variable)) / Decimal(revenue_total), None


def _link_variable_opex(
    departments: Sequence[PlanDepartment], before: _Plans, after: _Plans, targets: list[_Target], adjustment
) -> tuple[dict[_Key, tuple[int, ...]], list[WhatIfSkip]]:
    target_departments = dict.fromkeys(department_id for department_id, _ in targets)
    linked: dict[_Key, tuple[int, ...]] = {}
    skipped: list[WhatIfSkip] = []
    for department in (d for d in departments if d.department_id in target_departments):
        ratio, reason = _variable_ratio(department)
        if reason:
            skipped = [*skipped, _skip(adjustment, department.department_id, None, reason)]
            continue
        linked = {**linked, **_link_department(department, before, after, ratio)}
    return linked, skipped


def _link_department(department: PlanDepartment, before: _Plans, after: _Plans, ratio: Decimal):
    """월별 매출 증감 × 변동비율을 변동비 계정들에 해당 월 계획 비례로 나눠 더한다."""
    dept = department.department_id
    revenue = [(dept, a.account_code) for a in department.accounts if a.sheet_type is REVENUE]
    variable = [(dept, a.account_code) for a in department.accounts if a.sheet_type is OPEX and a.is_variable_cost]
    deltas = {key: [0] * FULL_YEAR_MONTHS for key in variable}
    for m in range(FULL_YEAR_MONTHS):
        revenue_delta = sum(after[key][m] - before[key][m] for key in revenue)
        shares = _distribute(_round(Decimal(revenue_delta) * ratio), [after[key][m] for key in variable])
        for key, share in zip(variable, shares):
            deltas[key][m] = share
    return {key: _add(after[key], range(1, FULL_YEAR_MONTHS + 1), deltas[key]) for key in variable}


# ---------------------------------------------------------------------------
# 결과
# ---------------------------------------------------------------------------
def _with_plans(department: PlanDepartment, plans: _Plans) -> PlanDepartment:
    accounts = tuple(
        a.model_copy(update={"plan_monthly": plans[(department.department_id, a.account_code)]})
        for a in department.accounts
    )
    return department.model_copy(update={"accounts": accounts})


def _account_plan(department: PlanDepartment, account: PlanReviewAccount, plans: _Plans) -> WhatIfAccountPlan:
    return WhatIfAccountPlan(
        department_id=department.department_id,
        account_code=account.account_code,
        sheet_type=account.sheet_type,
        original_plan=account.plan_monthly,
        simulated_plan=plans[(department.department_id, account.account_code)],
    )


def _sums(departments: Sequence[PlanDepartment]) -> tuple[int, int]:
    accounts = [a for d in departments for a in d.accounts]
    revenue = sum(sum(a.plan_monthly) for a in accounts if a.sheet_type is REVENUE)
    return revenue, sum(sum(a.plan_monthly) for a in accounts if a.sheet_type is OPEX)


def _opm(operating_profit: int, revenue: int) -> Decimal | None:
    if revenue <= 0:
        return None
    return (Decimal(operating_profit) / Decimal(revenue)).quantize(OPM_QUANT, rounding=ROUND_HALF_UP)


def _totals(original: Sequence[PlanDepartment], simulated: Sequence[PlanDepartment]) -> WhatIfTotals:
    (r0, o0), (r1, o1) = _sums(original), _sums(simulated)
    return WhatIfTotals(
        original_revenue=r0,
        simulated_revenue=r1,
        revenue_delta=r1 - r0,
        original_opex=o0,
        simulated_opex=o1,
        opex_delta=o1 - o0,
        original_operating_profit=r0 - o0,
        simulated_operating_profit=r1 - o1,
        operating_profit_delta=(r1 - o1) - (r0 - o0),
        original_opm=_opm(r0 - o0, r0),
        simulated_opm=_opm(r1 - o1, r1),
    )


def _monthly_operating_profit(departments: Sequence[PlanDepartment]) -> tuple[int, ...]:
    accounts = [a for d in departments for a in d.accounts]
    sign = {REVENUE: 1, OPEX: -1}
    return tuple(sum(sign[a.sheet_type] * a.plan_monthly[m] for a in accounts) for m in range(FULL_YEAR_MONTHS))


def _flag_keys(result: PlanRedFlagResult) -> set[tuple]:
    return {(f.code, f.account_code) for f in result.findings}


def _refs(keys: set[tuple]) -> tuple[RedFlagRef, ...]:
    ordered = sorted(keys, key=lambda k: (k[0].value, k[1] or ""))
    return tuple(RedFlagRef(code=code, account_code=account_code) for code, account_code in ordered)


def _impact(original: PlanDepartment, simulated: PlanDepartment) -> WhatIfDepartmentImpact:
    before = _flag_keys(evaluate_plan_red_flags(original.accounts, basis_types=original.basis_types))
    after = _flag_keys(evaluate_plan_red_flags(simulated.accounts, basis_types=simulated.basis_types))
    return WhatIfDepartmentImpact(
        department_id=original.department_id,
        totals=_totals([original], [simulated]),
        resolved_flags=_refs(before - after),
        introduced_flags=_refs(after - before),
    )
