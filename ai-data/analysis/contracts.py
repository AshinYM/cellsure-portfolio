"""입출력 계약 모델 (담당 A 초안 — 공동 합의 파일이라 담당 B와 맞춘 뒤 확정한다).

규칙(README·AGENTS.md 3장):
- 금액은 천원(KRW_THOUSAND) 정수 전용이다. 소수·문자열 금액은 거부한다. 억원은 이 모델에 없다.
- 증감률은 `float`이 아니라 `Decimal`이다.
- 갭 금액 = 현재값 − 기준값(부호 유지), 증감률 = 갭 금액 ÷ |기준값|, 기준값 0이면 증감률은 없다(갭 정의서 GD-13).

초안 가정(합의 전): 값 종류는 BE OpenAPI·정답표 코드에 맞춰 필드 `value_type`(PLAN/ACTUAL/ESTIMATE)로 둔다(11/25 B와 합의, 플레이북의 `version_kind`·FORECAST에서 변경).
시트 구분은 `REVENUE`/`OPEX` 두 가지로 두었으며, 증감률은 소수 넷째 자리 반올림이다.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from enum import Enum
import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator, model_validator

from gates import ReversalGateDecision

RATE_QUANT = Decimal("0.0001")
YEAR_MONTH_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"
PLACEHOLDER_ID_PATTERN = r"^DOC_\d{2,}:AMT_\d{2,}$"

YearMonth = Annotated[str, Field(pattern=YEAR_MONTH_PATTERN)]
PlaceholderId = Annotated[str, Field(pattern=PLACEHOLDER_ID_PATTERN)]
Month = Annotated[int, Field(strict=True, ge=1, le=12)]
FiscalYear = Annotated[int, Field(strict=True, ge=2000, le=2100)]
NonEmpty = Annotated[str, Field(min_length=1)]


class ValueType(str, Enum):
    ACTUAL = "ACTUAL"
    PLAN = "PLAN"
    ESTIMATE = "ESTIMATE"


class SheetType(str, Enum):
    REVENUE = "REVENUE"
    OPEX = "OPEX"


def gap_rate_of(base_amount: int, gap_amount: int) -> Decimal | None:
    """증감률(갭 ÷ |기준값|, 소수 넷째 자리 반올림). 기준값이 0이면 정의되지 않으므로 None."""
    if base_amount == 0:
        return None
    return (Decimal(gap_amount) / Decimal(abs(base_amount))).quantize(RATE_QUANT, rounding=ROUND_HALF_UP)


class MonthlyPnl(BaseModel):
    """월별 손익·갭 한 줄 (조직 × 계정 × 연월)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    fiscal_year: FiscalYear
    month: Month
    year_month: YearMonth
    value_type: ValueType
    org_id: NonEmpty
    org_name: NonEmpty
    sheet_type: SheetType
    account_code: NonEmpty
    account_name: NonEmpty
    base_amount: StrictInt
    curr_amount: StrictInt
    gap_amount: StrictInt
    gap_rate: Decimal | None
    # P2/P3 예약 선택 필드(11/25 담당 B와 합의). 없어도 되고 기본값은 None이다.
    parent_org_id: NonEmpty | None = None
    business_unit_code: NonEmpty | None = None

    @model_validator(mode="after")
    def _check_consistency(self) -> "MonthlyPnl":
        if self.year_month != f"{self.fiscal_year}-{self.month:02d}":
            raise ValueError(f"year_month({self.year_month})가 fiscal_year·month와 다릅니다")
        expected_gap = self.curr_amount - self.base_amount
        if self.gap_amount != expected_gap:
            raise ValueError(f"gap_amount({self.gap_amount})가 curr_amount − base_amount({expected_gap})와 다릅니다")
        expected_rate = gap_rate_of(self.base_amount, self.gap_amount)
        if self.gap_rate != expected_rate:
            raise ValueError(f"gap_rate({self.gap_rate})가 계산값({expected_rate})과 다릅니다")
        return self


