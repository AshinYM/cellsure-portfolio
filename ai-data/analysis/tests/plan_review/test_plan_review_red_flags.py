"""4.16.3(CELL-192) P3 `plan_review` PR 2 Red Flags 단위 테스트 (RF-01~09, 오프라인·LLM 0회)."""
from __future__ import annotations

from decimal import Decimal

from pydantic import ValidationError
import pytest

from contracts import SheetType
import plan_thresholds
from plan_review import (
    BasisType,
    NotEvaluatedReason,
    PlanRedFlagResult,
    PlanReviewAccount,
    RedFlagCode,
    RedFlagMetric,
    evaluate_plan_red_flags,
    validate_plan_baseline,
)

REV, OPEX = SheetType.REVENUE, SheetType.OPEX
FALLBACK_TAIL = (100, 110, 90, 120, 80, 100)  # 중앙값 100, MAD 10 → 80% [85,115], 95% [80,120]


def _history(values, end="2025-12"):
    year, month = int(end[:4]), int(end[5:])
    last = year * 12 + month - 1
    return tuple(
        (f"{(last - len(values) + 1 + i) // 12}-{(last - len(values) + 1 + i) % 12 + 1:02d}", v)
        for i, v in enumerate(values)
    )


def _account(plan, sheet=REV, history=FALLBACK_TAIL, code="A100", end="2025-12", **extra):
    return PlanReviewAccount(
        account_code=code,
        account_name=f"계정{code}",
        sheet_type=sheet,
        history=_history(history, end),
        plan_monthly=tuple(plan),
        **extra,
    )


def _skipped(result: PlanRedFlagResult, code: RedFlagCode, account_code="A100"):
    hits = [n.reason for n in result.not_evaluated if n.code is code and n.account_code == account_code]
    assert len(hits) <= 1
    return hits[0] if hits else None


def _finding(result: PlanRedFlagResult, code: RedFlagCode, account_code="A100"):
    hits = [f for f in result.findings if f.code is code and f.account_code == account_code]
    assert len(hits) <= 1
    return hits[0] if hits else None


def _evidence(finding, metric: RedFlagMetric):
    return {e.metric: e for e in finding.evidence}.get(metric)


# ---------------------------------------------------------------------------
# RF-01 매출 샌드배깅 · RF-02 비용 패딩 (연간 총액 이탈 ±5/±8%, 밴드 이탈 80%≥3 / 95%≥2개월)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("monthly,level", [(95, "AMBER"), (92, "RED"), (96, None)])
def test_RF01_매출_연간_총액이_기준선_대비_5_8퍼센트_이상_낮으면_발동한다(monthly, level):
    result = evaluate_plan_red_flags([_account([monthly] * 12)])
    finding = _finding(result, RedFlagCode.RF_01_REVENUE_SANDBAGGING)
    if level is None:
        assert finding is None
        return
    assert finding.level == level
    evidence = _evidence(finding, RedFlagMetric.ANNUAL_GAP_RATE)
    assert evidence.level == level and evidence.value == Decimal(monthly * 12 - 1200) / Decimal(1200)


@pytest.mark.parametrize(
    "plan,level,metric,count",
    [
        ((84, 84, 84) + (100,) * 9, "AMBER", RedFlagMetric.BELOW_BAND80_MONTHS, 3),
        ((79, 79) + (100,) * 10, "RED", RedFlagMetric.BELOW_BAND95_MONTHS, 2),
    ],
)
def test_RF01_밴드_하단_이탈_개월수로_발동한다(plan, level, metric, count):
    finding = _finding(evaluate_plan_red_flags([_account(plan)]), RedFlagCode.RF_01_REVENUE_SANDBAGGING)
    assert finding.level == level
    assert _evidence(finding, metric).value == Decimal(count)
    assert _evidence(finding, RedFlagMetric.ANNUAL_GAP_RATE) is None  # 연간 총액은 −5% 미만으로 덜 낮다


def test_RF01_밴드_하단_경계값과_2개월_이탈은_발동하지_않는다():
    plan = (85, 85, 85, 84, 84) + (110,) * 7  # 경계(85)는 비이탈, 84는 2개월뿐, 연간 −0.6%
    assert _finding(evaluate_plan_red_flags([_account(plan)]), RedFlagCode.RF_01_REVENUE_SANDBAGGING) is None


