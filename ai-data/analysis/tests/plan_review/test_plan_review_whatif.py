"""4.16.3(CELL-192) P3 `plan_review` PR 3 What-if 시뮬레이터 단위 테스트 (오프라인·LLM 0회)."""
from __future__ import annotations

from decimal import Decimal

from pydantic import ValidationError
import pytest

from contracts import SheetType
from plan_review import (
    BasisType,
    NotEvaluatedReason,
    PlanDepartment,
    PlanReviewAccount,
    PlanWhatIfResult,
    RedFlagCode,
    WhatIfAction,
    WhatIfAdjustment,
    simulate_plan_whatif,
    validate_plan_baseline,
)

REV, OPEX = SheetType.REVENUE, SheetType.OPEX
FALLBACK_TAIL = (100, 110, 90, 120, 80, 100)
TWO_YEARS = FALLBACK_TAIL * 4  # 24개월, 전년 합계 1200
VAR_TWO_YEARS = (10, 11, 9, 12, 8, 10) * 4  # 전년 합계 120
ALL = tuple(range(1, 13))


def _history(values, end="2025-12"):
    last = int(end[:4]) * 12 + int(end[5:]) - 1
    first = last - len(values) + 1
    return tuple((f"{(first + i) // 12}-{(first + i) % 12 + 1:02d}", v) for i, v in enumerate(values))


def _account(code, plan, sheet=REV, history=TWO_YEARS, **extra):
    return PlanReviewAccount(
        account_code=code,
        account_name=f"계정{code}",
        sheet_type=sheet,
        history=_history(history),
        plan_monthly=tuple(plan),
        **extra,
    )


def _dept(dept_id, *accounts):
    return PlanDepartment(department_id=dept_id, accounts=accounts)


def _adj(action, sheet=REV, value=None, months=ALL, department_id="D1", account_code=None, **extra):
    return WhatIfAdjustment(
        adjustment_id="ADJ-01",
        department_id=department_id,
        sheet_type=sheet,
        account_code=account_code,
        months=months,
        action=action,
        value=value,
        **extra,
    )


def _plan(result: PlanWhatIfResult, account_code, department_id="D1"):
    hits = [a for a in result.accounts if a.account_code == account_code and a.department_id == department_id]
    assert len(hits) == 1
    return hits[0].simulated_plan


# ---------------------------------------------------------------------------
# 조정 레버
# ---------------------------------------------------------------------------
def test_PCT는_범위_월만_비율로_조정하고_반올림_위로_처리한다():
    result = simulate_plan_whatif([_dept("D1", _account("R1", [100] * 12))], [_adj(WhatIfAction.PCT, value=Decimal("-1.5"), months=(1, 2))])
    assert _plan(result, "R1") == (99, 99) + (100,) * 10  # 98.5 → 99(반올림 위로, 짝수 반올림이면 98)


def test_AMOUNT는_대상_셀에_계획_비례로_나누고_합계를_정확히_맞춘다():
    dept = _dept("D1", _account("R1", [100] * 12), _account("R2", [200] * 12))
    result = simulate_plan_whatif([dept], [_adj(WhatIfAction.AMOUNT, value=Decimal(1000), months=(1,))])
    assert (_plan(result, "R1")[0], _plan(result, "R2")[0]) == (433, 867)  # 333.33 / 666.67 → 큰 나머지에 1


def test_AMOUNT_음수도_합계를_정확히_맞춘다():
    result = simulate_plan_whatif([_dept("D1", _account("R1", [100] * 12))], [_adj(WhatIfAction.AMOUNT, value=Decimal(-100), months=(1, 2, 3))])
    assert _plan(result, "R1")[:3] == (66, 67, 67)  # −34·−33·−33, 같은 나머지는 앞 월부터
    assert sum(_plan(result, "R1")) == 1100


def test_AMOUNT는_음수_계획_셀의_가중치를_0으로_처리하고_양수_셀에만_배분한다():
    plan = [-100, 200] + [100] * 10
    result = simulate_plan_whatif([_dept("D1", _account("R1", plan))], [_adj(WhatIfAction.AMOUNT, value=Decimal(30), months=(1, 2))])
    assert _plan(result, "R1")[:2] == (-100, 230)


def test_SNAP_BAU는_범위_월을_Baseline_예측값으로_바꾼다():
    account = _account("R1", [80] * 12, history=FALLBACK_TAIL)
    result = simulate_plan_whatif([_dept("D1", account)], [_adj(WhatIfAction.SNAP_BAU, months=(10, 11, 12))])
    baseline = validate_plan_baseline(account.history, account.plan_monthly)
    assert _plan(result, "R1") == (80,) * 9 + tuple(m.baseline for m in baseline.months[9:])