class ApprovalStatus(str, Enum):
    """소명 문서의 승인 상태(Q-T3 안 A). 기본 조회는 APPROVED만, 버전 비교·소명 검증 때만 나머지를 라벨과 함께 허용한다."""

    APPROVED = "APPROVED"
    UNAPPROVED = "UNAPPROVED"
    REJECTED = "REJECTED"


class ExplanationMeta(BaseModel):
    """소명 문서의 벡터 DB 메타데이터 7개 필드 (+ 선택 필드 approval_status, 기본 APPROVED)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    org_id: NonEmpty
    org_name: NonEmpty
    account_code: NonEmpty
    sheet_type: SheetType
    year_month: YearMonth
    gap_amount: StrictInt
    tags: list[str]
    approval_status: ApprovalStatus = ApprovalStatus.APPROVED   # CELL-207 예약(기본값이 있어 기존 호출은 그대로 동작)

    @field_validator("tags")
    @classmethod
    def _tags_start_with_hash(cls, tags: list[str]) -> list[str]:
        bad = [t for t in tags if not (t.startswith("#") and len(t) > 1)]
        if bad:
            raise ValueError(f"태그는 '#'로 시작해야 합니다: {bad}")
        return tags


class ExplanationDoc(BaseModel):
    """현업 소명 한 건 (짧은 자연어 텍스트 + 메타데이터)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    doc_id: NonEmpty
    text: NonEmpty
    metadata: ExplanationMeta


# =====================================================================
# 담당 B 확장 계약 (태깅 · 클러스터링 · 리포트 R · P2 선제 예약)
# =====================================================================


class ReasonTag(str, Enum):
    """닫힌 표준 사유 태그 (10개 + OTHER). LLM 태깅 출력에 강제한다."""

    SALES_PERFORMANCE = "#매출_영업변동"
    PROMOTION_MKT = "#마케팅_프로모션"
    HEADCOUNT_LABOR = "#인건비_채용변동"
    OUTSOURCING_FEE = "#외주_용역수수료"
    IT_INFRA_COST = "#IT_인프라비용"
    OVERHEAD_ADMIN = "#일반경비_운영비"
    TIMING_DEFER = "#시점차_이연"
    SEASONAL_CALENDAR = "#계절성_캘린더"
    ONE_OFF_ACCOUNTING = "#일회성_회계조정"
    PLAN_ASSUMPTION = "#계획가정_오차"
    OTHER = "#기타_보완필요"


class ImpactNature(str, Enum):
    """재무 영향 지속성 직교 속성 (P1 태깅 · P2 일시/구조 판별 공용)."""

    RECURRING = "구조적_경상"
    TIMING = "시점차_이연"
    ONE_OFF = "일회성"
    UNKNOWN = "판단불가"


class ClusterScope(str, Enum):
    """클러스터 조직 확산 등급."""

    ENTERPRISE_COMMON = "ENTERPRISE_COMMON"
    LOCAL_ISSUE = "LOCAL_ISSUE"


class BaselineChoice(str, Enum):
    """리포트 ② 추천 비교 기준."""

    PLAN = "PLAN"
    YOY = "YOY"
    MULTI_MONTH_SUM = "MULTI_MONTH_SUM"