def test_RF01은_상단_이탈과_비용_계정에는_발동하지_않는다():
    up = evaluate_plan_red_flags([_account((116,) * 3 + (100,) * 9)])
    assert _finding(up, RedFlagCode.RF_01_REVENUE_SANDBAGGING) is None
    opex = evaluate_plan_red_flags([_account([92] * 12, sheet=OPEX)])
    assert _finding(opex, RedFlagCode.RF_01_REVENUE_SANDBAGGING) is None


@pytest.mark.parametrize("monthly,level", [(105, "AMBER"), (108, "RED"), (104, None)])
def test_RF02_비용_연간_총액이_기준선_대비_5_8퍼센트_이상_높으면_발동한다(monthly, level):
    finding = _finding(evaluate_plan_red_flags([_account([monthly] * 12, sheet=OPEX)]), RedFlagCode.RF_02_OPEX_PADDING)
    assert (finding.level if finding else None) == level


def test_RF02_밴드_상단_경계값과_2개월_이탈은_발동하지_않는다():
    plan = (115, 115, 115, 116, 116) + (90,) * 7  # 경계(115)는 비이탈, 116은 2개월뿐, 연간 +0.6%
    assert _finding(evaluate_plan_red_flags([_account(plan, sheet=OPEX)]), RedFlagCode.RF_02_OPEX_PADDING) is None


def test_RF02_밴드_상단_이탈_개월수로_발동하고_매출_계정에는_발동하지_않는다():
    plan = (116, 116, 116) + (100,) * 9
    finding = _finding(evaluate_plan_red_flags([_account(plan, sheet=OPEX)]), RedFlagCode.RF_02_OPEX_PADDING)
    assert finding.level == "AMBER" and _evidence(finding, RedFlagMetric.ABOVE_BAND80_MONTHS).value == 3
    assert _finding(evaluate_plan_red_flags([_account(plan)]), RedFlagCode.RF_02_OPEX_PADDING) is None


def test_밴드가_퇴화했으면_밴드_조건을_평가하지_않는다():
    result = evaluate_plan_red_flags([_account([50] * 12, sheet=OPEX, history=(0,) * 6)])
    assert result.accounts[0].baseline.degenerate_band is True
    assert result.findings == ()  # 갭률 None, 폭 0 밴드는 12개월 모두 상단 이탈로 보이지만 평가하지 않는다


# ---------------------------------------------------------------------------
# RF-03 하키스틱 (ΔQ4 비중 ≥ +3.0 / +5.0%p, `plan_thresholds`)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "jan_sep,q4,level,delta",
    [
        ((80,) * 9, (93, 93, 94), "AMBER", "3.0"),
        ((80,) * 8 + (70,), (97, 97, 96), "AMBER", "4.0"),
        ((80,) * 7 + (70, 70), (100, 100, 100), "RED", "5.0"),
        ((80,) * 8 + (81,), (93, 93, 93), None, None),
    ],
)
def test_RF03_계획_Q4_비중이_전년보다_높으면_발동한다(jan_sep, q4, level, delta):
    assert sum(jan_sep) + sum(q4) == 1000  # 과거 Q4 비중 25% 대비 Δ%p를 정확히 맞추기 위한 전제
    result = evaluate_plan_red_flags([_account(jan_sep + q4, history=(100,) * 12)])
    finding = _finding(result, RedFlagCode.RF_03_HOCKEY_STICK)
    if level is None:
        assert finding is None
        return
    assert finding.level == level
    assert _evidence(finding, RedFlagMetric.Q4_SHARE_DELTA_PP).value == Decimal(delta)


def test_RF03은_이력이_12개월_미만이거나_비용_계정이면_평가하지_않는다():
    plan = (50,) * 9 + (200,) * 3
    assert _finding(evaluate_plan_red_flags([_account(plan, history=(100,) * 11)]), RedFlagCode.RF_03_HOCKEY_STICK) is None
    opex = evaluate_plan_red_flags([_account(plan, sheet=OPEX, history=(100,) * 12)])
    assert _finding(opex, RedFlagCode.RF_03_HOCKEY_STICK) is None


