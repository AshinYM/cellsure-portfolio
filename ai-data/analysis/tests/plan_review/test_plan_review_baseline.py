"""4.16.3(CELL-192) P3 `plan_review` PR 1 Baseline 단위 테스트 (오프라인, 난수 미사용, LLM 호출 0회)."""
from __future__ import annotations

import ast
from decimal import Decimal
import math
from pathlib import Path

import numpy as np
from pydantic import ValidationError
import pytest
from scipy import stats

from plan_review import (
    InsufficientHistoryError,
    MonthlyBaseline,
    PlanBaselineModel,
    PlanBaselineResult,
    validate_plan_baseline,
)
import plan_review.baseline as baseline_module

PLAN_DIR = Path(baseline_module.__file__).resolve().parent
DAMPING = 0.7
PLAN_FLAT = (1000,) * 12


def _months(start_year: int, start_month: int, n: int) -> list[str]:
    return [f"{(start_year * 12 + start_month - 1 + i) // 12}-{(start_month - 1 + i) % 12 + 1:02d}" for i in range(n)]


def _series(n: int, trend: int, amp: int, noise: int, mult: int = 7) -> list[int]:
    """결정적 합성 시리즈: 기준 1000 + 추세 + 1차 계절 + 의사 노이즈(난수 미사용)."""
    return [
        round(1000 + trend * t + amp * math.sin(2 * math.pi * t / 12) + ((t * mult) % 11 - 5) * noise)
        for t in range(n)
    ]