class CellKey(BaseModel):
    """P1 표준 셀 복합 식별 키 (BE gap_cell_id 연동 전까지 사용)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    org_id: NonEmpty
    account_code: NonEmpty
    year_month: YearMonth


class TaggingResult(BaseModel):
    """LLM `#tagging` Structured Output 1건 결과 (근거 우선 필드 순서)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    doc_id: NonEmpty
    evidence_quote: str
    normalized_cause: NonEmpty
    primary_tag: ReasonTag
    secondary_tags: tuple[ReasonTag, ...] = ()
    impact_nature: ImpactNature
    needs_followup: bool
    followup_reason: str | None = None

    @model_validator(mode="after")
    def _check_tagging_consistency(self) -> "TaggingResult":
        if len(self.secondary_tags) > 2:
            raise ValueError("secondary_tags는 최대 2개까지 허용됩니다")
        if len(set(self.secondary_tags)) != len(self.secondary_tags):
            raise ValueError("secondary_tags에 중복 태그가 있습니다")
        if self.primary_tag in self.secondary_tags:
            raise ValueError("secondary_tags에는 primary_tag를 중복 포함할 수 없습니다")
        if self.primary_tag is ReasonTag.TIMING_DEFER and self.impact_nature is not ImpactNature.TIMING:
            raise ValueError("TIMING_DEFER 태그는 impact_nature가 TIMING이어야 합니다")
        if self.needs_followup:
            if not self.followup_reason or not self.followup_reason.strip():
                raise ValueError("needs_followup=True이면 followup_reason이 필요합니다")
        elif self.followup_reason is not None:
            raise ValueError("needs_followup=False이면 followup_reason은 None이어야 합니다")
        return self


class ClusterLink(BaseModel):
    """원인 묶음 → 조직·계정 연결 1건. profit_impact는 이익 영향(매출=실적−계획, 비용=계획−실적, 천원)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    org_id: NonEmpty
    org_name: NonEmpty
    account_code: NonEmpty
    sheet_type: SheetType
    year_month: YearMonth
    profit_impact: StrictInt
    doc_ids: tuple[NonEmpty, ...] = Field(min_length=1)


class ClusterGroup(BaseModel):
    """임베딩 클러스터링 + 조직 확산 게이트 결과 1그룹."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    cluster_id: NonEmpty
    scope: ClusterScope
    title: NonEmpty
    common_cause: NonEmpty
    primary_tag: ReasonTag
    impact_nature: ImpactNature
    org_ids: tuple[NonEmpty, ...]
    org_names: tuple[NonEmpty, ...]
    doc_ids: tuple[NonEmpty, ...]
    cell_keys: tuple[CellKey, ...]
    total_abs_gap: StrictInt
    max_org_gap_share: Decimal
    profit_impact: StrictInt = 0
    links: tuple[ClusterLink, ...] = ()

    @model_validator(mode="after")
    def _check_cluster_bounds(self) -> "ClusterGroup":
        if self.links and self.profit_impact != sum(link.profit_impact for link in self.links):
            raise ValueError("profit_impact는 links의 이익 영향 합계와 같아야 합니다")
        link_cells = [(link.org_id, link.account_code, link.year_month) for link in self.links]
        if len(set(link_cells)) != len(link_cells):
            raise ValueError("links에 같은 조직·계정·월 칸이 중복되었습니다")
        if self.total_abs_gap < 0:
            raise ValueError("total_abs_gap은 0 이상이어야 합니다")
        if not (Decimal("0") <= self.max_org_gap_share <= Decimal("1")):
            raise ValueError("max_org_gap_share는 0~1 범위여야 합니다")
        if len(set(self.cell_keys)) != len(self.cell_keys):
            raise ValueError("cell_keys는 중복 제거된 고유 셀 키 목록이어야 합니다")
        return self


# ---------- P2 선제 예약 모델 (금액 정합성 검증) ----------


class AmountUnit(str, Enum):
    KRW_THOUSAND = "KRW_THOUSAND"
    KRW_MILLION = "KRW_MILLION"
    KRW_100M = "KRW_100M"
    KRW_TRILLION = "KRW_TRILLION"
    # CELL-207 합의 추가(11/26): 원 단위(비정수 천원 시 거절), 비율(합산 제외·참고 추정치), 단위 미상
    KRW_1 = "KRW_1"
    PERCENT = "PERCENT"
    UNKNOWN = "UNKNOWN"