def test_RF03_임계는_plan_thresholds를_참조한다(monkeypatch):
    plan = (80,) * 9 + (93, 93, 94)
    monkeypatch.setattr(plan_thresholds, "HOCKEY_AMBER_PP", Decimal("3.1"))
    assert _finding(evaluate_plan_red_flags([_account(plan, history=(100,) * 12)]), RedFlagCode.RF_03_HOCKEY_STICK) is None


# ---------------------------------------------------------------------------
# RF-06 12월 예산 털기 (OPEX, 12월 / 1~11월 평균 ≥ 1.20 / 1.30)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("dec,level", [(120, "AMBER"), (130, "RED"), (119, None)])
def test_RF06_비용_12월_계획이_1_11월_평균보다_크면_발동한다(dec, level):
    finding = _finding(evaluate_plan_red_flags([_account((100,) * 11 + (dec,), sheet=OPEX)]), RedFlagCode.RF_06_DEC_BUDGET_FLUSH)
    assert (finding.level if finding else None) == level
    if finding:
        assert _evidence(finding, RedFlagMetric.DEC_FLUSH_RATIO).value == Decimal(dec) / Decimal(100)


def test_RF06은_매출_계정에는_발동하지_않는다():
    result = evaluate_plan_red_flags([_account((100,) * 11 + (130,))])
    assert _finding(result, RedFlagCode.RF_06_DEC_BUDGET_FLUSH) is None


# ---------------------------------------------------------------------------
# RF-07 1월 절벽 (REVENUE, 1월 계획 / 직전 10~12월 실적 평균 ≤ 0.88 / 0.82)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("jan,level", [(88, "AMBER"), (82, "RED"), (89, None)])
def test_RF07_매출_1월_계획이_직전_Q4_평균보다_낮으면_발동한다(jan, level):
    history = (100, 100, 60, 100, 100, 100)  # 직전 10~12월 평균 100(9~11월 평균이면 86.7)
    finding = _finding(evaluate_plan_red_flags([_account((jan,) + (100,) * 11, history=history)]), RedFlagCode.RF_07_JAN_CLIFF_RESET)
    assert (finding.level if finding else None) == level
    if finding:
        assert _evidence(finding, RedFlagMetric.JAN_CLIFF_RATIO).value == Decimal(jan) / Decimal(100)


def test_RF07은_비용_계정에는_발동하지_않는다():
    result = evaluate_plan_red_flags([_account((82,) + (100,) * 11, sheet=OPEX, history=(100,) * 6)])
    assert _finding(result, RedFlagCode.RF_07_JAN_CLIFF_RESET) is None


# ---------------------------------------------------------------------------
# 입력 검증 · 결과 구조
# ---------------------------------------------------------------------------
def test_이력이_12월로_끝나지_않으면_ValueError다():
    with pytest.raises(ValueError, match="12월"):
        evaluate_plan_red_flags([_account([100] * 12, end="2025-11")])


def test_계정이_없거나_계정코드가_중복이면_ValueError다():
    with pytest.raises(ValueError):
        evaluate_plan_red_flags([])
    with pytest.raises(ValueError, match="중복"):
        evaluate_plan_red_flags([_account([100] * 12), _account([100] * 12)])


def test_계정_입력은_계획_12개월과_정수만_허용한다():
    with pytest.raises(ValidationError):
        _account([100] * 11)
    with pytest.raises(ValidationError):
        _account([100.0] * 12)


def test_계정별_결과는_PR1_Baseline을_그대로_담는다():
    account = _account([95] * 12)
    result = evaluate_plan_red_flags([account])
    assert result.accounts[0].baseline == validate_plan_baseline(account.history, account.plan_monthly)
    assert result.accounts[0].findings == result.findings


def test_발견은_RED가_먼저이고_같은_단계는_코드_순이다():
    result = evaluate_plan_red_flags(
        [
            _account((100,) * 11 + (120,), sheet=OPEX, code="B200"),  # RF-06 AMBER
            _account((82,) + (92,) * 11, code="A100", history=(100,) * 6),  # RF-01 RED, RF-07 RED
        ]
    )
    keys = [(f.level, f.code.value, f.account_code) for f in result.findings]
    assert keys == sorted(keys, key=lambda k: (k[0] != "RED", k[1]))
    assert keys[-1] == ("AMBER", RedFlagCode.RF_06_DEC_BUDGET_FLUSH.value, "B200")


