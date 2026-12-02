"""F8 전용 산출물 모델 (contracts.py 미수정, 천원 StrictInt + 비율 Decimal)."""
from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt

from contracts import ApprovalStatus, ImpactNature, NonEmpty, ReasonTag, SheetType, YearMonth
from plan_thresholds import AlertLevel

GroupingMode = Literal["SEMANTIC_CLUSTER", "TAG_EXACT", "TEXT_EXACT"]


class CitationFootnote(BaseModel):
    """제언의 근거로 연결되는 소명 원문 각주."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    ref_id: NonEmpty
    doc_id: NonEmpty
    year_month: YearMonth
    org_id: NonEmpty
    org_name: NonEmpty
    account_code: NonEmpty
    account_name: NonEmpty
    evidence_quote: str
    normalized_cause: NonEmpty
    approval_status: ApprovalStatus


class MonthlyPlanActualPoint(BaseModel):
    """조직×계정의 단일 월 계획 대비 실적 추이 포인트 (천원 정수 + Decimal)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    year_month: YearMonth
    base_amount: StrictInt
    curr_amount: StrictInt
    gap_amount: StrictInt
    gap_rate: Decimal | None


class AccountBiasDiagnosis(BaseModel):
    """조직×계정의 계획 편향 및 분기·월별 배분 왜곡 정량 진단 (Decimal 전용).

    계절 진단은 회계연도 기준이다: 하키스틱·12월 집중 집행은 12개월 창 안에 1~12월이 모두 있는
    회계연도에서만, 1월 급감은 창 안의 최근 1월과 직전 회계연도 10~12월이 모두 있을 때만 계산한다.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    bias_pattern: Literal["CHRONIC_OVER_PLAN", "CHRONIC_UNDER_PLAN", "BALANCED"]
    q4_actual_share: Decimal | None = None
    q4_plan_share: Decimal | None = None
    q4_share_delta_pp: Decimal | None = None
    hockey_stick_alert: AlertLevel = "NONE"
    dec_flush_ratio: Decimal | None = None
    dec_flush_alert: AlertLevel = "NONE"
    jan_cliff_ratio: Decimal | None = None
    jan_cliff_alert: AlertLevel = "NONE"
    qualitative_flags: tuple[NonEmpty, ...] = ()


class AccountPlanActualTrend(BaseModel):
    """반복 원인 대상 조직×계정의 12개월 계획 대비 실적 추이 + 정상화 경상 체력 + 편향 진단."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    org_id: NonEmpty
    org_name: NonEmpty
    account_code: NonEmpty
    account_name: NonEmpty
    sheet_type: SheetType
    month_count: StrictInt = Field(ge=0)
    annual_base_amount: StrictInt
    annual_curr_amount: StrictInt
    annual_gap_amount: StrictInt
    annual_gap_rate: Decimal | None
    over_plan_months: StrictInt = Field(ge=0)
    under_plan_months: StrictInt = Field(ge=0)
    # 정상화 경상 체력 (일회성·시점차 갭 분리, 참고 기준선 전용 — 계획값 자동 수정 없음)
    one_off_gap_amount: StrictInt = 0
    timing_gap_amount: StrictInt = 0
    normalized_curr_amount: StrictInt
    normalized_gap_amount: StrictInt
    normalized_gap_rate: Decimal | None
    bias_diagnosis: AccountBiasDiagnosis
    monthly_points: tuple[MonthlyPlanActualPoint, ...]


class RecurringCauseRow(BaseModel):
    """연간 반복 사유 상위군 1행 (조직 × 계정 × 의미 군집 또는 사유 태그).

    누적 갭은 해당 월 조직×계정 셀 갭의 합이며 원인별 귀속 금액이 아니다.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    group_key: NonEmpty
    org_id: NonEmpty
    org_name: NonEmpty
    account_code: NonEmpty
    account_name: NonEmpty
    sheet_type: SheetType
    primary_tag: ReasonTag
    dominant_impact_nature: ImpactNature
    impact_nature_counts: dict[ImpactNature, StrictInt]
    repeat_month_count: StrictInt = Field(ge=1)
    months: tuple[YearMonth, ...]
    doc_count: StrictInt = Field(ge=1)
    cumulative_gap_amount: StrictInt
    cumulative_abs_gap_amount: StrictInt = Field(ge=0)
    grouping_mode: GroupingMode = "TAG_EXACT"
    citation_ids: tuple[NonEmpty, ...]
    cause_summaries: tuple[NonEmpty, ...]


class PlanAdviceItem(BaseModel):
    """근거 각주가 슬롯 바인딩된 내년 계획 제언 1건 (계획값 자동 수정 없음)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    group_key: NonEmpty
    org_id: NonEmpty
    org_name: NonEmpty
    account_code: NonEmpty
    account_name: NonEmpty
    primary_tag: ReasonTag
    dominant_impact_nature: ImpactNature
    advice_text: NonEmpty
    citation_ids: tuple[NonEmpty, ...]
    rendered_advice: NonEmpty
    auto_plan_modified: Literal[False] = False


class NextYearCalendarSummary(BaseModel):
    """차년도 연간 영업일수 증감 및 설·추석 명절 이동 요약 (100% Python · holidays)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    base_year: StrictInt
    next_year: StrictInt
    base_year_business_days: StrictInt = Field(ge=0)
    next_year_business_days: StrictInt = Field(ge=0)
    annual_business_days_diff: StrictInt
    shifted_months: tuple[StrictInt, ...] = ()
    lunar_shift_months: tuple[StrictInt, ...] = ()
    summary_note: NonEmpty


class AnnualPlanAdviceReport(BaseModel):
    """F8 최종 산출물: 연간 반복 원인 집계표 + 추이·경상 체력·편향 진단 + 차년도 캘린더 + 근거 각주 제언 + DB 검산 결과."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    start_month: YearMonth
    end_month: YearMonth
    window_months: tuple[YearMonth, ...]
    recurring_causes: tuple[RecurringCauseRow, ...]
    account_trends: tuple[AccountPlanActualTrend, ...]
    next_year_calendar: NextYearCalendarSummary
    advice_items: tuple[PlanAdviceItem, ...]
    citations: tuple[CitationFootnote, ...]
    used_fallback: bool
    db_verification_passed: bool
    db_verification_errors: tuple[str, ...] = ()
    markdown: str


class _PlanAdviceDraftItem(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    group_key: NonEmpty
    advice_text: NonEmpty
    citation_ids: list[NonEmpty] = Field(min_length=1)


class _PlanAdviceDraft(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    items: list[_PlanAdviceDraftItem] = Field(min_length=1)