def _history(values: list[int], end_year: int = 2025, end_month: int = 12) -> list[tuple[str, int]]:
    """마지막 월이 `end_year-end_month`가 되도록 월 라벨을 붙인다(예측 구간 = 다음 해 1~12월)."""
    n = len(values)
    start = end_year * 12 + end_month - n
    return list(zip(_months(start // 12, start % 12 + 1, n), values))


def _design(t: np.ndarray, fourier: bool) -> np.ndarray:
    cols = [np.ones(len(t)), t.astype(float)]
    if fourier:
        cols += [np.sin(2 * np.pi * t / 12), np.cos(2 * np.pi * t / 12)]
    return np.column_stack(cols)


def _reference(values: list[int], fourier: bool):
    """독립 numpy 역행렬 + scipy t 분위수 참조 구현: (adj_r2, [(mean, h80, h95)], beta1)."""
    n = len(values)
    y = np.array(values, dtype=float)
    X = _design(np.arange(n), fourier)
    p = X.shape[1]
    inv = np.linalg.inv(X.T @ X)
    beta = inv @ X.T @ y
    sse = float(((y - X @ beta) ** 2).sum())
    sst = float(((y - y.mean()) ** 2).sum())
    adj = 1 - (sse / sst) * (n - 1) / (n - p)
    s = math.sqrt(sse / (n - p))
    t80, t95 = stats.t.ppf(0.90, n - p), stats.t.ppf(0.975, n - p)
    rows = []
    for h in range(1, 13):
        x0 = _design(np.array([n - 1 + h]), fourier)[0]
        mean = float(x0 @ beta) - (1 - DAMPING) * float(beta[1]) * h
        se = s * math.sqrt(1 + float(x0 @ inv @ x0))
        rows.append((mean, t80 * se, t95 * se))
    return adj, rows, float(beta[1])


def _round(x: float) -> int:
    return int(math.floor(abs(x) + 0.5)) * (1 if x >= 0 else -1)


FOURIER_SERIES = _series(24, 10, 300, 20)  # N=24, Fourier Adj R² 높음
GAP_SERIES = _series(18, 30, 10, 60)  # N=18, Fourier 0.40~0.45 이고 선형 ≥ 0.40
LINEAR_SERIES = _series(14, 30, 0, 30)  # N=14, 선형 ≥ 0.40
NOISE_SERIES = _series(14, 0, 0, 60)  # N=14, 선형 < 0.40
FALLBACK_TAIL = [100, 110, 90, 120, 80, 100]  # 중앙값 100, MAD 10
FALLBACK_HISTORY = _history(FALLBACK_TAIL)  # N=6, 예측 구간 = 다음 해 1~12월


# ---------------------------------------------------------------------------
# 분기 규칙
# ---------------------------------------------------------------------------
def test_사전조건_합성_시리즈가_의도한_Adj_R2_구간에_있다():
    assert _reference(FOURIER_SERIES, True)[0] >= 0.45
    assert 0.40 <= _reference(GAP_SERIES, True)[0] < 0.45
    assert _reference(GAP_SERIES, False)[0] >= 0.40  # 선형 재시도를 하면 선형이 채택될 시리즈
    assert _reference(LINEAR_SERIES, False)[0] >= 0.40
    assert _reference(NOISE_SERIES, False)[0] < 0.40


def test_N18_이상_Fourier_통과시_4모수_모델을_쓴다():
    result = validate_plan_baseline(_history(FOURIER_SERIES), PLAN_FLAT)
    assert result.model_type is PlanBaselineModel.OLS_TREND_FOURIER
    assert result.used_history_months == 24
    assert result.adj_r2 is not None and result.adj_r2 >= Decimal("0.45")


def test_N12_이상_18_미만_선형_통과시_2모수_모델을_쓴다():
    result = validate_plan_baseline(_history(LINEAR_SERIES), PLAN_FLAT)
    assert result.model_type is PlanBaselineModel.OLS_LINEAR_TREND
    assert result.adj_r2 is not None and result.adj_r2 >= Decimal("0.40")


def test_N12_이상_18_미만_선형_미달시_폴백한다():
    result = validate_plan_baseline(_history(NOISE_SERIES), PLAN_FLAT)
    assert result.model_type is PlanBaselineModel.FALLBACK_6M_MEDIAN_MAD
    assert result.adj_r2 is None


def test_N18_이상_Fourier가_040_045_공백구간이면_선형_재시도없이_폴백한다():
    result = validate_plan_baseline(_history(GAP_SERIES), PLAN_FLAT)
    assert result.model_type is PlanBaselineModel.FALLBACK_6M_MEDIAN_MAD


def test_N6_이상_12_미만은_폴백한다():
    for n in (6, 11):
        result = validate_plan_baseline(_history(_series(n, 30, 0, 10)), PLAN_FLAT)
        assert result.model_type is PlanBaselineModel.FALLBACK_6M_MEDIAN_MAD


@pytest.mark.parametrize(
    "n,expected",
    [
        (11, PlanBaselineModel.FALLBACK_6M_MEDIAN_MAD),
        (12, PlanBaselineModel.OLS_LINEAR_TREND),
        (17, PlanBaselineModel.OLS_LINEAR_TREND),
        (18, PlanBaselineModel.OLS_TREND_FOURIER),
    ],
)
def test_개월수_경계에서_분기가_바뀐다(n, expected):
    assert validate_plan_baseline(_history(_series(n, 40, 0, 10)), PLAN_FLAT).model_type is expected


def test_완전_평탄_시리즈는_분산0이라_폴백하고_최소폭_5퍼센트를_적용한다():
    result = validate_plan_baseline(_history([1000] * 24), PLAN_FLAT)
    assert result.model_type is PlanBaselineModel.FALLBACK_6M_MEDIAN_MAD
    assert not result.degenerate_band
    assert {(m.lo80, m.hi80, m.lo95, m.hi95) for m in result.months} == {(950, 1050, 950, 1050)}


def test_임계_비교는_반올림_전_값으로_한다(monkeypatch):
    real = baseline_module._fit_ols
    values = FOURIER_SERIES
    for adj, expected_none in ((0.44996, True), (0.45004, False)):
        monkeypatch.setattr(baseline_module, "_fit_ols", lambda X, y, a=adj: real(X, y)._replace(adj_r2=a))
        out = baseline_module._ols_baseline(values, True, Decimal("0.45"), PlanBaselineModel.OLS_TREND_FOURIER)
        assert (out is None) is expected_none


def test_계수행렬_랭크_부족은_비정상값으로_보고_적합을_거부한다():
    X = np.column_stack([np.ones(12), np.arange(12.0), np.arange(12.0) * 2])  # 선형종속 열
    assert baseline_module._fit_ols(X, np.arange(12.0) + (np.arange(12) % 3)) is None
    assert baseline_module._fit_ols(np.column_stack([np.ones(12), np.arange(12.0)]), np.full(12, 5.0)) is None


# ---------------------------------------------------------------------------
# 예측구간 교차 대조 + 감쇠
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("values,fourier", [(FOURIER_SERIES, True), (LINEAR_SERIES, False)])
def test_예측값과_80_95_구간이_독립_numpy_scipy_참조와_일치하고_감쇠가_평행이동한다(values, fourier):
    adj, rows, _ = _reference(values, fourier)
    result = validate_plan_baseline(_history(values), PLAN_FLAT)
    assert float(result.adj_r2) == pytest.approx(adj, abs=1e-4)
    assert result.damping_factor == Decimal("0.7")
    for month, (mean, h80, h95) in zip(result.months, rows):
        got = (month.baseline, month.lo80, month.hi80, month.lo95, month.hi95)
        want = tuple(max(0, v) for v in (_round(mean), _round(mean - h80), _round(mean + h80), _round(mean - h95), _round(mean + h95)))
        assert all(abs(g - w) <= 1 for g, w in zip(got, want)), (month.month, got, want)


def test_감쇠는_추세_기울기를_30퍼센트_줄이는_방향으로_예측을_평행이동한다():
    _, rows, beta1 = _reference(LINEAR_SERIES, False)
    undamped = [m + (1 - DAMPING) * beta1 * h for h, (m, _, _) in enumerate(rows, start=1)]
    result = validate_plan_baseline(_history(LINEAR_SERIES), PLAN_FLAT)
    assert beta1 > 0
    for h, (month, raw) in enumerate(zip(result.months, undamped), start=1):
        assert month.baseline < _round(raw)  # 상승 추세는 감쇠 후 더 낮다
        assert abs((_round(raw) - month.baseline) - _round((1 - DAMPING) * beta1 * h)) <= 1


def test_감쇠_상수가_바뀌면_예측이_달라진다(monkeypatch):
    base = validate_plan_baseline(_history(LINEAR_SERIES), PLAN_FLAT).months[-1].baseline
    monkeypatch.setattr(baseline_module, "DEFAULT_DAMPING_FACTOR", Decimal("1.0"))
    assert validate_plan_baseline(_history(LINEAR_SERIES), PLAN_FLAT).months[-1].baseline > base


# ---------------------------------------------------------------------------
# 폴백 밴드
# ---------------------------------------------------------------------------
def test_폴백_밴드는_중앙값_플러스마이너스_1점5_2점0_MAD다():
    result = validate_plan_baseline(FALLBACK_HISTORY, PLAN_FLAT)
    assert result.model_type is PlanBaselineModel.FALLBACK_6M_MEDIAN_MAD
    assert result.damping_factor is None
    for m in result.months:
        assert (m.baseline, m.lo80, m.hi80, m.lo95, m.hi95) == (100, 85, 115, 80, 120)
    assert result.baseline_total == 1200


def test_폴백은_최근_6개월만_쓴다():
    result = validate_plan_baseline(_history([9000, 9000, 100, 100, 100, 200, 300, 400]), PLAN_FLAT)
    assert result.months[0].baseline == 150  # 최근 6개월 중앙값(5개월이면 200, 8개월이면 200 초과)
    assert (result.months[0].lo80, result.months[0].hi80) == (75, 225)  # MAD 50 × 1.5


def test_폴백_최소_폭은_중앙값_절댓값의_5퍼센트다():
    result = validate_plan_baseline(_history([1000] * 5 + [1004]), PLAN_FLAT)
    assert (result.months[0].lo80, result.months[0].hi80) == (950, 1050)
    assert (result.months[0].lo95, result.months[0].hi95) == (950, 1050)


def test_중앙값_0_MAD_0이면_폭_0과_degenerate_표시다():
    result = validate_plan_baseline(_history([0] * 6), PLAN_FLAT)
    assert result.degenerate_band is True
    assert {(m.baseline, m.lo95, m.hi95) for m in result.months} == {(0, 0, 0)}


def test_중앙값만_0이고_MAD가_양수면_degenerate가_아니다():
    result = validate_plan_baseline(_history([-5, -5, 0, 0, 5, 5]), PLAN_FLAT)
    assert result.degenerate_band is False
    assert (result.months[0].lo80, result.months[0].hi80) == (0, 8)  # 하한은 0으로 클램프, 상한 7.5는 8로 반올림


def test_짝수_개월_중앙값의_반값은_반올림_위로_처리한다():
    result = validate_plan_baseline(_history([100, 101, 100, 101, 100, 101]), PLAN_FLAT)
    assert result.months[0].baseline == 101  # 중앙값 100.5 → 101


# ---------------------------------------------------------------------------
# 입력 검증
# ---------------------------------------------------------------------------
def test_N6_미만은_INSUFFICIENT_HISTORY다():
    with pytest.raises(InsufficientHistoryError) as exc:
        validate_plan_baseline(_history([1, 2, 3, 4, 5]), PLAN_FLAT)
    assert exc.value.code == "INSUFFICIENT_HISTORY"


def test_N24_초과는_최근_24개월로_절단하고_사용_개월수를_기록한다():
    values = _series(30, 10, 300, 20)
    full = validate_plan_baseline(_history(values), PLAN_FLAT)
    tail = validate_plan_baseline(_history(values[-24:]), PLAN_FLAT)
    assert full.used_history_months == 24
    assert full == tail


def test_결측_월은_ValueError다():
    rows = _history(_series(12, 5, 0, 10))
    del rows[4]
    with pytest.raises(ValueError, match="결측") as exc:
        validate_plan_baseline(rows, PLAN_FLAT)
    assert not isinstance(exc.value, InsufficientHistoryError)


def test_중복_월은_ValueError다():
    rows = _history(_series(12, 5, 0, 10))
    rows[5] = rows[4]
    with pytest.raises(ValueError, match="중복"):
        validate_plan_baseline(rows, PLAN_FLAT)


@pytest.mark.parametrize("bad_value", [1.5, True, "100"])
def test_금액은_정수만_허용한다(bad_value):
    rows = _history(_series(12, 5, 0, 10))
    rows[3] = (rows[3][0], bad_value)
    with pytest.raises(ValueError):
        validate_plan_baseline(rows, PLAN_FLAT)


def test_계획_월_수가_12가_아니면_ValueError다():
    with pytest.raises(ValueError):
        validate_plan_baseline(FALLBACK_HISTORY, (1000,) * 11)


# ---------------------------------------------------------------------------
# 출력 불변식
# ---------------------------------------------------------------------------
def test_음수_외삽은_0으로_하한하고_floor_clamped와_월을_표시한다():
    values = [1200 - 100 * t for t in range(12)]  # 마지막 값 100, 하락 추세
    result = validate_plan_baseline(_history(values), PLAN_FLAT)
    assert result.model_type is PlanBaselineModel.OLS_LINEAR_TREND
    assert result.floor_clamped is True
    assert result.clamped_months and 12 in result.clamped_months
    assert all(m.baseline >= 0 and m.lo80 >= 0 and m.lo95 >= 0 for m in result.months)
    assert result.months[-1].baseline == 0


def test_클램프가_없으면_floor_clamped는_거짓이다():
    result = validate_plan_baseline(FALLBACK_HISTORY, PLAN_FLAT)
    assert result.floor_clamped is False and result.clamped_months == ()


def test_기준선_합계가_0_이하면_연간_갭률은_None이다():
    result = validate_plan_baseline(_history([0] * 6), PLAN_FLAT)
    assert result.baseline_total == 0
    assert result.gap_rate is None


def test_연간_갭률은_계획_빼기_기준선_나누기_기준선이다():
    result = validate_plan_baseline(FALLBACK_HISTORY, (110,) * 12)
    assert result.plan_total == 1320 and result.baseline_total == 1200
    assert result.gap_rate == Decimal("0.1000")


def test_이탈_월은_엄격_부등호이고_80_95를_따로_반환한다():
    plan = (85, 84, 115, 116, 80, 79, 121, 100, 100, 100, 100, 100)
    result = validate_plan_baseline(FALLBACK_HISTORY, plan)
    assert result.breach_80_months == (2, 4, 5, 6, 7)
    assert result.breach_95_months == (6, 7)
    assert all(isinstance(m, int) and 1 <= m <= 12 for m in result.breach_80_months)


def test_예측_월은_다음_12개월_달력_월이고_연도_라벨을_가진다():
    result = validate_plan_baseline(FALLBACK_HISTORY, PLAN_FLAT)
    assert [m.month for m in result.months] == list(range(1, 13))
    assert result.months[0].year_month == "2026-01" and result.months[-1].year_month == "2026-12"
    mid = validate_plan_baseline(_history(FALLBACK_TAIL, end_month=9), PLAN_FLAT)
    assert [m.month for m in mid.months] == [10, 11, 12, 1, 2, 3, 4, 5, 6, 7, 8, 9]


# ---------------------------------------------------------------------------
# 반올림 · 합계 · float 금지
# ---------------------------------------------------------------------------
def test_to_krw_thousand는_반올림_위로_처리한다():
    to_int = baseline_module._to_krw_thousand
    assert [to_int(x) for x in (2.5, -2.5, 0.5, 1.4999, -0.4, np.float64(3.5))] == [3, -3, 1, 1, 0, 4]
    assert round(2.5) == 2  # 파이썬 내장 round와 다름을 고정
    with pytest.raises(ValueError):
        to_int(float("nan"))


def test_연간_합계는_반올림된_월별_정수의_합이다():
    for hist in (FOURIER_SERIES, LINEAR_SERIES, NOISE_SERIES):
        result = validate_plan_baseline(_history(hist), PLAN_FLAT)
        assert result.baseline_total == sum(m.baseline for m in result.months)


def _contains_float(node) -> bool:
    if isinstance(node, float):
        return True
    if isinstance(node, dict):
        return any(_contains_float(v) for v in [*node.keys(), *node.values()])
    if isinstance(node, (list, tuple, set, frozenset)):
        return any(_contains_float(v) for v in node)
    return False


def test_model_dump에_float가_없다():
    for hist in (FOURIER_SERIES, FALLBACK_TAIL):
        result = validate_plan_baseline(_history(hist), (110,) * 12)
        assert not _contains_float(result.model_dump())
        assert not _contains_float(result.model_dump(mode="python"))


def test_결과는_불변이다():
    result = validate_plan_baseline(FALLBACK_HISTORY, PLAN_FLAT)
    with pytest.raises(ValidationError):
        result.baseline_total = 1  # type: ignore[misc]
    assert isinstance(result, PlanBaselineResult) and isinstance(result.months[0], MonthlyBaseline)


# ---------------------------------------------------------------------------
# 합성 데이터 표시
# ---------------------------------------------------------------------------
def test_합성_데이터_표시는_기본_참이고_안내문이_있다():
    result = validate_plan_baseline(FALLBACK_HISTORY, PLAN_FLAT)
    assert result.is_synthetic_data is True and result.synthetic_notice.strip()


@pytest.mark.parametrize("notice", ["", "   ", "\n\t"])
def test_합성_데이터_참이면_빈_안내문은_ValidationError다(notice):
    data = validate_plan_baseline(FALLBACK_HISTORY, PLAN_FLAT).model_dump()
    data["synthetic_notice"] = notice
    with pytest.raises(ValidationError):
        PlanBaselineResult(**data)
    PlanBaselineResult(**{**data, "is_synthetic_data": False, "synthetic_notice": ""})


# ---------------------------------------------------------------------------
# AST 가드
# ---------------------------------------------------------------------------
FORBIDDEN_IMPORTS = {"openai", "chromadb", "vector_store", "llm_client", "annual_plan", "reconcile", "audit", "qna"}
SOURCE_FILES = sorted(PLAN_DIR.glob("*.py"))


def _parse(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"))


def _is_float_node(node: ast.AST) -> bool:
    if isinstance(node, ast.Constant):
        return isinstance(node.value, float)
    if isinstance(node, ast.Name):
        return node.id == "float"
    return isinstance(node, ast.Attribute) and node.attr.startswith(("float", "double"))


def test_float는_baseline의_비공개_OLS_함수에만_있다():
    for path in SOURCE_FILES:
        tree = _parse(path)
        allowed = [
            n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name.startswith("_") and path.name == "baseline.py"
        ]
        inside = {id(sub) for fn in allowed for sub in ast.walk(fn)}
        offenders = [n.lineno for n in ast.walk(tree) if _is_float_node(n) and id(n) not in inside]
        assert not offenders, (path.name, offenders)


def test_금지_import가_없다():
    core_files = {"baseline.py", "red_flags.py", "whatif.py", "schemas.py"}
    forbidden_core_symbols = {"basis_classifier", "classify_plan_bases", "basis_prompt_sha256"}
    for path in SOURCE_FILES:
        forbidden = FORBIDDEN_IMPORTS - {"llm_client"} if path.name == "basis_classifier.py" else FORBIDDEN_IMPORTS
        for node in ast.walk(_parse(path)):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else []
            imported_symbols: set[str] = set()
            from_module = ""
            if isinstance(node, ast.ImportFrom):
                from_module = node.module or ""
                if node.level == 0 and from_module:
                    names = [from_module]
                imported_symbols = {a.name for a in node.names}
            top_modules = {n.split(".")[0] for n in names}
            assert not (top_modules & forbidden), (path.name, names)
            if path.name in core_files:
                checked_modules = names + ([from_module] if from_module else [])
                assert not any("basis_classifier" in n for n in checked_modules), (path.name, checked_modules)
                assert not (imported_symbols & forbidden_core_symbols), (path.name, imported_symbols)


def test_while_금지_함수_50줄_미만_파일_800줄_미만():
    for path in SOURCE_FILES:
        tree = _parse(path)
        assert not [n for n in ast.walk(tree) if isinstance(n, ast.While)], path.name
        assert len(path.read_text(encoding="utf-8").splitlines()) < 800, path.name
        for fn in (n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))):
            assert fn.end_lineno - fn.lineno + 1 < 50, (path.name, fn.name)


def test_공개_진입점은_정해진_목록과_정확히_같다():
    import plan_review

    assert set(plan_review.__all__) == {
        "AccountRedFlagResult",
        "BasisType",
        "InsufficientHistoryError",
        "MonthlyBaseline",
        "NotEvaluatedReason",
        "PlanBaselineModel",
        "PlanBaselineResult",
        "PlanRedFlagResult",
        "PlanReviewAccount",
        "RedFlagCode",
        "RedFlagEvidence",
        "RedFlagFinding",
        "RedFlagMetric",
        "RedFlagNotEvaluated",
        "evaluate_plan_red_flags",
        "validate_plan_baseline",
        "PlanDepartment",
        "PlanWhatIfResult",
        "RedFlagRef",
        "WhatIfAccountPlan",
        "WhatIfAction",
        "WhatIfAdjustment",
        "WhatIfDepartmentImpact",
        "WhatIfSkip",
        "WhatIfTotals",
        "basis_prompt_sha256",
        "classify_plan_bases",
        "simulate_plan_whatif",
    }