def test_발견_단계는_근거_중_가장_높은_단계다():
    plan = (79, 79, 84) + (92,) * 9  # 80% 하단 3개월(AMBER) + 95% 하단 2개월(RED) + 연간 −10.8%(RED)
    finding = _finding(evaluate_plan_red_flags([_account(plan)]), RedFlagCode.RF_01_REVENUE_SANDBAGGING)
    assert finding.level == "RED" and {e.level for e in finding.evidence} == {"RED", "AMBER"}


def _contains_float(node) -> bool:
    if isinstance(node, float):
        return True
    if isinstance(node, dict):
        return any(_contains_float(v) for v in [*node.keys(), *node.values()])
    if isinstance(node, (list, tuple, set, frozenset)):
        return any(_contains_float(v) for v in node)
    return False


def test_결과에_float가_없고_합성_데이터_표시가_있다():
    result = evaluate_plan_red_flags([_account((82,) + (92,) * 11, history=(100,) * 12)])
    assert result.findings and not _contains_float(result.model_dump())
    assert result.is_synthetic_data is True and result.synthetic_notice.strip()
    data = result.model_dump()
    with pytest.raises(ValidationError):
        PlanRedFlagResult(**{**data, "synthetic_notice": " "})


# ---------------------------------------------------------------------------
# D3 RF-06·07 계절성 예외: 계획 비율이 전년 실적 비율보다 나쁠 때만 발동
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("dec,level", [(125, None), (130, None), (131, "RED")])
def test_RF06_전년_12월_비율_이하이면_발동하지_않는다(dec, level):
    history = (100,) * 11 + (130,)  # 전년 12월 / 1~11월 평균 = 1.30
    finding = _finding(evaluate_plan_red_flags([_account((100,) * 11 + (dec,), sheet=OPEX, history=history)]), RedFlagCode.RF_06_DEC_BUDGET_FLUSH)
    assert (finding.level if finding else None) == level


def test_RF06_전년_비율을_계산할_수_없으면_계획_비율만으로_판정한다():
    history = (0,) * 12  # 전년 1~11월 평균 0
    finding = _finding(evaluate_plan_red_flags([_account((100,) * 11 + (120,), sheet=OPEX, history=history)]), RedFlagCode.RF_06_DEC_BUDGET_FLUSH)
    assert finding.level == "AMBER"


@pytest.mark.parametrize("jan,level", [(82, None), (80, None), (79, "RED")])
def test_RF07_전년_1월_비율_이상이면_발동하지_않는다(jan, level):
    history = (100, 100, 100) + (80,) + (100,) * 11  # 전전년 10~12월 평균 100, 전년 1월 80 → 0.80
    finding = _finding(evaluate_plan_red_flags([_account((jan,) + (100,) * 11, history=history)]), RedFlagCode.RF_07_JAN_CLIFF_RESET)
    assert (finding.level if finding else None) == level


def test_RF07_이력_15개월_미만이면_계획_비율만으로_판정한다():
    history = (100, 100, 80) + (100,) * 11  # 14개월: 전년 1월 80이지만 전전년 10~12월이 다 없어 비교하지 않음
    finding = _finding(evaluate_plan_red_flags([_account((88,) + (100,) * 11, history=history)]), RedFlagCode.RF_07_JAN_CLIFF_RESET)
    assert finding.level == "AMBER"


# ---------------------------------------------------------------------------
# D9 미평가 사유
# ---------------------------------------------------------------------------
def test_사유는_닫힌_목록이다():
    assert {r.value for r in NotEvaluatedReason} == {
        "INSUFFICIENT_HISTORY_6M",
        "INSUFFICIENT_HISTORY_12M",
        "NON_POSITIVE_DENOMINATOR",
        "DEGENERATE_BAND",
        "MISSING_INPUT",
        "NO_REVENUE_ACCOUNT",
        "FIXED_COST_EXCLUDED",
    }