def test_SNAP_BAU는_이력_6개월_미만이면_건너뛰고_사유를_남긴다():
    result = simulate_plan_whatif([_dept("D1", _account("R1", [80] * 12, history=(100,) * 5))], [_adj(WhatIfAction.SNAP_BAU)])
    assert _plan(result, "R1") == (80,) * 12
    assert [(s.account_code, s.reason) for s in result.skipped] == [("R1", NotEvaluatedReason.INSUFFICIENT_HISTORY_6M)]


def test_STRIP_ONEOFF는_전년_일회성을_범위_월에서_차감한다():
    account = _account("O1", [100] * 12, sheet=OPEX, prior_year_one_off_amount=120)
    result = simulate_plan_whatif([_dept("D1", account)], [_adj(WhatIfAction.STRIP_ONEOFF, sheet=OPEX)])
    assert _plan(result, "O1") == (90,) * 12


def test_STRIP_ONEOFF는_일회성이_없으면_MISSING_INPUT으로_건너뛴다():
    result = simulate_plan_whatif([_dept("D1", _account("O1", [100] * 12, sheet=OPEX))], [_adj(WhatIfAction.STRIP_ONEOFF, sheet=OPEX)])
    assert _plan(result, "O1") == (100,) * 12
    assert result.skipped[0].reason is NotEvaluatedReason.MISSING_INPUT


def test_STRIP_ONEOFF는_비평탄_계획에_월별_계획_비례로_차감한다():
    plan = [100, 300] + [100] * 10
    account = _account("O1", plan, sheet=OPEX, prior_year_one_off_amount=40)
    result = simulate_plan_whatif([_dept("D1", account)], [_adj(WhatIfAction.STRIP_ONEOFF, sheet=OPEX, months=(1, 2))])
    assert _plan(result, "O1")[:2] == (90, 270)  # 1:3 비례(−10·−30, 균등이면 80·280)


def test_SMOOTH_HOCKEY_STICK은_범위_합계를_유지하고_전년_월별_비중으로_재배분한다():
    account = _account("R1", (50,) * 9 + (250,) * 3)
    whole = simulate_plan_whatif([_dept("D1", account)], [_adj(WhatIfAction.SMOOTH_HOCKEY_STICK)])
    assert _plan(whole, "R1") == TWO_YEARS[-12:]
    q4 = simulate_plan_whatif([_dept("D1", account)], [_adj(WhatIfAction.SMOOTH_HOCKEY_STICK, months=(10, 11, 12))])
    assert _plan(q4, "R1") == (50,) * 9 + (300, 200, 250)


def test_SMOOTH_HOCKEY_STICK은_이력_12개월_미만이면_건너뛴다():
    result = simulate_plan_whatif([_dept("D1", _account("R1", [100] * 12, history=FALLBACK_TAIL))], [_adj(WhatIfAction.SMOOTH_HOCKEY_STICK)])
    assert result.skipped[0].reason is NotEvaluatedReason.INSUFFICIENT_HISTORY_12M


def test_SMOOTH_HOCKEY_STICK은_대상_월_전년_가중치_합이_0_이하면_NON_POSITIVE_DENOMINATOR로_건너뛴다():
    history = (100,) * 9 + (0, -10, 0)
    plan = [50] * 9 + [100, 200, 300]
    result = simulate_plan_whatif(
        [_dept("D1", _account("R1", plan, history=history))],
        [_adj(WhatIfAction.SMOOTH_HOCKEY_STICK, months=(10, 11, 12))],
    )
    assert _plan(result, "R1") == tuple(plan)
    assert [(s.account_code, s.reason) for s in result.skipped] == [("R1", NotEvaluatedReason.NON_POSITIVE_DENOMINATOR)]


def test_매출_조정에_변동비_연동을_켜면_전년_변동비율만큼_변동비_계정이_따라간다():
    dept = _dept(
        "D1",
        _account("R1", [100] * 12),
        _account("V1", [10] * 12, sheet=OPEX, history=VAR_TWO_YEARS, is_variable_cost=True),
        _account("F1", [10] * 12, sheet=OPEX, history=VAR_TWO_YEARS),
    )
    result = simulate_plan_whatif([dept], [_adj(WhatIfAction.PCT, value=Decimal(10), auto_var_opex_link=True)])
    assert _plan(result, "R1") == (110,) * 12
    assert _plan(result, "V1") == (11,) * 12  # 매출 +10 × 변동비율 0.1
    assert _plan(result, "F1") == (10,) * 12


def test_변동비_연동은_이력이_12개월_미만이면_INSUFFICIENT_HISTORY_12M으로_건너뛴다():
    dept = _dept(
        "D1",
        _account("R1", [100] * 12),
        _account("V1", [10] * 12, sheet=OPEX, history=FALLBACK_TAIL, is_variable_cost=True),
    )
    result = simulate_plan_whatif([dept], [_adj(WhatIfAction.PCT, value=Decimal(10), auto_var_opex_link=True)])
    assert _plan(result, "R1") == (110,) * 12
    assert _plan(result, "V1") == (10,) * 12
    assert [(s.account_code, s.reason) for s in result.skipped] == [(None, NotEvaluatedReason.INSUFFICIENT_HISTORY_12M)]


