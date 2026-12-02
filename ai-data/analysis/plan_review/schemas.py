"""4.16.3(CELL-192) P3 `plan_review` 경계 스키마 (PR 1: Baseline, PR 2: Red Flags, PR 3: What-if).

규칙(`AGENTS.md` 3장 1번·4장):
- 금액은 천원 `int`, 비율은 `Decimal`로만 둔다. 이 파일에는 `float`을 쓰지 않는다.
- 연동(BE·FE) 확정 전이라 `contracts.py`는 수정하지 않고 이 파일에 고정한다. 확정 시 승격한다.
"""
from __future__ import annotations

from decimal import Decimal
from enum import Enum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, model_validator

from contracts import SheetType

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


class SyntheticMarkedModel(StrictPlanReviewModel):
    """합성 데이터 표시: `is_synthetic_data=True`이면 안내문이 비어 있으면 안 된다."""

    is_synthetic_data: StrictBool = True
    synthetic_notice: str = DEFAULT_SYNTHETIC_NOTICE

    @model_validator(mode="after")
    def _check_synthetic_notice(self) -> SyntheticMarkedModel:
        if self.is_synthetic_data and not self.synthetic_notice.strip():
            raise ValueError("합성 데이터 결과에는 synthetic_notice가 필요합니다")
        return self


class MonthlyBaseline(StrictPlanReviewModel):
    """예측 월 1건: 예측값과 80%·95% 예측구간(천원, 0 이상)."""

    year_month: YearMonthStr
    month: CalendarMonth
    baseline: StrictInt
    lo80: StrictInt
    hi80: StrictInt
    lo95: StrictInt
    hi95: StrictInt


class PlanBaselineResult(SyntheticMarkedModel):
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

    @model_validator(mode="after")
    def _check_total(self) -> PlanBaselineResult:
        if self.baseline_total != sum(m.baseline for m in self.months):
            raise ValueError("baseline_total은 월별 예측값의 합이어야 합니다")
        return self


# ---------------------------------------------------------------------------
# PR 2: Red Flags
# ---------------------------------------------------------------------------
AlertStage = Literal["AMBER", "RED"]  # 발동한 단계만 담는다(`plan_thresholds.AlertLevel`의 NONE 제외)
NonEmptyStr = Annotated[str, Field(min_length=1)]


class RedFlagCode(str, Enum):
    RF_01_REVENUE_SANDBAGGING = "RF-01_REVENUE_SANDBAGGING"
    RF_02_OPEX_PADDING = "RF-02_OPEX_PADDING"
    RF_03_HOCKEY_STICK = "RF-03_HOCKEY_STICK"  # gitleaks:allow (HOCKEY의 "KEY" 오탐, 비밀값 아님)
    RF_04_PY_ONEOFF_NOT_STRIPPED = "RF-04_PY_ONEOFF_NOT_STRIPPED"
    RF_05_CALENDAR_NOT_REFLECTED = "RF-05_CALENDAR_NOT_REFLECTED"
    RF_06_DEC_BUDGET_FLUSH = "RF-06_DEC_BUDGET_FLUSH"
    RF_07_JAN_CLIFF_RESET = "RF-07_JAN_CLIFF_RESET"
    RF_08_OPEX_FRONTLOADED = "RF-08_OPEX_FRONTLOADED"
    RF_09_REVENUE_VARCOST_DIVERGENCE = "RF-09_REVENUE_VARCOST_DIVERGENCE"
    RF_10_NO_FACT_BASIS = "RF-10_NO_FACT_BASIS"