def test_이력_6개월_미만_계정은_미평가로_흡수하고_부서_평가를_계속한다():
    short = _account([100] * 12, code="S100", history=(100,) * 5)
    result = evaluate_plan_red_flags([short, _account([92] * 12)])
    by_code = {a.account_code: a for a in result.accounts}
    assert by_code["S100"].baseline is None and by_code["S100"].findings == ()
    for code in (RedFlagCode.RF_01_REVENUE_SANDBAGGING, RedFlagCode.RF_03_HOCKEY_STICK, RedFlagCode.RF_07_JAN_CLIFF_RESET):
        assert _skipped(result, code, "S100") is NotEvaluatedReason.INSUFFICIENT_HISTORY_6M
    assert _finding(result, RedFlagCode.RF_01_REVENUE_SANDBAGGING).level == "RED"


def test_월_결측_같은_데이터_오류는_계속_ValueError다():
    account = _account([100] * 12, history=(100,) * 12)
    broken = account.model_copy(update={"history": account.history[:3] + account.history[4:]})
    with pytest.raises(ValueError, match="결측"):
        evaluate_plan_red_flags([broken])


def test_계정별_미평가_사유를_남긴다():
    result = evaluate_plan_red_flags(
        [
            _account((50,) * 9 + (200,) * 3, history=(100,) * 11),
            _account([50] * 12, sheet=OPEX, history=(0,) * 6, code="B200"),
            _account((0,) * 11 + (10,), sheet=OPEX, code="C300"),
        ]
    )
    assert _skipped(result, RedFlagCode.RF_03_HOCKEY_STICK) is NotEvaluatedReason.INSUFFICIENT_HISTORY_12M
    assert _skipped(result, RedFlagCode.RF_02_OPEX_PADDING, "B200") is NotEvaluatedReason.DEGENERATE_BAND
    assert _skipped(result, RedFlagCode.RF_06_DEC_BUDGET_FLUSH, "C300") is NotEvaluatedReason.NON_POSITIVE_DENOMINATOR


def test_계정들의_계획_연도가_다르면_ValueError다():
    with pytest.raises(ValueError, match="계획 연도"):
        evaluate_plan_red_flags([_account([100] * 12), _account([100] * 12, code="B200", end="2024-12")])


# ---------------------------------------------------------------------------
# RF-02 YoY · RF-08 · RF-09 (부서 합산, AMBER만)
# ---------------------------------------------------------------------------
TWO_YEARS_TAIL = FALLBACK_TAIL * 2  # 전년 합계 1200, 80% 밴드 [85,115]


def test_RF02_비용_YoY가_부서_매출_YoY보다_3퍼센트포인트_이상_높으면_근거를_더한다():
    result = evaluate_plan_red_flags(
        [_account([101] * 12, history=TWO_YEARS_TAIL), _account([104] * 12, sheet=OPEX, history=TWO_YEARS_TAIL, code="O100")]
    )
    finding = _finding(result, RedFlagCode.RF_02_OPEX_PADDING, "O100")
    assert finding.level == "AMBER" and _evidence(finding, RedFlagMetric.YOY_GAP_PP).value == Decimal("3.0")
    assert _evidence(finding, RedFlagMetric.ANNUAL_GAP_RATE) is None  # 연간 +4%는 5% 미만


def test_RF02_YoY_차가_3퍼센트포인트_미만이면_발동하지_않는다():
    result = evaluate_plan_red_flags(
        [_account([102] * 12, history=TWO_YEARS_TAIL), _account([104] * 12, sheet=OPEX, history=TWO_YEARS_TAIL, code="O100")]
    )
    assert _finding(result, RedFlagCode.RF_02_OPEX_PADDING, "O100") is None


def test_매출_계정이_없으면_부서_단위_RF를_미평가로_남긴다():
    result = evaluate_plan_red_flags([_account([104] * 12, sheet=OPEX, history=TWO_YEARS_TAIL, code="O100", is_variable_cost=True)])
    for code in (RedFlagCode.RF_02_OPEX_PADDING, RedFlagCode.RF_08_OPEX_FRONTLOADED, RedFlagCode.RF_09_REVENUE_VARCOST_DIVERGENCE):
        assert _skipped(result, code, None) is NotEvaluatedReason.NO_REVENUE_ACCOUNT