def test_변동비_연동은_전전년이_아닌_직전_12개월_이력으로_변동비율을_계산한다():
    # 전전년(앞 12개월) 변동비율 50%, 직전년(뒤 12개월) 변동비율 10%
    dept = _dept(
        "D1",
        _account("R1", [100] * 12, history=(100,) * 24),
        _account("V1", [10] * 12, sheet=OPEX, history=(50,) * 12 + (10,) * 12, is_variable_cost=True),
    )
    result = simulate_plan_whatif([dept], [_adj(WhatIfAction.PCT, value=Decimal(10), auto_var_opex_link=True)])
    assert _plan(result, "V1") == (11,) * 12  # 직전년 10% → +1/월 (전전년 50%면 +5/월)


def test_변동비_계정이_없으면_연동을_건너뛰고_매출만_조정한다():
    dept = _dept("D1", _account("R1", [100] * 12), _account("F1", [10] * 12, sheet=OPEX, history=VAR_TWO_YEARS))
    result = simulate_plan_whatif([dept], [_adj(WhatIfAction.PCT, value=Decimal(10), auto_var_opex_link=True)])
    assert _plan(result, "R1") == (110,) * 12
    assert [(s.account_code, s.reason) for s in result.skipped] == [(None, NotEvaluatedReason.MISSING_INPUT)]


# ---------------------------------------------------------------------------
# 대상 범위 · 순서
# ---------------------------------------------------------------------------
def test_부서를_지정하지_않으면_전사_같은_시트의_계정을_모두_조정한다():
    departments = [_dept("D1", _account("R1", [100] * 12)), _dept("D2", _account("R1", [200] * 12))]
    result = simulate_plan_whatif(departments, [_adj(WhatIfAction.PCT, value=Decimal(10), department_id=None)])
    assert _plan(result, "R1", "D1") == (110,) * 12 and _plan(result, "R1", "D2") == (220,) * 12


def test_계정을_지정하면_그_계정만_조정한다():
    dept = _dept("D1", _account("R1", [100] * 12), _account("R2", [100] * 12))
    result = simulate_plan_whatif([dept], [_adj(WhatIfAction.PCT, value=Decimal(10), account_code="R2")])
    assert _plan(result, "R1") == (100,) * 12 and _plan(result, "R2") == (110,) * 12


def test_조정은_입력_순서대로_누적_적용된다():
    adjustments = [_adj(WhatIfAction.PCT, value=Decimal(10)), _adj(WhatIfAction.AMOUNT, value=Decimal(-120))]
    result = simulate_plan_whatif([_dept("D1", _account("R1", [100] * 12))], adjustments)
    assert _plan(result, "R1") == (100,) * 12


@pytest.mark.parametrize("kwargs", [{"department_id": "NOPE"}, {"account_code": "NOPE"}, {"sheet": OPEX}])
def test_대상_계정이_없으면_ValueError다(kwargs):
    with pytest.raises(ValueError, match="대상"):
        simulate_plan_whatif([_dept("D1", _account("R1", [100] * 12))], [_adj(WhatIfAction.PCT, value=Decimal(10), **kwargs)])


def test_부서_ID가_중복되면_ValueError다():
    with pytest.raises(ValueError, match="중복"):
        simulate_plan_whatif([_dept("D1", _account("R1", [100] * 12)), _dept("D1", _account("R2", [100] * 12))], [])


@pytest.mark.parametrize(
    "kwargs",
    [
        {"action": WhatIfAction.PCT},  # 값 없음
        {"action": WhatIfAction.PCT, "value": Decimal(-100)},  # 0 이하로 만드는 비율
        {"action": WhatIfAction.AMOUNT, "value": Decimal("1.5")},  # 천원 정수 아님
        {"action": WhatIfAction.SNAP_BAU, "value": Decimal(1)},  # 스냅에 값
        {"action": WhatIfAction.STRIP_ONEOFF},  # 매출에 일회성 차감
        {"action": WhatIfAction.PCT, "value": Decimal(1), "sheet": OPEX, "auto_var_opex_link": True},  # 비용에 연동
        {"action": WhatIfAction.PCT, "value": Decimal(1), "months": ()},
        {"action": WhatIfAction.PCT, "value": Decimal(1), "months": (1, 1)},
    ],
)
def test_잘못된_조정_조합은_ValidationError다(kwargs):
    action = kwargs.pop("action")
    with pytest.raises(ValidationError):
        _adj(action, **kwargs)


