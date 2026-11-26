"""F8 (CELL-208, WBS 4.16.1·4.16.2): 연간 반복 원인 정리 & 내년 계획 제언.

역할 분리 (수치·각주 환각 구조적 0%, 계획값 자동 수정 없음):
- 1년치(12개월) 갭 집계 · 정상화 경상 체력(일회성·시점차 분리) · 계획 편향/분기 쏠림 진단 ·
  반복 사유 상위군 추출(Chroma Vector DB 임베딩 의미 군집 연동 지원) · DB 수치 대조 검산:
  100% Python 결정론적 계산 (천원 `StrictInt` + 비율 `Decimal`, `float` 금지).
- 내년 계획 정성 제언 본문만 LLM(`llm_client.call_structured`)으로 생성하며,
  금액·비율·월수 등 숫자는 LLM에 전달하지 않는다.
- 각주 ID(`REF-nn`)는 LLM이 허용 목록에서만 선택하고, 최종 렌더링은 Python이 슬롯 바인딩한다.
- 사후 검증(1:1 키 매핑 · 각주 유효성 · 숫자 유출 · 금지 용어 · 자동 수정 금지) 실패 시
  최대 2회 재시도 후 결정론적 안전 템플릿으로 폴백한다.
"""
from __future__ import annotations

import json
import logging
import re
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from openai import OpenAIError
from pydantic import BaseModel, ConfigDict, Field, StrictInt, TypeAdapter

from contracts import (
    ApprovalStatus,
    ExplanationDoc,
    ExplanationMeta,
    ImpactNature,
    MonthlyPnl,
    NonEmpty,
    ReasonTag,
    SheetType,
    TaggingResult,
    YearMonth,
    gap_rate_of,
)
from gap_ranker_contrib import CALENDAR_SHIFT_DAYS, calendar_meta, shift_month, to_eok
from llm_client import LLMBudgetExceeded, LLMClient
from reason_tagger_cluster import DEFAULT_DISTANCE_THRESHOLD, _group_indices, _unit_vectors
from report_r_builder import FORBIDDEN_TERMS, RAW_NUMBER, SAFE_NON_NUMERIC_WORDS
from vector_store import ReasonVectorStore

logger = logging.getLogger(__name__)

MONTH_VALIDATOR = TypeAdapter(YearMonth)
WINDOW_MONTH_COUNT = 12
DEFAULT_TOP_N = 5
DEFAULT_MIN_REPEAT_MONTHS = 2
DEFAULT_MAX_VALIDATION_RETRIES = 2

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

NATURE_PRIORITY: tuple[ImpactNature, ...] = (
    ImpactNature.RECURRING,
    ImpactNature.TIMING,
    ImpactNature.ONE_OFF,
    ImpactNature.UNKNOWN,
)

AUTO_MODIFY_FORBIDDEN = re.compile(
    r"계획값\s*자동\s*수정|자동\s*수정\s*완료|자동\s*반영\s*완료|자동으로\s*(?:계획|예산)을?\s*(?:수정|변경|반영)",
    re.IGNORECASE,
)
CITATION_TAG_LEAK = re.compile(r"\[?\s*REF-\d+\s*\]?", re.IGNORECASE)

ADVICE_SYSTEM_PROMPT = """
한국 기업 경영기획실(FP&A)과 사업부 경영팀 양쪽의 차년도 경영계획 수립을 돕는 정성 제언 작성자다.
제공된 연간 반복 원인 상위군(조직·계정·사유 태그·지속성·갭 패턴·편향 및 배분 진단 플래그·정성 사유 요약·허용 근거 각주 목록)만 바탕으로,
각 항목(`group_key`)별로 내년 계획 수립 시 사업부의 합리적 편성 근거 정리와 기획실의 사전 검증 포인트에 모두 도움이 되는 실무 제언(1~2문장)과 근거 각주 ID(`citation_ids`)를 한국어로 작성한다.

필수 규칙:
1. 입력으로 받은 모든 `group_key`를 빠짐없이 1:1로 응답하고, 입력에 없는 `group_key`나 `citation_ids`를 지어내지 않는다.
2. `advice_text`에는 아라비아 숫자, 금액, 비율(%), 월/건수 숫자, 한글 배수·분수(두 배, 절반, 과반, 반토막 등), 각주 태그([REF-01] 등)를 절대 쓰지 않는다. (모든 수치와 추이 표는 Python이 별도 첨부한다.)
3. 계획값을 자동으로 수정하거나 특정 목표 금액·증감률을 지시하지 않는다. 사업부와 경영기획실이 협의·검토할 객관적 방향만 제언한다.
4. 지속성(`구조적_경상`·`시점차_이연`·`일회성`·`판단불가`)과 진단 플래그(만성 편향·연말 쏠림·연말 집중 집행·연초 급감)를 반영해 제언 성격을 구분한다:
   - 구조적_경상: 차년도 기준선·원가 구조·단가/인력 가정 재산정 검토
   - 시점차_이연: 월별 배분·분기 귀속 일정·이월 반영 기준 점검
   - 일회성: 정상화 경상 체력 기준 기저효과 제외 및 반복 가능성 재확인
   - 판단불가: 현업 추가 소명 및 원인 구체화 요청
5. 'KPI', '매출 총이익' 용어를 쓰지 않고, 주어진 소명 요약에 없는 사실이나 원인을 추측하지 않는다.
""".strip()