def test_비용_계정이_없으면_부서_단위_RF02_08_09_사유를_남기지_않는다():
    result = evaluate_plan_red_flags([_account([101] * 12, history=TWO_YEARS_TAIL)])
    dept_codes = {n.code for n in result.not_evaluated if n.account_code is None}
    assert dept_codes == {RedFlagCode.RF_10_NO_FACT_BASIS}


def test_매출_이력이_12개월_미만이면_부서_매출_YoY를_미평가로_남긴다():
    result = evaluate_plan_red_flags([_account([101] * 12), _account([104] * 12, sheet=OPEX, history=TWO_YEARS_TAIL, code="O100")])
    assert _skipped(result, RedFlagCode.RF_02_OPEX_PADDING, None) is NotEvaluatedReason.INSUFFICIENT_HISTORY_12M


@pytest.mark.parametrize("opex_h1,level", [(106, "AMBER"), (105, None)])
def test_RF08_비용_상반기_53퍼센트_이상이고_매출_상반기_47퍼센트_이하면_부서_단위로_발동한다(opex_h1, level):
    revenue = _account((94,) * 6 + (106,) * 6)  # 매출 H1 47%
    opex = _account((opex_h1,) * 6 + (200 - opex_h1,) * 6, sheet=OPEX, code="O100")
    finding = _finding(evaluate_plan_red_flags([revenue, opex]), RedFlagCode.RF_08_OPEX_FRONTLOADED, None)
    assert (finding.level if finding else None) == level
    if finding:
        assert _evidence(finding, RedFlagMetric.OPEX_H1_SHARE).value == Decimal("0.53")
        assert _evidence(finding, RedFlagMetric.REVENUE_H1_SHARE).value == Decimal("0.47")


@pytest.mark.parametrize("revenue_monthly,level", [(98, "AMBER"), (99, None)])
def test_RF09_매출_YoY_마이너스2퍼센트_이하에서_변동비_계정이_3퍼센트_이상_늘면_발동한다(revenue_monthly, level):
    accounts = [
        _account([revenue_monthly] * 12, history=TWO_YEARS_TAIL),
        _account([103] * 12, sheet=OPEX, history=TWO_YEARS_TAIL, code="V100", is_variable_cost=True),
        _account([103] * 12, sheet=OPEX, history=TWO_YEARS_TAIL, code="F100"),
    ]
    result = evaluate_plan_red_flags(accounts)
    finding = _finding(result, RedFlagCode.RF_09_REVENUE_VARCOST_DIVERGENCE, "V100")
    assert (finding.level if finding else None) == level
    assert _finding(result, RedFlagCode.RF_09_REVENUE_VARCOST_DIVERGENCE, "F100") is None  # 고정비는 대상 아님
    if finding:
        assert _evidence(finding, RedFlagMetric.REVENUE_YOY).value == Decimal("-0.02")
        assert _evidence(finding, RedFlagMetric.ACCOUNT_YOY).value == Decimal("0.03")


def test_RF09_변동비_계정이_없으면_MISSING_INPUT이다():
    result = evaluate_plan_red_flags([_account([98] * 12, history=TWO_YEARS_TAIL), _account([103] * 12, sheet=OPEX, code="F100")])
    assert _skipped(result, RedFlagCode.RF_09_REVENUE_VARCOST_DIVERGENCE, None) is NotEvaluatedReason.MISSING_INPUT


# ---------------------------------------------------------------------------
# RF-04 전년 일회성 미제거 (비용, AMBER만)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("plan,level", [((100,) * 12, "AMBER"), ((99,) + (100,) * 11, None)])
def test_RF04_계획_합계가_전년_실적_합계_이상이면_일회성_잔존으로_발동한다(plan, level):
    account = _account(plan, sheet=OPEX, history=TWO_YEARS_TAIL, prior_year_one_off_amount=100)
    finding = _finding(evaluate_plan_red_flags([account]), RedFlagCode.RF_04_PY_ONEOFF_NOT_STRIPPED)
    assert (finding.level if finding else None) == level
    if finding:
        assert _evidence(finding, RedFlagMetric.PRIOR_YEAR_ONE_OFF_AMOUNT).value == 100
        assert _evidence(finding, RedFlagMetric.STRIPPED_BASE).value == 1100