class AmountDirection(str, Enum):
    INCREASE = "INCREASE"
    DECREASE = "DECREASE"
    NEUTRAL = "NEUTRAL"


class MentionedAmountItem(BaseModel):
    """P2: 소명 본문의 금액 항목. 금액 표현 추출·천원 환산·합산은 Python(정규식)이 하고, LLM은 방향·소계 여부·성격 라벨만 붙인다(FR-M6-14)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    raw_text: NonEmpty
    amount_str: NonEmpty
    unit: AmountUnit
    direction: AmountDirection
    is_duplicate_or_subtotal: bool
    normalized_krw_thousand: StrictInt | None = None
    # 11/25 선제 예약(기본값이 있어 기존 호출은 그대로 동작한다)
    is_approximate: bool = False
    expected_reversal_month: str | None = None
    # CELL-207 예약(11/26 담당 A·B 합의, 모두 기본값 None)
    normalized_min_krw_thousand: StrictInt | None = None   # "약 18~22억" 같은 범위의 하한(천원 정수)
    normalized_max_krw_thousand: StrictInt | None = None   # 범위의 상한(천원 정수)
    impact_nature: ImpactNature | None = None              # 항목 단위 변동 성격(문서 대표 성격은 별도 집계)
    target_cell: CellKey | None = None                     # 다중 셀 귀속용 예약(1차 구현은 1:1)
    amount_min_str: NonEmpty | None = None                 # 범위 하한 원문 문자열(float 금지, max와 쌍)
    amount_max_str: NonEmpty | None = None                 # 범위 상한 원문 문자열(float 금지, min과 쌍)
    placeholder_id: PlaceholderId | None = None            # DOC_nn:AMT_nn 1:1 마스킹 검증 ID(범위는 1개 묶음)
    percent_base: NonEmpty | None = None                   # 비율(%) 항목 기준 축(예: PLAN, PY — 참고 표시용)

    @model_validator(mode="after")
    def _check_range_order(self) -> "MentionedAmountItem":
        if (self.amount_min_str is None) != (self.amount_max_str is None):
            raise ValueError("amount_min_str와 amount_max_str는 쌍으로 지정해야 합니다")
        low, high = self.normalized_min_krw_thousand, self.normalized_max_krw_thousand
        if (low is None) != (high is None):
            raise ValueError("normalized_min_krw_thousand와 normalized_max_krw_thousand는 쌍으로 지정해야 합니다")
        if low is not None and high is not None and low > high:
            raise ValueError(f"범위 하한({low})이 상한({high})보다 큽니다")
        if self.unit is AmountUnit.PERCENT and any(
            v is not None for v in (self.normalized_krw_thousand, low, high)
        ):
            raise ValueError("PERCENT 단위 항목에는 천원 환산 금액(normalized_*_krw_thousand)을 넣을 수 없습니다")
        return self


class PercentReferenceItem(BaseModel):
    """P2: 합산에서 제외하고 참고 추정치로만 표시하는 비율(%) 항목(CELL-207 합의)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    raw_text: NonEmpty
    percent_str: NonEmpty
    direction: AmountDirection
    percent_base: NonEmpty | None = None
    estimated_krw_thousand: StrictInt | None = None
    is_estimate: Literal[True] = True


class ReconciliationStatus(str, Enum):
    MATCHED = "MATCHED"
    UNDER_EXPLAINED = "UNDER_EXPLAINED"
    OVER_EXPLAINED = "OVER_EXPLAINED"
    NO_AMOUNT_MENTIONED = "NO_AMOUNT_MENTIONED"
    SIGN_MISMATCH = "SIGN_MISMATCH"   # 판정 조건: target_gap × explained_sum < 0, 즉 갭과 소명 합계의 부호가 서로 반대(11/25 선제 예약)