FALLBACK_ADVICE_BY_NATURE: dict[ImpactNature, str] = {
    ImpactNature.RECURRING: "반복되는 구조적 원인으로 확인되므로 차년도 기준선과 원가·단가 가정을 현업과 함께 재검토할 필요가 있습니다.",
    ImpactNature.TIMING: "시점차 및 이연 요인이 반복되므로 차년도 월별 배분과 분기 귀속 기준을 사전 점검할 필요가 있습니다.",
    ImpactNature.ONE_OFF: "일회성 요인이 반복 기재되었으므로 정상화 경상 체력을 기준으로 기저효과 제외 및 실질 반복 여부를 재확인할 필요가 있습니다.",
    ImpactNature.UNKNOWN: "원인 지속성이 명확하지 않으므로 차년도 계획 확정 전 현업의 상세 근거 확인과 보완 협의가 필요합니다.",
}


# ---------- F8 전용 계약 모델 (contracts.py 미수정) ----------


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
    """조직×계정의 계획 편향 및 분기·월별 배분 왜곡 정량 진단 (Decimal 전용)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    bias_pattern: Literal["CHRONIC_OVER_PLAN", "CHRONIC_UNDER_PLAN", "BALANCED"]
    q4_actual_share: Decimal | None = None
    q4_plan_share: Decimal | None = None
    q4_share_delta_pp: Decimal | None = None
    hockey_stick_alert: Literal["NONE", "AMBER", "RED"] = "NONE"
    dec_flush_ratio: Decimal | None = None
    dec_flush_alert: Literal["NONE", "AMBER", "RED"] = "NONE"
    jan_cliff_ratio: Decimal | None = None
    jan_cliff_alert: Literal["NONE", "AMBER", "RED"] = "NONE"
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
    """연간 반복 사유 상위군 1행 (조직 × 계정 × 의미 군집 또는 사유 태그)."""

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
    grouping_mode: Literal["SEMANTIC_CLUSTER", "TAG_EXACT"] = "TAG_EXACT"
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


# ---------- 내부 헬퍼: 12개월 집계 · 편향/쏠림 진단 · 정상화 경상 체력 ----------


def _build_window_months(end_month: str) -> tuple[str, ...]:
    validated = MONTH_VALIDATOR.validate_python(end_month)
    return tuple(shift_month(validated, -offset) for offset in range(WINDOW_MONTH_COUNT - 1, -1, -1))


def _build_next_year_calendar_summary(end_month: str) -> NextYearCalendarSummary:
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


def _index_pnl_by_cell(
    monthly_pnl: Sequence[MonthlyPnl],
    window_set: set[str],
) -> dict[tuple[str, str, str], MonthlyPnl]:
    index: dict[tuple[str, str, str], MonthlyPnl] = {}
    for row in monthly_pnl:
        if row.year_month in window_set:
            index[(row.org_id, row.account_code, row.year_month)] = row
    return index


def _dominant_nature(counts: Mapping[ImpactNature, int]) -> ImpactNature:
    return max(NATURE_PRIORITY, key=lambda nature: (counts.get(nature, 0), -NATURE_PRIORITY.index(nature)))


def _diagnose_account_bias(
    ordered_rows: Sequence[MonthlyPnl],
    *,
    over_months: int,
    under_months: int,
) -> AccountBiasDiagnosis:
    month_count = len(ordered_rows)
    sheet_type = ordered_rows[0].sheet_type

    bias_pattern: Literal["CHRONIC_OVER_PLAN", "CHRONIC_UNDER_PLAN", "BALANCED"] = "BALANCED"
    flags: list[str] = []
    if month_count >= BIAS_MIN_MONTHS:
        over_share = Decimal(over_months) / Decimal(month_count)
        under_share = Decimal(under_months) / Decimal(month_count)
        if over_share >= BIAS_SHARE_THRESHOLD:
            bias_pattern = "CHRONIC_OVER_PLAN"
            flags.append(
                "상습 비용 초과 패턴" if sheet_type is SheetType.OPEX else "보수적 매출 목표 편향"
            )
        elif under_share >= BIAS_SHARE_THRESHOLD:
            bias_pattern = "CHRONIC_UNDER_PLAN"
            flags.append(
                "예산 패딩 또는 미집행 편향" if sheet_type is SheetType.OPEX else "상습 매출 목표 미달 패턴"
            )

    # 분기 쏠림 (하키스틱: Q4 실적 비중 vs Q4 계획 비중)
    total_curr = sum(r.curr_amount for r in ordered_rows)
    total_base = sum(r.base_amount for r in ordered_rows)
    q4_rows = [r for r in ordered_rows if r.month in (10, 11, 12)]

    q4_actual_share: Decimal | None = None
    q4_plan_share: Decimal | None = None
    q4_delta_pp: Decimal | None = None
    hockey_alert: Literal["NONE", "AMBER", "RED"] = "NONE"

    if q4_rows and total_curr > 0 and total_base > 0:
        q4_actual_share = (Decimal(sum(r.curr_amount for r in q4_rows)) / Decimal(total_curr)).quantize(
            SHARE_QUANT, rounding=ROUND_HALF_UP
        )
        q4_plan_share = (Decimal(sum(r.base_amount for r in q4_rows)) / Decimal(total_base)).quantize(
            SHARE_QUANT, rounding=ROUND_HALF_UP
        )
        q4_delta_pp = ((q4_actual_share - q4_plan_share) * Decimal(100)).quantize(
            PP_QUANT, rounding=ROUND_HALF_UP
        )
        if q4_delta_pp >= HOCKEY_RED_PP:
            hockey_alert = "RED"
            flags.append("연말 분기 쏠림 경고")
        elif q4_delta_pp >= HOCKEY_AMBER_PP:
            hockey_alert = "AMBER"
            flags.append("연말 분기 쏠림 경향")

    # 12월 예산 털기 (OPEX 전용: 12월 실적 / 1~11월 월평균)
    dec_flush_ratio: Decimal | None = None
    dec_flush_alert: Literal["NONE", "AMBER", "RED"] = "NONE"
    if sheet_type is SheetType.OPEX:
        dec_rows = [r for r in ordered_rows if r.month == 12]
        non_dec_rows = [r for r in ordered_rows if r.month != 12]
        if dec_rows and non_dec_rows:
            non_dec_avg = Decimal(sum(r.curr_amount for r in non_dec_rows)) / Decimal(len(non_dec_rows))
            if non_dec_avg > 0:
                dec_avg = Decimal(sum(r.curr_amount for r in dec_rows)) / Decimal(len(dec_rows))
                dec_flush_ratio = (dec_avg / non_dec_avg).quantize(RATIO_QUANT, rounding=ROUND_HALF_UP)
                if dec_flush_ratio >= DEC_FLUSH_RED:
                    dec_flush_alert = "RED"
                    flags.append("연말 예산 집중 집행 경고")
                elif dec_flush_ratio >= DEC_FLUSH_AMBER:
                    dec_flush_alert = "AMBER"
                    flags.append("연말 예산 집중 집행 경향")

    # 1월 절벽 (1월 실적 / Q4 월평균)
    jan_cliff_ratio: Decimal | None = None
    jan_cliff_alert: Literal["NONE", "AMBER", "RED"] = "NONE"
    jan_rows = [r for r in ordered_rows if r.month == 1]
    if jan_rows and q4_rows:
        q4_avg = Decimal(sum(r.curr_amount for r in q4_rows)) / Decimal(len(q4_rows))
        if q4_avg > 0:
            jan_avg = Decimal(sum(r.curr_amount for r in jan_rows)) / Decimal(len(jan_rows))
            jan_cliff_ratio = (jan_avg / q4_avg).quantize(RATIO_QUANT, rounding=ROUND_HALF_UP)
            if jan_cliff_ratio <= JAN_CLIFF_RED:
                jan_cliff_alert = "RED"
                flags.append("연초 실적 급감 경고")
            elif jan_cliff_ratio <= JAN_CLIFF_AMBER:
                jan_cliff_alert = "AMBER"
                flags.append("연초 실적 급감 경향")

    return AccountBiasDiagnosis(
        bias_pattern=bias_pattern,
        q4_actual_share=q4_actual_share,
        q4_plan_share=q4_plan_share,
        q4_share_delta_pp=q4_delta_pp,
        hockey_stick_alert=hockey_alert,
        dec_flush_ratio=dec_flush_ratio,
        dec_flush_alert=dec_flush_alert,
        jan_cliff_ratio=jan_cliff_ratio,
        jan_cliff_alert=jan_cliff_alert,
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
        dominant = _dominant_nature(counts)
        if dominant is ImpactNature.ONE_OFF:
            one_off_gap += row.gap_amount
        elif dominant is ImpactNature.TIMING:
            timing_gap += row.gap_amount
    return one_off_gap, timing_gap


def _build_account_trend(
    org_id: str,
    account_code: str,
    rows: Sequence[MonthlyPnl],
    month_natures_by_cell: Mapping[tuple[str, str, str], Counter[ImpactNature]] | None = None,
) -> AccountPlanActualTrend:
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
        bias_diagnosis=_diagnose_account_bias(ordered, over_months=over_months, under_months=under_months),
        monthly_points=points,
    )


def _gap_pattern_label(trend: AccountPlanActualTrend | None, cumulative_gap: int) -> str:
    """LLM에 넘기는 순수 정성 갭 패턴 표현 (숫자 미포함)."""
    if trend is not None:
        if trend.annual_gap_amount == 0:
            return "계획 대비 균형"
        if trend.over_plan_months > 0 and trend.under_plan_months == 0:
            return "계획 대비 지속 초과"
        if trend.under_plan_months > 0 and trend.over_plan_months == 0:
            return "계획 대비 지속 미달"
        return "계획 대비 초과 우세" if trend.annual_gap_amount > 0 else "계획 대비 미달 우세"
    if cumulative_gap == 0:
        return "계획 대비 균형"
    return "계획 대비 초과 우세" if cumulative_gap > 0 else "계획 대비 미달 우세"


# ---------- Vector DB 조회 · 의미 군집화 연동 ----------


def _load_from_vector_store(
    vector_store: ReasonVectorStore,
    window_months: Sequence[str],
    existing_docs: Sequence[ExplanationDoc],
    existing_taggings: Sequence[TaggingResult],
) -> tuple[list[ExplanationDoc], list[TaggingResult], dict[str, list[float]]]:
    """Chroma에서 12개월 소명과 임베딩을 조회한다. 기존 전달된 docs/taggings가 있으면 우선 유지한다."""
    doc_by_id = {doc.doc_id: doc for doc in existing_docs}
    tag_by_id = {tag.doc_id: tag for tag in existing_taggings}
    embeddings_by_id: dict[str, list[float]] = {}

    for ym in window_months:
        for record in vector_store.get_by_year_month(ym):
            doc_id = record["id"]
            embeddings_by_id[doc_id] = list(record["embedding"])
            meta = record["metadata"]
            if doc_id not in doc_by_id:
                raw_tags = meta.get("raw_tags") or [meta["primary_tag"]]
                approval_raw = meta.get("approval_status", ApprovalStatus.APPROVED.value)
                doc_by_id[doc_id] = ExplanationDoc(
                    doc_id=doc_id,
                    text=record["document"],
                    metadata=ExplanationMeta(
                        org_id=meta["org_id"],
                        org_name=meta["org_name"],
                        account_code=meta["account_code"],
                        sheet_type=SheetType(meta["sheet_type"]),
                        year_month=meta["year_month"],
                        gap_amount=int(meta["gap_amount"]),
                        tags=list(raw_tags),
                        approval_status=ApprovalStatus(approval_raw),
                    ),
                )
            if doc_id not in tag_by_id:
                primary_tag = ReasonTag(meta["primary_tag"])
                impact_nature = ImpactNature(meta["impact_nature"])
                tag_by_id[doc_id] = TaggingResult(
                    doc_id=doc_id,
                    evidence_quote=record["document"],
                    normalized_cause=record["document"],
                    primary_tag=primary_tag,
                    secondary_tags=(),
                    impact_nature=impact_nature,
                    needs_followup=False,
                    followup_reason=None,
                )

    return list(doc_by_id.values()), list(tag_by_id.values()), embeddings_by_id


def _group_account_pairs(
    org_id: str,
    account_code: str,
    pairs: Sequence[tuple[ExplanationDoc, TaggingResult]],
    embeddings_by_id: Mapping[str, Sequence[float]],
    semantic_distance_threshold: float,
) -> list[tuple[str, ReasonTag, Literal["SEMANTIC_CLUSTER", "TAG_EXACT"], list[tuple[ExplanationDoc, TaggingResult]]]]:
    """같은 조직×계정 소명들을 임베딩 의미 군집(가능 시) 또는 태그 일치로 묶는다."""
    ordered = sorted(pairs, key=lambda p: (p[0].metadata.year_month, p[0].doc_id))
    has_all_embeddings = bool(embeddings_by_id) and all(doc.doc_id in embeddings_by_id for doc, _ in ordered)

    if has_all_embeddings and len(ordered) >= 2:
        raw_vecs = [embeddings_by_id[doc.doc_id] for doc, _ in ordered]
        unit_vecs = _unit_vectors(raw_vecs, mean_center=False)
        clusters = _group_indices(unit_vecs, semantic_distance_threshold)
        results: list[tuple[str, ReasonTag, Literal["SEMANTIC_CLUSTER", "TAG_EXACT"], list[tuple[ExplanationDoc, TaggingResult]]]] = []
        # 결정론적 cluster_idx 부여를 위해 (최초 월, 최초 doc_id) 순으로 정렬
        clusters.sort(key=lambda idxs: (ordered[idxs[0]][0].metadata.year_month, ordered[idxs[0]][0].doc_id))
        for idx, member_indices in enumerate(clusters, 1):
            members = [ordered[i] for i in sorted(member_indices)]
            tag_counts = Counter(tag.primary_tag for _, tag in members)
            dominant_tag = sorted(tag_counts.items(), key=lambda kv: (-kv[1], kv[0].name))[0][0]
            group_key = f"{org_id}|{account_code}|{dominant_tag.name}|C{idx:02d}"
            results.append((group_key, dominant_tag, "SEMANTIC_CLUSTER", members))
        return results

    # Fallback: 태그 정확 일치 그룹핑
    by_tag: dict[ReasonTag, list[tuple[ExplanationDoc, TaggingResult]]] = defaultdict(list)
    for pair in ordered:
        by_tag[pair[1].primary_tag].append(pair)
    return [
        (f"{org_id}|{account_code}|{tag.name}", tag, "TAG_EXACT", members)
        for tag, members in sorted(by_tag.items(), key=lambda kv: kv[0].name)
    ]


def _extract_recurring_causes(
    *,
    monthly_pnl: Sequence[MonthlyPnl],
    explanations: Sequence[ExplanationDoc],
    taggings: Sequence[TaggingResult],
    window_months: tuple[str, ...],
    top_n: int,
    min_repeat_months: int,
    include_unapproved: bool,
    embeddings_by_id: Mapping[str, Sequence[float]],
    semantic_distance_threshold: float,
) -> tuple[tuple[RecurringCauseRow, ...], tuple[AccountPlanActualTrend, ...], tuple[CitationFootnote, ...]]:
    window_set = set(window_months)
    pnl_by_cell = _index_pnl_by_cell(monthly_pnl, window_set)
    pnl_by_account: dict[tuple[str, str], list[MonthlyPnl]] = defaultdict(list)
    for row in monthly_pnl:
        if row.year_month in window_set:
            pnl_by_account[(row.org_id, row.account_code)].append(row)

    tags_by_doc = {tag.doc_id: tag for tag in taggings}

    # 승인·윈도우 필터 통과 소명을 조직×계정별로 수집 + 월별 지속성 집계(정상화 경상 체력 계산용)
    by_account_pairs: dict[tuple[str, str], list[tuple[ExplanationDoc, TaggingResult]]] = defaultdict(list)
    month_natures_by_cell: dict[tuple[str, str, str], Counter[ImpactNature]] = defaultdict(Counter)

    for doc in explanations:
        meta = doc.metadata
        if meta.year_month not in window_set:
            continue
        if not include_unapproved and meta.approval_status is not ApprovalStatus.APPROVED:
            continue
        tag = tags_by_doc.get(doc.doc_id)
        if tag is None:
            continue
        by_account_pairs[(meta.org_id, meta.account_code)].append((doc, tag))
        month_natures_by_cell[(meta.org_id, meta.account_code, meta.year_month)][tag.impact_nature] += 1

    candidates: list[
        tuple[
            int,
            int,
            str,
            ReasonTag,
            Literal["SEMANTIC_CLUSTER", "TAG_EXACT"],
            list[tuple[ExplanationDoc, TaggingResult]],
            tuple[str, ...],
            int,
            int,
        ]
    ] = []

    for (org_id, account_code), pairs in sorted(by_account_pairs.items()):
        groups = _group_account_pairs(
            org_id, account_code, pairs, embeddings_by_id, semantic_distance_threshold,
        )
        for group_key, primary_tag, grouping_mode, ordered_pairs in groups:
            distinct_months = tuple(sorted({doc.metadata.year_month for doc, _ in ordered_pairs}))
            if len(distinct_months) < min_repeat_months:
                continue

            cum_gap = 0
            cum_abs_gap = 0
            for ym in distinct_months:
                cell = pnl_by_cell.get((org_id, account_code, ym))
                if cell is not None:
                    month_gap = cell.gap_amount
                else:
                    month_docs = [doc for doc, _ in ordered_pairs if doc.metadata.year_month == ym]
                    month_gap = month_docs[0].metadata.gap_amount
                cum_gap += month_gap
                cum_abs_gap += abs(month_gap)

            candidates.append(
                (
                    len(distinct_months),
                    cum_abs_gap,
                    group_key,
                    primary_tag,
                    grouping_mode,
                    ordered_pairs,
                    distinct_months,
                    cum_gap,
                    cum_abs_gap,
                )
            )

    candidates.sort(key=lambda item: (-item[0], -item[1], item[2]))
    selected = candidates[:top_n]

    citations: list[CitationFootnote] = []
    recurring_rows: list[RecurringCauseRow] = []
    ref_counter = 0

    for _, _, group_key, primary_tag, grouping_mode, ordered_pairs, distinct_months, cum_gap, cum_abs_gap in selected:
        first_doc, _ = ordered_pairs[0]
        org_id = first_doc.metadata.org_id
        org_name = first_doc.metadata.org_name
        account_code = first_doc.metadata.account_code
        sheet_type = first_doc.metadata.sheet_type

        account_pnl_rows = pnl_by_account.get((org_id, account_code), [])
        account_name = account_pnl_rows[0].account_name if account_pnl_rows else account_code

        nature_counter = Counter(tag.impact_nature for _, tag in ordered_pairs)
        dominant = _dominant_nature(nature_counter)
        nature_dict = {nature: nature_counter[nature] for nature in NATURE_PRIORITY if nature_counter[nature]}

        group_ref_ids: list[str] = []
        seen_causes: list[str] = []
        for doc, tag in ordered_pairs:
            ref_counter += 1
            ref_id = f"REF-{ref_counter:02d}"
            group_ref_ids.append(ref_id)
            citations.append(
                CitationFootnote(
                    ref_id=ref_id,
                    doc_id=doc.doc_id,
                    year_month=doc.metadata.year_month,
                    org_id=org_id,
                    org_name=org_name,
                    account_code=account_code,
                    account_name=account_name,
                    evidence_quote=tag.evidence_quote,
                    normalized_cause=tag.normalized_cause,
                    approval_status=doc.metadata.approval_status,
                )
            )
            if tag.normalized_cause not in seen_causes:
                seen_causes.append(tag.normalized_cause)

        recurring_rows.append(
            RecurringCauseRow(
                group_key=group_key,
                org_id=org_id,
                org_name=org_name,
                account_code=account_code,
                account_name=account_name,
                sheet_type=sheet_type,
                primary_tag=primary_tag,
                dominant_impact_nature=dominant,
                impact_nature_counts=nature_dict,
                repeat_month_count=len(distinct_months),
                months=distinct_months,
                doc_count=len(ordered_pairs),
                cumulative_gap_amount=cum_gap,
                cumulative_abs_gap_amount=cum_abs_gap,
                grouping_mode=grouping_mode,
                citation_ids=tuple(group_ref_ids),
                cause_summaries=tuple(seen_causes),
            )
        )

    trends: list[AccountPlanActualTrend] = []
    seen_accounts: set[tuple[str, str]] = set()
    for row in recurring_rows:
        acct_key = (row.org_id, row.account_code)
        if acct_key in seen_accounts:
            continue
        seen_accounts.add(acct_key)
        rows = pnl_by_account.get(acct_key)
        if rows:
            trends.append(_build_account_trend(row.org_id, row.account_code, rows, month_natures_by_cell))

    return tuple(recurring_rows), tuple(trends), tuple(citations)


# ---------- 사후 검증 & LLM 정성 제언 생성 ----------


def _check_clean_advice_text(text: str) -> str:
    cleaned = " ".join(text.split())
    if not cleaned:
        raise ValueError("INVALID_ADVICE: 빈 제언 문장")
    if CITATION_TAG_LEAK.search(cleaned):
        raise ValueError("CITATION_TAG_LEAK: advice_text 안에 각주 태그가 직접 포함됨")
    if FORBIDDEN_TERMS.search(cleaned):
        raise ValueError("FORBIDDEN_TERM: 금지 용어(KPI/매출 총이익) 포함")
    if AUTO_MODIFY_FORBIDDEN.search(cleaned):
        raise ValueError("AUTO_MODIFY_FORBIDDEN: 계획값 자동 수정 표현 포함")
    sanitized = SAFE_NON_NUMERIC_WORDS.sub("", cleaned)
    if RAW_NUMBER.search(sanitized):
        raise ValueError("RAW_NUMBER_LEAK: 제언 본문에 숫자/비율 표현 유출")
    return cleaned


def verify_advice_draft(
    draft: _PlanAdviceDraft,
    recurring_causes: Sequence[RecurringCauseRow],
) -> tuple[PlanAdviceItem, ...]:
    """LLM 초안의 1:1 키 매핑 · 각주 유효성 · 숫자 유출 · 금지 용어를 검증한다."""
    expected_keys = [row.group_key for row in recurring_causes]
    row_by_key = {row.group_key: row for row in recurring_causes}
    draft_keys = [item.group_key for item in draft.items]

    if len(draft_keys) != len(set(draft_keys)) or set(draft_keys) != set(expected_keys):
        raise ValueError("KEY_MISMATCH: 입력 group_key와 응답 group_key가 1:1로 일치하지 않음")

    draft_by_key = {item.group_key: item for item in draft.items}
    verified: list[PlanAdviceItem] = []

    for key in expected_keys:
        row = row_by_key[key]
        item = draft_by_key[key]
        advice_text = _check_clean_advice_text(item.advice_text)

        allowed_refs = set(row.citation_ids)
        dedup_refs: list[str] = []
        for ref_id in item.citation_ids:
            if ref_id not in allowed_refs:
                raise ValueError(f"INVALID_CITATION: 허용되지 않은 각주 ID({ref_id})")
            if ref_id not in dedup_refs:
                dedup_refs.append(ref_id)
        if not dedup_refs:
            raise ValueError("INVALID_CITATION: 근거 각주 ID가 비어 있음")

        rendered = f"{advice_text} [{', '.join(dedup_refs)}]"
        verified.append(
            PlanAdviceItem(
                group_key=row.group_key,
                org_id=row.org_id,
                org_name=row.org_name,
                account_code=row.account_code,
                account_name=row.account_name,
                primary_tag=row.primary_tag,
                dominant_impact_nature=row.dominant_impact_nature,
                advice_text=advice_text,
                citation_ids=tuple(dedup_refs),
                rendered_advice=rendered,
            )
        )
    return tuple(verified)


def _fallback_advice_items(recurring_causes: Sequence[RecurringCauseRow]) -> tuple[PlanAdviceItem, ...]:
    items: list[PlanAdviceItem] = []
    for row in recurring_causes:
        base_text = FALLBACK_ADVICE_BY_NATURE[row.dominant_impact_nature]
        rendered = f"{base_text} [{', '.join(row.citation_ids)}]"
        items.append(
            PlanAdviceItem(
                group_key=row.group_key,
                org_id=row.org_id,
                org_name=row.org_name,
                account_code=row.account_code,
                account_name=row.account_name,
                primary_tag=row.primary_tag,
                dominant_impact_nature=row.dominant_impact_nature,
                advice_text=base_text,
                citation_ids=row.citation_ids,
                rendered_advice=rendered,
            )
        )
    return tuple(items)


def _generate_advice_items(
    recurring_causes: Sequence[RecurringCauseRow],
    account_trends: Sequence[AccountPlanActualTrend],
    citations: Sequence[CitationFootnote],
    llm_client: LLMClient | None,
    max_retries: int,
) -> tuple[tuple[PlanAdviceItem, ...], bool]:
    if not recurring_causes:
        return (), False
    if llm_client is None:
        return _fallback_advice_items(recurring_causes), True

    trend_by_acct = {(t.org_id, t.account_code): t for t in account_trends}
    citation_by_id = {c.ref_id: c for c in citations}

    # 숫자(금액·비율·월수·건수)를 일절 포함하지 않는 순수 정성 페이로드만 구성
    payload = {
        "recurring_causes": [
            {
                "group_key": row.group_key,
                "org_name": row.org_name,
                "account_name": row.account_name,
                "primary_tag": row.primary_tag.value,
                "dominant_impact_nature": row.dominant_impact_nature.value,
                "gap_pattern": _gap_pattern_label(
                    trend_by_acct.get((row.org_id, row.account_code)),
                    row.cumulative_gap_amount,
                ),
                "diagnostic_flags": list(
                    trend_by_acct[(row.org_id, row.account_code)].bias_diagnosis.qualitative_flags
                )
                if (row.org_id, row.account_code) in trend_by_acct
                else [],
                "cause_summaries": list(row.cause_summaries),
                "allowed_citations": [
                    {
                        "ref_id": ref_id,
                        "summary": citation_by_id[ref_id].normalized_cause,
                    }
                    for ref_id in row.citation_ids
                ],
            }
            for row in recurring_causes
        ]
    }
    prompt = json.dumps(payload, ensure_ascii=False)
    feedback = ""

    for _ in range(max_retries + 1):
        try:
            draft = llm_client.call_structured(
                prompt + feedback,
                _PlanAdviceDraft,
                system_prompt=ADVICE_SYSTEM_PROMPT,
            )
            verified = verify_advice_draft(draft, recurring_causes)
            return verified, False
        except (LLMBudgetExceeded, OpenAIError, RuntimeError) as exc:
            logger.warning("F8 LLM 호출 실패(%s) → 안전 템플릿 폴백", type(exc).__name__)
            break
        except ValueError as exc:
            code = str(exc).partition(":")[0]
            logger.warning("F8 초안 사후 검증 실패(%s)", code)
            feedback = (
                f"\n이전 초안 검증 오류: {code}. "
                "입력 group_key와 1:1 일치시키고, advice_text에서 숫자·각주 태그·금지 용어를 제거한 뒤 "
                "허용된 citation_ids만 선택해 다시 작성한다."
            )

    return _fallback_advice_items(recurring_causes), True


# ---------- DB 수치 대조 검산 & Markdown 렌더링 ----------


def verify_advice_against_db(
    report: AnnualPlanAdviceReport,
    monthly_pnl: Sequence[MonthlyPnl],
) -> tuple[bool, tuple[str, ...]]:
    """리포트의 집계표·추이표·정상화 경상 체력 숫자가 원본 `monthly_pnl`과 일치하는지 검산한다."""
    errors: list[str] = []
    window_set = set(report.window_months)
    pnl_by_cell = _index_pnl_by_cell(monthly_pnl, window_set)
    pnl_by_account: dict[tuple[str, str], list[MonthlyPnl]] = defaultdict(list)
    for row in monthly_pnl:
        if row.year_month in window_set:
            pnl_by_account[(row.org_id, row.account_code)].append(row)

    for trend in report.account_trends:
        acct_key = (trend.org_id, trend.account_code)
        source_rows = pnl_by_account.get(acct_key)
        if not source_rows:
            errors.append(f"TREND_MISSING_SOURCE:{trend.org_id}|{trend.account_code}")
            continue
        expected = _build_account_trend(trend.org_id, trend.account_code, source_rows)
        if trend.month_count != expected.month_count:
            errors.append(f"TREND_MONTH_COUNT_MISMATCH:{trend.org_id}|{trend.account_code}")
        if trend.annual_base_amount != expected.annual_base_amount:
            errors.append(f"TREND_BASE_MISMATCH:{trend.org_id}|{trend.account_code}")
        if trend.annual_curr_amount != expected.annual_curr_amount:
            errors.append(f"TREND_CURR_MISMATCH:{trend.org_id}|{trend.account_code}")
        if trend.annual_gap_amount != expected.annual_gap_amount:
            errors.append(f"TREND_GAP_MISMATCH:{trend.org_id}|{trend.account_code}")
        if trend.annual_gap_rate != expected.annual_gap_rate:
            errors.append(f"TREND_RATE_MISMATCH:{trend.org_id}|{trend.account_code}")
        if trend.over_plan_months != expected.over_plan_months or trend.under_plan_months != expected.under_plan_months:
            errors.append(f"TREND_DIRECTION_MONTHS_MISMATCH:{trend.org_id}|{trend.account_code}")
        if trend.monthly_points != expected.monthly_points:
            errors.append(f"TREND_MONTHLY_POINTS_MISMATCH:{trend.org_id}|{trend.account_code}")
        # 정상화 경상 체력 산식 일관성 검산
        expected_norm_curr = trend.annual_curr_amount - trend.one_off_gap_amount - trend.timing_gap_amount
        expected_norm_gap = expected_norm_curr - trend.annual_base_amount
        if trend.normalized_curr_amount != expected_norm_curr:
            errors.append(f"TREND_NORMALIZED_CURR_MISMATCH:{trend.org_id}|{trend.account_code}")
        if trend.normalized_gap_amount != expected_norm_gap:
            errors.append(f"TREND_NORMALIZED_GAP_MISMATCH:{trend.org_id}|{trend.account_code}")
        if trend.normalized_gap_rate != gap_rate_of(trend.annual_base_amount, expected_norm_gap):
            errors.append(f"TREND_NORMALIZED_RATE_MISMATCH:{trend.org_id}|{trend.account_code}")

    for cause in report.recurring_causes:
        cells = [pnl_by_cell.get((cause.org_id, cause.account_code, ym)) for ym in cause.months]
        if all(cell is not None for cell in cells):
            expected_gap = sum(cell.gap_amount for cell in cells if cell is not None)
            expected_abs = sum(abs(cell.gap_amount) for cell in cells if cell is not None)
            if cause.cumulative_gap_amount != expected_gap:
                errors.append(f"CAUSE_GAP_MISMATCH:{cause.group_key}")
            if cause.cumulative_abs_gap_amount != expected_abs:
                errors.append(f"CAUSE_ABS_GAP_MISMATCH:{cause.group_key}")

    return len(errors) == 0, tuple(errors)


def _format_eok(krw_thousand: int, *, signed: bool = False) -> str:
    value = to_eok(krw_thousand)
    return f"{value:+,.2f}억원" if signed else f"{value:,.2f}억원"


def _format_rate(rate: Decimal | None) -> str:
    return "해당 없음" if rate is None else f"{rate:+.2%}"


def render_markdown(report: AnnualPlanAdviceReport) -> str:
    """연간 반복 원인 집계표 · 정상화 경상 체력 및 편향 진단 · 근거 각주 제언 · 원문 각주를 Markdown으로 렌더링한다."""
    lines: list[str] = [
        f"# 연간 반복 원인 정리 및 차년도 계획 제언 ({report.start_month} ~ {report.end_month})",
        "",
        "> 본 리포트의 모든 수치는 DB/코드 집계 결과이며, **차년도 계획값은 자동 수정하지 않습니다.**",
        "",
        "## 1. 연간 반복 원인 상위군 집계표",
    ]
    if not report.recurring_causes:
        lines.append("- 집계 기간 내 반복 기준을 충족하는 소명 사유가 없습니다.")
    else:
        lines.extend([
            "| 순위 | 조직 | 계정 | 사유 태그 | 대표 지속성 | 군집 방식 | 반복 월수 | 누적 갭(억원) | 절대 갭 합계(억원) | 근거 각주 |",
            "| :---: | :--- | :--- | :--- | :--- | :---: | :---: | :---: | :---: | :--- |",
        ])
        for idx, row in enumerate(report.recurring_causes, 1):
            refs = ", ".join(row.citation_ids)
            mode_label = "의미 군집" if row.grouping_mode == "SEMANTIC_CLUSTER" else "태그 일치"
            lines.append(
                f"| {idx} | {row.org_name} | {row.account_name} | {row.primary_tag.value} | "
                f"{row.dominant_impact_nature.value} | {mode_label} | {row.repeat_month_count}개월 | "
                f"{_format_eok(row.cumulative_gap_amount, signed=True)} | "
                f"{_format_eok(row.cumulative_abs_gap_amount)} | {refs} |"
            )

    lines.extend(["", "## 2. 대상 조직·계정 계획 대비 실적 추이 및 경상 체력·편향 진단 (12개월 누적)"])
    if not report.account_trends:
        lines.append("- 해당 조직·계정의 월별 손익 추이 데이터가 없습니다.")
    else:
        lines.extend([
            "| 조직 | 계정 | 연간 계획 | 연간 실적 | 연간 갭 (괴리율) | 정상화 경상 실적 (일회성·시점차 제외) | 진단 플래그 |",
            "| :--- | :--- | :---: | :---: | :---: | :---: | :--- |",
        ])
        for trend in report.account_trends:
            diag = ", ".join(trend.bias_diagnosis.qualitative_flags) or "특이 편향 없음"
            lines.append(
                f"| {trend.org_name} | {trend.account_name} | "
                f"{_format_eok(trend.annual_base_amount)} | {_format_eok(trend.annual_curr_amount)} | "
                f"{_format_eok(trend.annual_gap_amount, signed=True)} ({_format_rate(trend.annual_gap_rate)}) | "
                f"{_format_eok(trend.normalized_curr_amount)} ({_format_rate(trend.normalized_gap_rate)}) | {diag} |"
            )

    lines.extend([
        "",
        "## 3. 차년도 캘린더·영업일수 변동 참고 (월별 배분용)",
        f"- {report.next_year_calendar.summary_note}",
    ])

    lines.extend(["", "## 4. 차년도 경영계획 제언 (근거 각주 포함)"])
    if not report.advice_items:
        lines.append("- 반복 원인이 없어 제언을 생성하지 않았습니다.")
    else:
        for item in report.advice_items:
            lines.append(
                f"- **{item.org_name} · {item.account_name} ({item.primary_tag.value} / {item.dominant_impact_nature.value}):** "
                f"{item.rendered_advice}"
            )

    lines.extend(["", "## 5. 근거 각주 원문 목록"])
    if not report.citations:
        lines.append("- 참조된 소명 각주가 없습니다.")
    else:
        for citation in report.citations:
            quote = citation.evidence_quote.strip() or citation.normalized_cause
            lines.append(
                f"- **[{citation.ref_id}]** `{citation.doc_id}` ({citation.year_month}, "
                f"{citation.org_name} · {citation.account_name}): {quote}"
            )

    status_label = "통과" if report.db_verification_passed else f"실패 ({', '.join(report.db_verification_errors)})"
    lines.extend(["", "---", f"- DB 수치 대조 검산: **{status_label}**"])
    return "\n".join(lines)


# ---------- 공개 진입점 1개 ----------


def generate_next_year_plan_advice(
    monthly_pnl: Sequence[MonthlyPnl],
    explanations: Sequence[ExplanationDoc] = (),
    taggings: Sequence[TaggingResult] = (),
    *,
    end_month: YearMonth,
    top_n: int = DEFAULT_TOP_N,
    min_repeat_months: int = DEFAULT_MIN_REPEAT_MONTHS,
    include_unapproved: bool = False,
    vector_store: ReasonVectorStore | None = None,
    semantic_distance_threshold: float = DEFAULT_DISTANCE_THRESHOLD,
    llm_client: LLMClient | None = None,
    max_retries: int = DEFAULT_MAX_VALIDATION_RETRIES,
) -> AnnualPlanAdviceReport:
    """F8 공개 함수: 최근 12개월 반복 원인 집계표 + 경상 체력/편향 진단 + 근거 각주 포함 내년 계획 제언을 생성한다."""
    if top_n <= 0:
        raise ValueError("top_n은 1 이상이어야 합니다")
    if min_repeat_months <= 0:
        raise ValueError("min_repeat_months는 1 이상이어야 합니다")
    if max_retries < 0:
        raise ValueError("max_retries는 0 이상이어야 합니다")
    if not (0.0 < semantic_distance_threshold <= 2.0):
        raise ValueError("semantic_distance_threshold는 (0, 2] 범위여야 합니다")

    window_months = _build_window_months(end_month)

    embeddings_by_id: dict[str, list[float]] = {}
    resolved_docs: Sequence[ExplanationDoc] = explanations
    resolved_tags: Sequence[TaggingResult] = taggings
    if vector_store is not None:
        resolved_docs, resolved_tags, embeddings_by_id = _load_from_vector_store(
            vector_store, window_months, explanations, taggings,
        )

    recurring_causes, account_trends, citations = _extract_recurring_causes(
        monthly_pnl=monthly_pnl,
        explanations=resolved_docs,
        taggings=resolved_tags,
        window_months=window_months,
        top_n=top_n,
        min_repeat_months=min_repeat_months,
        include_unapproved=include_unapproved,
        embeddings_by_id=embeddings_by_id,
        semantic_distance_threshold=semantic_distance_threshold,
    )
    advice_items, used_fallback = _generate_advice_items(
        recurring_causes=recurring_causes,
        account_trends=account_trends,
        citations=citations,
        llm_client=llm_client,
        max_retries=max_retries,
    )

    next_year_calendar = _build_next_year_calendar_summary(window_months[-1])
    preliminary = AnnualPlanAdviceReport(
        start_month=window_months[0],
        end_month=window_months[-1],
        window_months=window_months,
        recurring_causes=recurring_causes,
        account_trends=account_trends,
        next_year_calendar=next_year_calendar,
        advice_items=advice_items,
        citations=citations,
        used_fallback=used_fallback,
        db_verification_passed=True,
        db_verification_errors=(),
        markdown="",
    )
    verified, errors = verify_advice_against_db(preliminary, monthly_pnl)
    with_verification = preliminary.model_copy(
        update={
            "db_verification_passed": verified,
            "db_verification_errors": errors,
        }
    )
    return with_verification.model_copy(update={"markdown": render_markdown(with_verification)})