def test_RF04_입력_없음_이력_부족_음수_입력():
    result = evaluate_plan_red_flags(
        [
            _account([100] * 12, sheet=OPEX, history=TWO_YEARS_TAIL),
            _account([100] * 12, sheet=OPEX, code="B200", prior_year_one_off_amount=100),
        ]
    )
    assert _skipped(result, RedFlagCode.RF_04_PY_ONEOFF_NOT_STRIPPED) is NotEvaluatedReason.MISSING_INPUT
    assert _skipped(result, RedFlagCode.RF_04_PY_ONEOFF_NOT_STRIPPED, "B200") is NotEvaluatedReason.INSUFFICIENT_HISTORY_12M
    with pytest.raises(ValidationError):
        _account([100] * 12, sheet=OPEX, prior_year_one_off_amount=-1)


# ---------------------------------------------------------------------------
# RF-05 캘린더 미반영 (2026년 이동 월 1·2·5·6·9·10월, 2027년 0개월)
# ---------------------------------------------------------------------------
SHIFT_2026 = (1, 2, 5, 6, 9, 10)


def test_RF05_이동_월이_있는데_계획이_평탄하면_발동한다():
    finding = _finding(evaluate_plan_red_flags([_account([100] * 12)]), RedFlagCode.RF_05_CALENDAR_NOT_REFLECTED)
    evidence = _evidence(finding, RedFlagMetric.FLAT_PLAN_SHIFT_MONTHS)
    assert finding.level == "AMBER" and evidence.months == SHIFT_2026 and evidence.value == 6


def test_RF05_이동_월의_비중이_전년과_같으면_그_월을_발동한다():
    history = TWO_YEARS_TAIL
    same = evaluate_plan_red_flags([_account(history, history=history)])
    assert _evidence(_finding(same, RedFlagCode.RF_05_CALENDAR_NOT_REFLECTED), RedFlagMetric.UNADJUSTED_SHIFT_MONTHS).months == SHIFT_2026
    plan = list(history)
    for month, delta in ((2, 3), (3, -3), (5, 3), (6, -3), (9, 3), (10, -3)):  # 1월만 전년 비중 그대로
        plan[month - 1] += delta
    partial = evaluate_plan_red_flags([_account(plan, history=history)])
    assert _evidence(_finding(partial, RedFlagCode.RF_05_CALENDAR_NOT_REFLECTED), RedFlagMetric.UNADJUSTED_SHIFT_MONTHS).months == (1,)


def test_RF05_이동_월을_모두_리페이싱하면_발동하지_않는다():
    plan = list(TWO_YEARS_TAIL)
    for month, delta in ((1, 3), (2, -3), (5, 3), (6, -3), (9, 3), (10, -3)):
        plan[month - 1] += delta
    result = evaluate_plan_red_flags([_account(plan, history=TWO_YEARS_TAIL)])
    assert _finding(result, RedFlagCode.RF_05_CALENDAR_NOT_REFLECTED) is None
    assert _skipped(result, RedFlagCode.RF_05_CALENDAR_NOT_REFLECTED) is None


def test_RF05_명절만_이동한_달도_이동_월이다():
    result = evaluate_plan_red_flags([_account([100] * 12, end="2024-12")])  # 2025년: 2월은 영업일 차 2일 미만·설 이동
    assert _evidence(_finding(result, RedFlagCode.RF_05_CALENDAR_NOT_REFLECTED), RedFlagMetric.FLAT_PLAN_SHIFT_MONTHS).months == (1, 2, 9, 10)


def test_RF05_이동_월이_없는_해는_발동하지_않는다():
    result = evaluate_plan_red_flags([_account([100] * 12, end="2026-12")])
    assert _finding(result, RedFlagCode.RF_05_CALENDAR_NOT_REFLECTED) is None


def test_RF05_고정비는_제외하고_변동비_비용은_평가한다():
    result = evaluate_plan_red_flags(
        [_account([100] * 12, sheet=OPEX), _account([100] * 12, sheet=OPEX, code="V100", is_variable_cost=True)]
    )
    assert _skipped(result, RedFlagCode.RF_05_CALENDAR_NOT_REFLECTED) is NotEvaluatedReason.FIXED_COST_EXCLUDED
    assert _finding(result, RedFlagCode.RF_05_CALENDAR_NOT_REFLECTED, "V100").level == "AMBER"


