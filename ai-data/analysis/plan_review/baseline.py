"""4.16.3(CELL-192) P3 차년도 계획 적정성 Baseline (PR 1, 100% Python · LLM 호출 0회).

분기(위에서 아래로 첫 해당): ① N≥18 & Fourier Adj R²≥0.45 → `OLS_TREND_FOURIER`
② 12≤N<18 & 선형 Adj R²≥0.40 → `OLS_LINEAR_TREND` ③ 그 외 → 최근 6개월 중앙값 ± MAD 폴백.

`float`은 이 파일의 비공개(`_`로 시작) OLS 함수 안에서만 쓴다(`ai-data/analysis/AGENTS.md` 3장 1번 예외).
공개 시그니처·반환 모델은 천원 `int`와 비율 `Decimal`만 쓴다.
"""
from __future__ import annotations

from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal
import re
from typing import Any, NamedTuple

import numpy as np
from scipy import stats

from plan_review.schemas import (
    DEFAULT_SYNTHETIC_NOTICE,
    HORIZON_MONTHS,
    MonthlyBaseline,
    PlanBaselineModel,
    PlanBaselineResult,
)

MIN_HISTORY_MONTHS = 6
MAX_HISTORY_MONTHS = 24
FOURIER_MIN_MONTHS = 18
LINEAR_MIN_MONTHS = 12
FOURIER_MIN_ADJ_R2 = Decimal("0.45")
LINEAR_MIN_ADJ_R2 = Decimal("0.40")
DEFAULT_DAMPING_FACTOR = Decimal("0.7")
FALLBACK_WINDOW_MONTHS = 6
MAD_K_80 = Decimal("1.5")
MAD_K_95 = Decimal("2.0")
MIN_BAND_RATIO = Decimal("0.05")
QUANTILE_80 = Decimal("0.90")  # 양측 80% → 단측 분위수
QUANTILE_95 = Decimal("0.975")
RATIO_QUANTUM = Decimal("0.0001")
SEASON_MONTHS = 12

_YEAR_MONTH_RE = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$")


class InsufficientHistoryError(ValueError):
    """이력이 최소 개월 수(6개월) 미만이다."""

    code = "INSUFFICIENT_HISTORY"


class _Fit(NamedTuple):
    beta: Any
    cov_unit: Any
    dof: int
    sigma: Any
    adj_r2: Any


class _Baseline(NamedTuple):
    model: PlanBaselineModel
    adj_r2: Decimal | None
    damping: Decimal | None
    rows: list[tuple[int, int, int, int, int]]  # (예측값, lo80, hi80, lo95, hi95)
    degenerate: bool


def validate_plan_baseline(history: Sequence[tuple[str, int]], plan_monthly: Sequence[int]) -> PlanBaselineResult:
    """이력으로 다음 12개월 Baseline·예측구간을 만들고 계획과 비교한다.

    history: `(YYYY-MM, 천원 정수)`를 오래된 월부터 연속으로. 결측·중복 월은 `ValueError`, 6개월 미만은
    `InsufficientHistoryError`, 24개월 초과는 최근 24개월로 절단한다(t = 시작 월 기준 실제 월 간격).
    plan_monthly: 이력 마지막 월 다음 12개월의 계획(천원 정수). 이탈·클램프 월은 해당 달력 월(1~12)이다.

    Raises:
        InsufficientHistoryError: 이력 6개월 미만(`INSUFFICIENT_HISTORY`).
        ValueError: 월 형식·순서·결측·중복, 금액 비정수, 계획 월 수 오류.
    """
    last_ordinal, values = _parse_history(history)
    plan = _parse_plan(plan_monthly)
    base = _select_baseline(values)
    rows, clamped_idx = _clamp_rows(base.rows)
    labels = [_label(last_ordinal + k) for k in range(1, HORIZON_MONTHS + 1)]
    months = tuple(
        MonthlyBaseline(year_month=ym, month=int(ym[5:]), baseline=r[0], lo80=r[1], hi80=r[2], lo95=r[3], hi95=r[4])
        for ym, r in zip(labels, rows)
    )
    baseline_total = sum(m.baseline for m in months)
    plan_total = sum(plan)
    return PlanBaselineResult(
        model_type=base.model,
        used_history_months=len(values),
        adj_r2=base.adj_r2,
        damping_factor=base.damping,
        months=months,
        baseline_total=baseline_total,
        plan_total=plan_total,
        gap_rate=_gap_rate(plan_total, baseline_total),
        floor_clamped=bool(clamped_idx),
        clamped_months=tuple(months[i].month for i in clamped_idx),
        degenerate_band=base.degenerate,
        breach_80_months=tuple(m.month for m, p in zip(months, plan) if p < m.lo80 or p > m.hi80),
        breach_95_months=tuple(m.month for m, p in zip(months, plan) if p < m.lo95 or p > m.hi95),
        is_synthetic_data=True,
        synthetic_notice=DEFAULT_SYNTHETIC_NOTICE,
    )