class BasisType(str, Enum):
    """04 문서 §2.1 계획 근거 유형 7종(확정 사실 3 · 가정 4, RF-10 lite 부서 단위 입력).

    현재 개발문서·OpenAPI 양식에는 이 필드가 없으므로 운영 연동 시 PM 변경요청이 필요하다.
    """

    FACT_CONTRACT = "확정사실_계약수주"
    FACT_FIXED_COST = "확정사실_고정비감가"
    FACT_CALENDAR = "확정사실_캘린더제도"
    ASSUMPTION_DEMAND = "가정_수요물량"
    ASSUMPTION_PRICE = "가정_단가할인"
    ASSUMPTION_COST = "가정_비용집행"
    ASSUMPTION_MACRO = "가정_거시외부"


class RedFlagMetric(str, Enum):
    ANNUAL_GAP_RATE = "ANNUAL_GAP_RATE"  # (계획 − 기준선) / 기준선
    BELOW_BAND80_MONTHS = "BELOW_BAND80_MONTHS"
    BELOW_BAND95_MONTHS = "BELOW_BAND95_MONTHS"
    ABOVE_BAND80_MONTHS = "ABOVE_BAND80_MONTHS"
    ABOVE_BAND95_MONTHS = "ABOVE_BAND95_MONTHS"
    Q4_SHARE_DELTA_PP = "Q4_SHARE_DELTA_PP"  # 계획 Q4 비중 − 전년 실적 Q4 비중(%p)
    DEC_FLUSH_RATIO = "DEC_FLUSH_RATIO"  # 계획 12월 / 계획 1~11월 평균
    JAN_CLIFF_RATIO = "JAN_CLIFF_RATIO"  # 계획 1월 / 직전 10~12월 실적 평균
    YOY_GAP_PP = "YOY_GAP_PP"  # 비용 계정 YoY − 부서 매출 YoY(%p)
    PRIOR_YEAR_ONE_OFF_AMOUNT = "PRIOR_YEAR_ONE_OFF_AMOUNT"  # 천원
    STRIPPED_BASE = "STRIPPED_BASE"  # 전년 실적 합계 − 일회성(천원)
    FLAT_PLAN_SHIFT_MONTHS = "FLAT_PLAN_SHIFT_MONTHS"  # 계획이 평탄한데 이동 월이 있음(값 = 이동 월 수)
    UNADJUSTED_SHIFT_MONTHS = "UNADJUSTED_SHIFT_MONTHS"  # 비중이 전년과 0.1%p 미만 차이인 이동 월 수
    OPEX_H1_SHARE = "OPEX_H1_SHARE"
    REVENUE_H1_SHARE = "REVENUE_H1_SHARE"
    REVENUE_YOY = "REVENUE_YOY"  # 부서 매출 (계획 − 전년 실적) / 전년 실적
    ACCOUNT_YOY = "ACCOUNT_YOY"
    FACT_BASIS_COUNT = "FACT_BASIS_COUNT"  # RF-10 lite: 확정 사실(FACT_*) 근거 건수
    ASSUMPTION_BASIS_COUNT = "ASSUMPTION_BASIS_COUNT"  # RF-10 lite: 가정(ASSUMPTION_*) 근거 건수


class NotEvaluatedReason(str, Enum):
    INSUFFICIENT_HISTORY_6M = "INSUFFICIENT_HISTORY_6M"
    INSUFFICIENT_HISTORY_12M = "INSUFFICIENT_HISTORY_12M"
    NON_POSITIVE_DENOMINATOR = "NON_POSITIVE_DENOMINATOR"
    DEGENERATE_BAND = "DEGENERATE_BAND"
    MISSING_INPUT = "MISSING_INPUT"  # 전년 일회성 0, 변동비 계정 미지정, RF-10 근거 라벨 미입력
    NO_REVENUE_ACCOUNT = "NO_REVENUE_ACCOUNT"
    FIXED_COST_EXCLUDED = "FIXED_COST_EXCLUDED"  # RF-05: 고정비 OpEx는 평탄 배분이 정상이라 제외