def test_RF05_평탄하지_않은데_이력이_12개월_미만이면_미평가다():
    result = evaluate_plan_red_flags([_account((101,) + (100,) * 11)])
    assert _skipped(result, RedFlagCode.RF_05_CALENDAR_NOT_REFLECTED) is NotEvaluatedReason.INSUFFICIENT_HISTORY_12M


# ---------------------------------------------------------------------------
# RF-10 lite 근거 내 Fact 부재 (부서 단위, account_code=None, AMBER만)
# ---------------------------------------------------------------------------
def test_BasisType은_04문서_7종으로_닫혀_있다():
    assert {b.value for b in BasisType} == {
        "확정사실_계약수주",
        "확정사실_고정비감가",
        "확정사실_캘린더제도",
        "가정_수요물량",
        "가정_단가할인",
        "가정_비용집행",
        "가정_거시외부",
    }


def test_RF10_근거가_모두_가정이면_부서_단위_AMBER로_발동한다():
    bases = (BasisType.ASSUMPTION_DEMAND, BasisType.ASSUMPTION_COST, BasisType.ASSUMPTION_MACRO)
    result = evaluate_plan_red_flags([_account([100] * 12)], basis_types=bases)
    finding = _finding(result, RedFlagCode.RF_10_NO_FACT_BASIS, None)
    assert finding is not None and finding.level == "AMBER" and finding.account_code is None
    assert _evidence(finding, RedFlagMetric.FACT_BASIS_COUNT).value == Decimal(0)
    assert _evidence(finding, RedFlagMetric.ASSUMPTION_BASIS_COUNT).value == Decimal(3)
    assert _skipped(result, RedFlagCode.RF_10_NO_FACT_BASIS, None) is None


def test_RF10_중복된_가정_라벨도_문장_건수대로_집계한다():
    result = evaluate_plan_red_flags(
        [_account([100] * 12)],
        basis_types=(BasisType.ASSUMPTION_DEMAND, BasisType.ASSUMPTION_DEMAND),
    )
    finding = _finding(result, RedFlagCode.RF_10_NO_FACT_BASIS, None)
    assert finding is not None and finding.level == "AMBER"
    assert _evidence(finding, RedFlagMetric.ASSUMPTION_BASIS_COUNT).value == Decimal(2)


@pytest.mark.parametrize(
    "bases",
    [
        (BasisType.FACT_CONTRACT, BasisType.ASSUMPTION_PRICE),
        (BasisType.FACT_FIXED_COST, BasisType.ASSUMPTION_PRICE),
        (BasisType.FACT_CALENDAR, BasisType.ASSUMPTION_PRICE),
        (BasisType.ASSUMPTION_PRICE, BasisType.FACT_CONTRACT),
        (BasisType.ASSUMPTION_PRICE, BasisType.FACT_FIXED_COST),
        (BasisType.ASSUMPTION_PRICE, BasisType.FACT_CALENDAR),
    ],
)
def test_RF10_확정사실_3종_중_하나라도_있으면_순서와_무관하게_발동하지_않는다(bases):
    result = evaluate_plan_red_flags([_account([100] * 12)], basis_types=bases)
    assert _finding(result, RedFlagCode.RF_10_NO_FACT_BASIS, None) is None
    assert _skipped(result, RedFlagCode.RF_10_NO_FACT_BASIS, None) is None


def test_RF10_근거_라벨이_없으면_부서_단위_MISSING_INPUT이다():
    result = evaluate_plan_red_flags([_account([100] * 12)])
    assert _finding(result, RedFlagCode.RF_10_NO_FACT_BASIS, None) is None
    assert _skipped(result, RedFlagCode.RF_10_NO_FACT_BASIS, None) is NotEvaluatedReason.MISSING_INPUT


def test_RF10_유효하지_않은_근거_라벨은_ValueError다():
    with pytest.raises(ValueError):
        evaluate_plan_red_flags([_account([100] * 12)], basis_types=("잘못된_라벨",))  # type: ignore[arg-type]