class ReconciliationSummary(BaseModel):
    """P2: Python이 계산한 소명 금액 정합성 판정 결과 (천원 정수)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    target_gap: StrictInt
    explained_sum: StrictInt
    unexplained_gap: StrictInt
    coverage_rate: Decimal | None = None
    status: ReconciliationStatus
    has_approximate_item: bool = False   # CELL-207 예약: 근사 표기 항목이 합계에 쓰였는지(상태 판정은 바꾸지 않는다)
    # CELL-207 합의 추가(11/26): 모두 기본값이 있어 기존 호출은 그대로 동작한다
    is_range_match: bool = False                                           # 갭이 [min, max] 구간 일치면 MATCHED + True, 단일값 정확 일치면 False
    within_materiality_tolerance: bool = False                             # 보완 질문 억제·우선순위용 별도 플래그(상태 판정 미반영)
    explained_min_krw_thousand: StrictInt | None = None                    # 범위 합산 하한(천원 정수, 범위 밖 잔액은 가까운 경계 기준)
    explained_max_krw_thousand: StrictInt | None = None                    # 범위 합산 상한(천원 정수)
    unit_check_rejections: tuple[NonEmpty, ...] = ()                       # 비정수 천원·단위 미상 등 거절 사유(tuple 불변)
    percent_reference_items: tuple[PercentReferenceItem, ...] = ()         # 합산 제외된 비율(%) 참고 항목(tuple 불변)
    needs_cell_split_followup: bool = False                                # 다중 셀 미지정 항목의 셀별 금액 분리 보완 요청 여부
    combined_gap_has_offset: bool = False                                  # 다중 셀 합산 참고 비교 시 부호 상쇄 존재 표시
    sign_direction_conflict: bool = False                                  # 라벨링 단계 부호-방향 충돌 차단 여부(unit_check_rejections 미포함, 11/29 A·B 합의)
    detected_defects: tuple[NonEmpty, ...] = ()                            # 역분개 게이트 필터 후 확정된 소명 논리·회수시점 결함 코드(tuple 불변, 11/30 A·B 합의)
    followup_questions: tuple[NonEmpty, ...] = ()                          # Python 슬롯 바인딩 보완 질문(tuple 불변)

    @model_validator(mode="after")
    def _check_explained_range_order(self) -> "ReconciliationSummary":
        if self.is_range_match and self.status is not ReconciliationStatus.MATCHED:
            raise ValueError("is_range_match=True이면 status는 MATCHED여야 합니다")
        if self.sign_direction_conflict and self.status is not ReconciliationStatus.NO_AMOUNT_MENTIONED:
            raise ValueError("sign_direction_conflict=True이면 status는 NO_AMOUNT_MENTIONED여야 합니다")
        low, high = self.explained_min_krw_thousand, self.explained_max_krw_thousand
        if (low is None) != (high is None):
            raise ValueError("explained_min_krw_thousand와 explained_max_krw_thousand는 쌍으로 지정해야 합니다")
        if low is not None and high is not None and low > high:
            raise ValueError(f"합산 범위 하한({low})이 상한({high})보다 큽니다")
        return self


# ---------- 리포트 R (전사 월간 3단 레이아웃 + 슬롯 바인딩) ----------


class SlotDirection(str, Enum):
    UP = "UP"
    DOWN = "DOWN"
    FLAT = "FLAT"


class SlotFavorability(str, Enum):
    FAVORABLE = "FAVORABLE"
    UNFAVORABLE = "UNFAVORABLE"
    NEUTRAL = "NEUTRAL"


class BoundSlot(BaseModel):
    """리포트 수치 환각 0% 보장을 위한 사전 확정 슬롯."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    slot_id: NonEmpty
    formatted: NonEmpty
    amount_krw_thousand: StrictInt | None = None
    rate_decimal: Decimal | None = None
    unit: NonEmpty
    numeric_direction: SlotDirection
    business_favorability: SlotFavorability
    semantic_hint: NonEmpty
    required: bool = False