class PlanReviewAccount(StrictPlanReviewModel):
    """계정 1개의 이력(`YYYY-MM`, 천원)과 계획 연도 1~12월 계획(천원).

    is_variable_cost: 변동비 계정 표시(RF-05·09, PR 3 What-if 매출 연동). 호출부가 계정 마스터에서 주입한다.
    prior_year_one_off_amount: 전년 `APPROVED` 소명 중 `ONE_OFF` OpEx 금액(>0)의 합(천원, RF-04·PR 3 `STRIP_ONEOFF`).
    """

    account_code: NonEmptyStr
    account_name: NonEmptyStr
    sheet_type: SheetType
    history: tuple[tuple[YearMonthStr, StrictInt], ...]
    plan_monthly: tuple[StrictInt, ...] = Field(min_length=HORIZON_MONTHS, max_length=HORIZON_MONTHS)
    is_variable_cost: StrictBool = False
    prior_year_one_off_amount: StrictInt = Field(default=0, ge=0)


class RedFlagEvidence(StrictPlanReviewModel):
    metric: RedFlagMetric
    value: Decimal
    level: AlertStage
    months: tuple[CalendarMonth, ...] = ()  # 해당 월이 있는 지표(RF-05)만 채운다


class RedFlagFinding(StrictPlanReviewModel):
    """account_code가 None이면 부서 단위 발견(RF-08·RF-10)이다."""

    code: RedFlagCode
    account_code: NonEmptyStr | None
    level: AlertStage
    evidence: tuple[RedFlagEvidence, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _check_level(self) -> RedFlagFinding:
        top = "RED" if any(e.level == "RED" for e in self.evidence) else "AMBER"
        if self.level != top:
            raise ValueError("발견 단계는 근거 중 가장 높은 단계여야 합니다")
        return self


class RedFlagNotEvaluated(StrictPlanReviewModel):
    """평가하지 못한 RF(일부 조건만 못 본 경우 포함). account_code가 None이면 부서 단위 사유다."""

    code: RedFlagCode
    account_code: NonEmptyStr | None
    reason: NotEvaluatedReason


class AccountRedFlagResult(StrictPlanReviewModel):
    """baseline이 None이면 이력 6개월 미만으로 Baseline을 만들지 못한 계정이다."""

    account_code: NonEmptyStr
    sheet_type: SheetType
    baseline: PlanBaselineResult | None
    findings: tuple[RedFlagFinding, ...]


class PlanRedFlagResult(SyntheticMarkedModel):
    """계정별 결과, 전체 발견 목록(RED 먼저, 같은 단계는 코드·입력 순, 부서 단위 포함), 미평가 목록."""

    accounts: tuple[AccountRedFlagResult, ...] = Field(min_length=1)
    findings: tuple[RedFlagFinding, ...]
    not_evaluated: tuple[RedFlagNotEvaluated, ...] = ()


# ---------------------------------------------------------------------------
# PR 3: What-if (계획값만 조정, 실적·PQ 분해 배제)
# ---------------------------------------------------------------------------
class WhatIfAction(str, Enum):
    PCT = "PCT"  # value = 퍼센트(예: -8.0)
    AMOUNT = "AMOUNT"  # value = 범위 전체 증감 천원 정수, 대상 셀에 계획 비례 배분
    SNAP_BAU = "SNAP_BAU"  # 범위 월을 Baseline 예측값으로
    STRIP_ONEOFF = "STRIP_ONEOFF"  # 비용 계정의 전년 일회성 금액을 범위 월에서 차감
    SMOOTH_HOCKEY_STICK = "SMOOTH_HOCKEY_STICK"  # 범위 합계 유지, 전년 월별 비중으로 재배분


class PlanDepartment(StrictPlanReviewModel):
    department_id: NonEmptyStr
    accounts: tuple[PlanReviewAccount, ...] = Field(min_length=1)
    basis_types: tuple[BasisType, ...] = ()  # 부서 차년도 계획 근거 유형 라벨(RF-10 lite)


class WhatIfAdjustment(StrictPlanReviewModel):
    """조정 1건. department_id·account_code가 None이면 각각 전사·해당 시트의 전 계정이 대상이다."""

    adjustment_id: NonEmptyStr
    department_id: NonEmptyStr | None = None
    sheet_type: SheetType
    account_code: NonEmptyStr | None = None
    months: tuple[CalendarMonth, ...] = tuple(range(1, HORIZON_MONTHS + 1))
    action: WhatIfAction
    value: Decimal | None = None
    auto_var_opex_link: StrictBool = False  # 매출 조정 시 전년 변동비율만큼 변동비 계정 연동

    @model_validator(mode="after")
    def _check_combination(self) -> WhatIfAdjustment:
        if not self.months or len(set(self.months)) != len(self.months):
            raise ValueError("months는 중복 없는 1개 이상의 월이어야 합니다")
        if self.action in (WhatIfAction.PCT, WhatIfAction.AMOUNT) and self.value is None:
            raise ValueError(f"{self.action.value}에는 value가 필요합니다")
        if self.action not in (WhatIfAction.PCT, WhatIfAction.AMOUNT) and self.value is not None:
            raise ValueError(f"{self.action.value}에는 value를 넣지 않습니다")
        if self.action is WhatIfAction.PCT and self.value <= Decimal(-100):
            raise ValueError("PCT는 -100% 초과여야 합니다")
        if self.action is WhatIfAction.AMOUNT and self.value != self.value.to_integral_value():
            raise ValueError("AMOUNT는 천원 정수여야 합니다")
        if self.action is WhatIfAction.STRIP_ONEOFF and self.sheet_type is not SheetType.OPEX:
            raise ValueError("STRIP_ONEOFF는 비용(OPEX) 계정에만 적용합니다")
        if self.auto_var_opex_link and self.sheet_type is not SheetType.REVENUE:
            raise ValueError("auto_var_opex_link는 매출 조정에만 켭니다")
        return self


class WhatIfAccountPlan(StrictPlanReviewModel):
    department_id: NonEmptyStr
    account_code: NonEmptyStr
    sheet_type: SheetType
    original_plan: tuple[StrictInt, ...]
    simulated_plan: tuple[StrictInt, ...]


class WhatIfTotals(StrictPlanReviewModel):
    """천원 합계와 영업이익률(영업이익 / 매출, 매출 ≤ 0이면 None)."""

    original_revenue: StrictInt
    simulated_revenue: StrictInt
    revenue_delta: StrictInt
    original_opex: StrictInt
    simulated_opex: StrictInt
    opex_delta: StrictInt
    original_operating_profit: StrictInt
    simulated_operating_profit: StrictInt
    operating_profit_delta: StrictInt
    original_opm: Decimal | None
    simulated_opm: Decimal | None


class RedFlagRef(StrictPlanReviewModel):
    code: RedFlagCode
    account_code: NonEmptyStr | None


class WhatIfDepartmentImpact(StrictPlanReviewModel):
    department_id: NonEmptyStr
    totals: WhatIfTotals
    resolved_flags: tuple[RedFlagRef, ...]  # 원안에 있고 조정안에 없는 RF
    introduced_flags: tuple[RedFlagRef, ...]  # 조정안에서 새로 생긴 RF


class WhatIfSkip(StrictPlanReviewModel):
    """적용하지 못한 조정. account_code가 None이면 부서 단위(변동비 연동 등)다."""

    adjustment_id: NonEmptyStr
    department_id: NonEmptyStr
    account_code: NonEmptyStr | None
    reason: NotEvaluatedReason


class PlanWhatIfResult(SyntheticMarkedModel):
    company: WhatIfTotals
    departments: tuple[WhatIfDepartmentImpact, ...]
    accounts: tuple[WhatIfAccountPlan, ...]
    original_monthly_operating_profit: tuple[StrictInt, ...]
    simulated_monthly_operating_profit: tuple[StrictInt, ...]
    skipped: tuple[WhatIfSkip, ...] = ()