# ---------------------------------------------------------------------------
# 결과: 손익 합계 · 월별 영업이익 · Red Flags 해소
# ---------------------------------------------------------------------------
def test_부서와_전사_손익_합계와_영업이익률을_원안_조정안으로_낸다():
    dept = _dept("D1", _account("R1", [100] * 12), _account("O1", [60] * 12, sheet=OPEX))
    result = simulate_plan_whatif([dept], [_adj(WhatIfAction.PCT, value=Decimal(10))])
    totals = result.company
    assert (totals.original_revenue, totals.simulated_revenue, totals.revenue_delta) == (1200, 1320, 120)
    assert (totals.original_operating_profit, totals.simulated_operating_profit, totals.operating_profit_delta) == (480, 600, 120)
    assert (totals.original_opm, totals.simulated_opm) == (Decimal("0.4000"), Decimal("0.4545"))
    assert result.departments[0].totals == totals
    assert result.original_monthly_operating_profit == (40,) * 12
    assert result.simulated_monthly_operating_profit == (50,) * 12


def test_매출이_0_이하면_영업이익률은_None이다():
    result = simulate_plan_whatif([_dept("D1", _account("O1", [60] * 12, sheet=OPEX))], [])
    assert result.company.original_opm is None and result.company.simulated_opm is None


def test_영업이익률은_소수_다섯째_자리_5에서_HALF_UP으로_올림한다():
    # 연간 매출 20,000 / OpEx 19,999 → 영업이익 1 → 0.00005 → HALF_UP: 0.0001 (HALF_EVEN이면 0.0000)
    rev_plan = [1600] * 11 + [2400]
    opex_plan = [1600] * 11 + [2399]
    dept = _dept("D1", _account("R1", rev_plan), _account("O1", opex_plan, sheet=OPEX))
    result = simulate_plan_whatif([dept], [])
    assert result.company.original_opm == Decimal("0.0001")
    assert result.company.simulated_opm == Decimal("0.0001")


def test_조정으로_해소된_RF와_새로_생긴_RF를_부서별로_낸다():
    dept = _dept("D1", _account("R1", [92] * 12, history=FALLBACK_TAIL))  # RF-01 RED(연간 −8%)
    result = simulate_plan_whatif([dept], [_adj(WhatIfAction.SNAP_BAU)])
    impact = result.departments[0]
    assert [(f.code, f.account_code) for f in impact.resolved_flags] == [(RedFlagCode.RF_01_REVENUE_SANDBAGGING, "R1")]
    assert impact.introduced_flags == ()


def test_조정이_없으면_조정안이_원안과_같다():
    dept = _dept("D1", _account("R1", [92] * 12, history=FALLBACK_TAIL))
    result = simulate_plan_whatif([dept], [])
    assert _plan(result, "R1") == (92,) * 12 and result.departments[0].resolved_flags == ()


def _contains_float(node) -> bool:
    if isinstance(node, float):
        return True
    if isinstance(node, dict):
        return any(_contains_float(v) for v in [*node.keys(), *node.values()])
    if isinstance(node, (list, tuple, set, frozenset)):
        return any(_contains_float(v) for v in node)
    return False


def test_결과에_float가_없고_합성_데이터_표시가_있다():
    dept = _dept("D1", _account("R1", [100] * 12), _account("O1", [60] * 12, sheet=OPEX))
    result = simulate_plan_whatif([dept], [_adj(WhatIfAction.PCT, value=Decimal("-2.5"))])
    assert not _contains_float(result.model_dump())
    assert result.is_synthetic_data is True and result.synthetic_notice.strip()


def test_WhatIf는_부서_basis_types를_보존해_RF10을_원안과_조정안에_동일_전달한다(monkeypatch):
    seen: list[tuple[BasisType, ...]] = []
    from plan_review import whatif as whatif_mod

    orig = whatif_mod.evaluate_plan_red_flags

    def _spy(accounts, *, basis_types=()):
        seen.append(tuple(basis_types))
        return orig(accounts, basis_types=basis_types)

    monkeypatch.setattr(whatif_mod, "evaluate_plan_red_flags", _spy)
    dept = PlanDepartment(
        department_id="D1",
        accounts=(_account("R1", [100] * 12),),
        basis_types=(BasisType.ASSUMPTION_DEMAND,),
    )
    result = simulate_plan_whatif([dept], [_adj(WhatIfAction.PCT, value=Decimal(5))])
    assert seen == [(BasisType.ASSUMPTION_DEMAND,), (BasisType.ASSUMPTION_DEMAND,)]
    assert result.departments[0].resolved_flags == () and result.departments[0].introduced_flags == ()
    with pytest.raises(ValidationError):
        PlanDepartment(department_id="D1", accounts=(_account("R1", [100] * 12),), basis_types=("잘못된_라벨",))  # type: ignore[arg-type]