class ThreeTierSummaryRow(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    metric_name: NonEmpty
    base_amount: StrictInt
    curr_amount: StrictInt
    gap_amount: StrictInt
    gap_rate: Decimal | None


class TopGapSummaryRow(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    org_id: NonEmpty
    org_name: NonEmpty
    sheet_type: SheetType
    account_code: NonEmpty
    account_name: NonEmpty
    base_amount: StrictInt
    curr_amount: StrictInt
    gap_amount: StrictInt
    gap_rate: Decimal | None


class ContribSummaryRow(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    label: NonEmpty
    count: StrictInt
    count_share_pct: Decimal
    abs_amount: StrictInt
    amount_share_pct: Decimal


class TagAggregateRow(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    tag: ReasonTag
    doc_count: StrictInt
    total_abs_gap: StrictInt


class ReportSection1Gap(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    three_tier: tuple[ThreeTierSummaryRow, ...]
    top_gaps: tuple[TopGapSummaryRow, ...]
    contrib_by_org_account: tuple[ContribSummaryRow, ...]
    narrative_bullets: tuple[NonEmpty, ...]


class ReportSection2Trend(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    recommended_baseline: BaselineChoice
    baseline_reason_code: NonEmpty
    business_days: StrictInt
    prev_year_business_days: StrictInt
    business_days_diff: StrictInt
    yoy_rate: Decimal | None = None
    qoq_rate: Decimal | None = None
    narrative_bullets: tuple[NonEmpty, ...]


class ReportSection3Insights(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    tag_aggregates: tuple[TagAggregateRow, ...]
    common_clusters: tuple[ClusterGroup, ...]
    local_clusters: tuple[ClusterGroup, ...]
    followup_doc_ids: tuple[NonEmpty, ...]
    narrative_bullets: tuple[NonEmpty, ...]


class ReportR(BaseModel):
    """전사 월간 손익 갭 요약 리포트 R 최종 산출물 (JSON + Markdown)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    year_month: YearMonth
    comparison_kind: Literal["PLAN_VS_CURRENT"] = "PLAN_VS_CURRENT"
    executive_headline: NonEmpty
    section1_gap_summary: ReportSection1Gap
    section2_trend_baseline: ReportSection2Trend
    section3_reason_insights: ReportSection3Insights
    slots: dict[str, BoundSlot]
    verification_passed: bool
    used_fallback: bool
    markdown: NonEmpty


# ---------- 리포트 R' (P2 소명 검증 · 일시/구조 감사 통합 산출물, CELL-207) ----------

_PLACEHOLDER_LEAK_RE = re.compile(PLACEHOLDER_ID_PATTERN.removeprefix("^").removesuffix("$"))
_EXPECTED_APPROVAL_STATUS_LABELS: dict[ApprovalStatus, str] = {
    ApprovalStatus.APPROVED: "",
    ApprovalStatus.UNAPPROVED: "[미승인]",
    ApprovalStatus.REJECTED: "[반려]",
}


class AuditAlertCode(str, Enum):
    """P2 F6 과거 이력 대조 감사 경고 코드 (1차 확정 3종)."""

    CHRONIC_ONE_OFF = "CHRONIC_ONE_OFF"
    ZOMBIE_TIMING = "ZOMBIE_TIMING"
    PHANTOM_REVERSAL = "PHANTOM_REVERSAL"


class AuditSeverity(str, Enum):
    """P2 F6 감사 경고 심각도."""

    HIGH = "HIGH"
    MEDIUM = "MEDIUM"


class AuditHistoryRef(BaseModel):
    """P2 F6 감사 경고의 근거가 된 과거 승인 소명 이력 1건."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    doc_id: NonEmpty
    year_month: YearMonth
    gap_amount: StrictInt
    similarity: Decimal | None = None
    text: NonEmpty


class AuditAlert(BaseModel):
    """P2 F6 개별 감사 규칙 발동 경고."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    code: AuditAlertCode
    severity: AuditSeverity
    message: NonEmpty
    matched_history: tuple[AuditHistoryRef, ...] = ()

    @model_validator(mode="after")
    def _check_phantom_reversal_history(self) -> "AuditAlert":
        if self.code is AuditAlertCode.PHANTOM_REVERSAL and self.matched_history:
            raise ValueError("PHANTOM_REVERSAL 경고의 근거 이력 목록은 비어 있어야 합니다")
        return self


class AuditSummary(BaseModel):
    """P2 F6 과거 이력 대조 감사 요약 (R' 출력 계약)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    claimed_nature: ImpactNature
    audited_nature: ImpactNature
    is_reclassified_to_structural: bool
    alert_codes: tuple[AuditAlertCode, ...] = ()
    alerts: tuple[AuditAlert, ...] = ()
    reversal_gate_decision: ReversalGateDecision
    exempt_missing_recovery_month: bool = False
    requires_mixed_accounting_review: bool = False
    evidence_doc_ids: tuple[NonEmpty, ...] = ()

    @model_validator(mode="after")
    def _check_audit_consistency(self) -> "AuditSummary":
        expected_codes = tuple(sorted((a.code for a in self.alerts), key=lambda c: c.value))
        if self.alert_codes != expected_codes:
            raise ValueError("alert_codes는 alerts의 코드 목록을 정렬한 값과 일치해야 합니다")
        expected_reclassified = (
            self.audited_nature is ImpactNature.RECURRING
            and self.claimed_nature is not ImpactNature.RECURRING
        )
        if self.is_reclassified_to_structural != expected_reclassified:
            raise ValueError(
                "is_reclassified_to_structural이 claimed_nature·audited_nature와 일치하지 않습니다"
            )
        if self.alert_codes == (AuditAlertCode.PHANTOM_REVERSAL,):
            if self.is_reclassified_to_structural:
                raise ValueError("PHANTOM_REVERSAL 단독 발동은 구조적_경상으로 재분류할 수 없습니다")
            if self.evidence_doc_ids:
                raise ValueError("PHANTOM_REVERSAL 단독 발동은 evidence_doc_ids가 비어 있어야 합니다")
        return self


class ReportRPrime(BaseModel):
    """P2 소명 검증(F5 금액 정합성 + F6 일시/구조 감사) 통합 리포트 R' 최종 산출물 (FR-M6-14).

    판별 결과는 참고·검토용이며 소명 승인·반려를 자동 결정하지 않는다.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    doc_id: NonEmpty
    org_id: NonEmpty
    org_name: NonEmpty
    account_code: NonEmpty
    account_name: NonEmpty | None = None
    sheet_type: SheetType
    year_month: YearMonth
    approval_status: ApprovalStatus
    status_label: str = ""
    mentioned_items: tuple[MentionedAmountItem, ...] = ()
    reconciliation: ReconciliationSummary
    audit: AuditSummary
    detected_defects: tuple[NonEmpty, ...] = ()
    followup_questions: tuple[NonEmpty, ...] = ()
    markdown: NonEmpty

    @model_validator(mode="after")
    def _check_report_r_prime_invariants(self) -> "ReportRPrime":
        expected_label = _EXPECTED_APPROVAL_STATUS_LABELS[self.approval_status]
        if self.status_label != expected_label:
            raise ValueError(
                f"approval_status={self.approval_status.value}의 status_label은 "
                f"{expected_label!r}이어야 합니다 (받은 값: {self.status_label!r})"
            )
        if _PLACEHOLDER_LEAK_RE.search(self.markdown):
            raise ValueError("markdown 출력에 내부 자리표시자(DOC_nn:AMT_nn)가 노출될 수 없습니다")
        for q in self.followup_questions:
            if _PLACEHOLDER_LEAK_RE.search(q):
                raise ValueError("followup_questions에 내부 자리표시자(DOC_nn:AMT_nn)가 노출될 수 없습니다")
        return self