def _ordinal(year_month: str) -> int:
    match = _YEAR_MONTH_RE.match(year_month) if isinstance(year_month, str) else None
    if match is None:
        raise ValueError(f"월 형식이 YYYY-MM이 아닙니다: {year_month!r}")
    return int(match[1]) * 12 + int(match[2]) - 1


def _label(ordinal: int) -> str:
    return f"{ordinal // 12:04d}-{ordinal % 12 + 1:02d}"


def _require_int(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("금액은 정수(천원)여야 합니다")
    return value


def _parse_history(history: Sequence[tuple[str, int]]) -> tuple[int, list[int]]:
    prev: int | None = None
    values: list[int] = []
    for year_month, value in history:
        ordinal = _ordinal(year_month)
        values.append(_require_int(value))
        if prev is not None and ordinal != prev + 1:
            if ordinal == prev:
                raise ValueError(f"중복 월: {year_month}")
            if ordinal < prev:
                raise ValueError(f"월 순서 오류(오래된 월부터): {year_month}")
            raise ValueError(f"결측 월: {_label(prev + 1)} 이후 {year_month}")
        prev = ordinal
    if prev is None or len(values) < MIN_HISTORY_MONTHS:
        raise InsufficientHistoryError(f"이력 {len(values)}개월: 최소 {MIN_HISTORY_MONTHS}개월이 필요합니다")
    return prev, values[-MAX_HISTORY_MONTHS:]


def _parse_plan(plan_monthly: Sequence[int]) -> list[int]:
    plan = [_require_int(v) for v in plan_monthly]
    if len(plan) != HORIZON_MONTHS:
        raise ValueError(f"계획은 {HORIZON_MONTHS}개월이어야 합니다(입력 {len(plan)}개월)")
    return plan


def _gap_rate(plan_total: int, baseline_total: int) -> Decimal | None:
    if baseline_total <= 0:
        return None
    return (Decimal(plan_total - baseline_total) / Decimal(baseline_total)).quantize(RATIO_QUANTUM, rounding=ROUND_HALF_UP)


def _clamp_rows(rows: list[tuple[int, ...]]) -> tuple[list[tuple[int, ...]], list[int]]:
    """음수 값을 0으로 하한하고 하한이 걸린 행 인덱스를 돌려준다."""
    clamped = [i for i, row in enumerate(rows) if min(row) < 0]
    return [tuple(max(0, v) for v in row) for row in rows], clamped


def _select_baseline(values: list[int]) -> _Baseline:
    n = len(values)
    if n >= FOURIER_MIN_MONTHS:
        attempt = _ols_baseline(values, True, FOURIER_MIN_ADJ_R2, PlanBaselineModel.OLS_TREND_FOURIER)
    elif n >= LINEAR_MIN_MONTHS:
        attempt = _ols_baseline(values, False, LINEAR_MIN_ADJ_R2, PlanBaselineModel.OLS_LINEAR_TREND)
    else:
        attempt = None
    return attempt or _fallback_baseline(values)


def _round_half_up(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _median(values: list[Decimal]) -> Decimal:
    ordered = sorted(values)
    mid = len(ordered) // 2
    return ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2


def _fallback_baseline(values: list[int]) -> _Baseline:
    """최근 6개월 중앙값 ± 1.5·MAD(80%) / 2.0·MAD(95%), 최소 폭 |중앙값|×5%."""
    tail = [Decimal(v) for v in values[-FALLBACK_WINDOW_MONTHS:]]
    median = _median(tail)
    mad = _median([abs(v - median) for v in tail])
    floor = abs(median) * MIN_BAND_RATIO
    w80, w95 = max(MAD_K_80 * mad, floor), max(MAD_K_95 * mad, floor)
    row = tuple(_round_half_up(v) for v in (median, median - w80, median + w80, median - w95, median + w95))
    return _Baseline(
        PlanBaselineModel.FALLBACK_6M_MEDIAN_MAD, None, None, [row] * HORIZON_MONTHS, median == 0 and mad == 0
    )


# ---------------------------------------------------------------------------
# OLS 내부 계산: `float` 허용 구간(비공개 함수 한정)
# ---------------------------------------------------------------------------
def _to_krw_thousand(x: float) -> int:
    """float → 천원 정수. 반올림 위로(2.5→3, -2.5→-3), 파이썬 `round()` 미사용."""
    value = float(x)
    if not np.isfinite(value):
        raise ValueError("유한하지 않은 값은 금액으로 바꿀 수 없습니다")
    return _round_half_up(Decimal(repr(value)))


def _design(t: Any, fourier: bool) -> Any:
    cols = [np.ones(len(t)), np.asarray(t, dtype=float)]
    if fourier:
        angle = 2 * np.pi * np.asarray(t, dtype=float) / SEASON_MONTHS
        cols += [np.sin(angle), np.cos(angle)]
    return np.column_stack(cols)


def _fit_ols(X: Any, y: Any) -> _Fit | None:
    """OLS 적합. 분산 0·계수행렬 랭크 부족·Adj R²가 유한하지 않으면 None(폴백 신호)."""
    n, p = X.shape
    if n <= p or np.linalg.matrix_rank(X) < p:
        return None
    sst = float(np.sum((y - y.mean()) ** 2))
    if sst == 0.0:
        return None
    pinv = np.linalg.pinv(X)
    beta = pinv @ y
    sse = float(np.sum((y - X @ beta) ** 2))
    adj_r2 = 1 - (sse / sst) * (n - 1) / (n - p)
    if not np.isfinite(adj_r2) or not np.all(np.isfinite(beta)):
        return None
    return _Fit(beta, pinv @ pinv.T, n - p, np.sqrt(sse / (n - p)), adj_r2)


def _forecast_rows(fit: _Fit, n: int, fourier: bool) -> list[tuple[int, int, int, int, int]]:
    """h=1..12 예측. 감쇠 (1-φ)·β1·h를 예측값·구간에 동일하게 평행 이동한다."""
    h = np.arange(1, HORIZON_MONTHS + 1)
    Xf = _design(n - 1 + h, fourier)
    mean = Xf @ fit.beta - float(1 - DEFAULT_DAMPING_FACTOR) * fit.beta[1] * h
    se = fit.sigma * np.sqrt(1 + np.einsum("ij,jk,ik->i", Xf, fit.cov_unit, Xf))
    half80 = stats.t.ppf(float(QUANTILE_80), fit.dof) * se
    half95 = stats.t.ppf(float(QUANTILE_95), fit.dof) * se
    return [
        tuple(_to_krw_thousand(v) for v in (m, m - a, m + a, m - b, m + b))
        for m, a, b in zip(mean, half80, half95)
    ]


def _ols_baseline(values: list[int], fourier: bool, threshold: Decimal, model: PlanBaselineModel) -> _Baseline | None:
    y = np.asarray(values, dtype=float)
    fit = _fit_ols(_design(np.arange(len(y)), fourier), y)
    # 임계 비교는 반올림 전 값으로 한다(0.4499…가 0.4500으로 올라 분기가 바뀌지 않게).
    if fit is None or Decimal(repr(float(fit.adj_r2))) < threshold:
        return None
    adj = Decimal(repr(float(fit.adj_r2))).quantize(RATIO_QUANTUM, rounding=ROUND_HALF_UP)
    return _Baseline(model, adj, DEFAULT_DAMPING_FACTOR, _forecast_rows(fit, len(y), fourier), False)
