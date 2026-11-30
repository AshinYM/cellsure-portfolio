"""4.16.3(CELL-192) P3 `plan_review` 경계 스키마 (PR 1: Baseline).

규칙(`AGENTS.md` 3장 1번·4장):
- 금액은 천원 `int`, 비율은 `Decimal`로만 둔다. 이 파일에는 `float`을 쓰지 않는다.
- 연동(BE·FE) 확정 전이라 `contracts.py`는 수정하지 않고 이 파일에 고정한다. 확정 시 승격한다.
"""
from __future__ import annotations

from decimal import Decimal
from enum import Enum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, model_validator

DEFAULT_SYNTHETIC_NOTICE = "합성 데이터 기반 개발용 결과이며 실제 현업 수치가 아닙니다."
HORIZON_MONTHS = 12

CalendarMonth = Annotated[StrictInt, Field(ge=1, le=12)]
YearMonthStr = Annotated[str, Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]


class PlanBaselineModel(str, Enum):
    OLS_TREND_FOURIER = "OLS_TREND_FOURIER"
    OLS_LINEAR_TREND = "OLS_LINEAR_TREND"
    FALLBACK_6M_MEDIAN_MAD = "FALLBACK_6M_MEDIAN_MAD"


class StrictPlanReviewModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class MonthlyBaseline(StrictPlanReviewModel):
    """예측 월 1건: 예측값과 80%·95% 예측구간(천원, 0 이상)."""

    year_month: YearMonthStr
    month: CalendarMonth
    baseline: StrictInt
    lo80: StrictInt
    hi80: StrictInt
    lo95: StrictInt
    hi95: StrictInt


class PlanBaselineResult(StrictPlanReviewModel):
    """계획 적정성 Baseline 결과. 이탈 월은 달력 월(1~12) 정수 튜플이다."""

    model_type: PlanBaselineModel
    used_history_months: StrictInt
    adj_r2: Decimal | None
    damping_factor: Decimal | None
    months: tuple[MonthlyBaseline, ...] = Field(min_length=HORIZON_MONTHS, max_length=HORIZON_MONTHS)
    baseline_total: StrictInt
    plan_total: StrictInt
    gap_rate: Decimal | None
    floor_clamped: StrictBool
    clamped_months: tuple[CalendarMonth, ...]
    degenerate_band: StrictBool
    breach_80_months: tuple[CalendarMonth, ...]
    breach_95_months: tuple[CalendarMonth, ...]
    is_synthetic_data: StrictBool = True
    synthetic_notice: str = DEFAULT_SYNTHETIC_NOTICE

    @model_validator(mode="after")
    def _check_invariants(self) -> PlanBaselineResult:
        if self.baseline_total != sum(m.baseline for m in self.months):
            raise ValueError("baseline_total은 월별 예측값의 합이어야 합니다")
        if self.is_synthetic_data and not self.synthetic_notice.strip():
            raise ValueError("합성 데이터 결과에는 synthetic_notice가 필요합니다")
        return self
