"""전사 월간 리포트 R 조립기 (안 2 확정 구조).

역할 분리 (숫자·방향 환각 구조적 0%):
- 헤드라인 · ① GAP 요약/기여도 · ② 추세/비교 기준 제안: 100% Python 결정론적 템플릿
  (담당 A의 gap_ranker_contrib.py 산출물 + BoundSlot 매니페스트 그대로 바인딩)
- ③ 세부 소명 분석 정성 해설 불릿만 LLM(call_structured) 생성
  (금액·수치 미전달, 증감·유불리 판단 금지, 숫자 유출 검증 실패 시 Python 템플릿 Fallback)
- `used_fallback=True`는 ③ 정성 해설이 Python 결정론적 템플릿으로 대체되었음을 뜻한다.
"""
from __future__ import annotations

import json
import logging
import re
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from decimal import Decimal

from openai import OpenAIError
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from contracts import (
    BaselineChoice, BoundSlot, CellKey, ClusterGroup, ClusterScope, ContribSummaryRow,
    ExplanationDoc, ImpactNature, MonthlyPnl, ReasonTag, ReportR, ReportSection1Gap,
    ReportSection2Trend, ReportSection3Insights, SheetType, SlotDirection, SlotFavorability,
    TagAggregateRow, TaggingResult, ThreeTierSummaryRow, TopGapSummaryRow, YearMonth,
)
from gap_ranker_contrib import (
    CalendarMeta, calendar_meta, contribution, recommended_baseline, three_tier_gap,
    to_eok, top_n_gaps, trend_comparison,
)
from llm_client import LLMBudgetExceeded, LLMClient

logger = logging.getLogger(__name__)

METRICS = (
    ("REV", "매출액", "revenue"),
    ("OPEX", "영업비용(OpEx)", "opex"),
    ("OP", "영업이익", "operating_profit"),
)
DIRECTION_KO = {
    SlotDirection.UP: "증가",
    SlotDirection.DOWN: "감소",
    SlotDirection.FLAT: "변동 없음",
}
FAVORABILITY_KO = {
    SlotFavorability.FAVORABLE: "유리",
    SlotFavorability.UNFAVORABLE: "불리",
    SlotFavorability.NEUTRAL: "중립",
}
BASELINE_LABELS = {
    BaselineChoice.PLAN: "연초 계획 대비",
    BaselineChoice.YOY: "전년 동월 대비",
    BaselineChoice.MULTI_MONTH_SUM: "인접 월 합산 비교",
}
BASELINE_REASONS = {
    "STANDARD_PLAN_CONTROL": "계획 대비 비교를 유지합니다.",
    "STRONG_TREND_SHIFT": "전년 또는 전분기 대비 변동이 커서 전년 동월도 비교합니다.",
    "CALENDAR_OR_HOLIDAY_SHIFT": "영업일수 또는 명절 영향을 확인하기 위해 인접 월을 합산합니다.",
}
SAFE_NON_NUMERIC_WORDS = re.compile(
    r"조직|구조|조정|조치|조건|조사|조기|조율|조합|보조|협조|강조|기조|동조"
    r"|배경|배분|배치|배정|배달|배송|배당|배열|배출|배합|배제|배려|배반|배율|지배|분배"
    r"|억제|억울|기억|추억"
    r"|프로모션|프로그램|프로젝트|프로세스|프로덕트"
)
RAW_NUMBER = re.compile(
    r"\d|절반|과반|반토막"
    r"|(?<![가-힣])[일이삼사오육칠팔구십백천만]+\s*분의\s*[일이삼사오육칠팔구십백천만]+"
    r"|(?<![가-힣])(?:(?:약|총|최소|최대|대략)\s*)?(?:"
    r"(?:한두|두세|서너|한|두|세|네|다섯|여섯|일곱|여덟|아홉|열|수|몇|[일이삼사오육칠팔구십백천만]+)\s*배"
    r"|(?:수\s*)?[영공일이삼사오육칠팔구십백천만억조]+\s*(?:[조억](?:\s*원)?|[만천]\s*원|퍼센트|프로)"
    r")"
)
FORBIDDEN_TERMS = re.compile(r"\bKPI(?:s)?\b|매출\s*총이익", re.IGNORECASE | re.ASCII)
SECTION3_SYSTEM_PROMPT = """
전사 월간 손익 갭 리포트의 ③ 세부 소명 분석 정성 해설 불릿(1~3개)을 한국어로 작성한다.
제공된 타조직 공통 이슈와 주요 국소 이슈의 비즈니스 원인만 간결하게 종합한다.
아라비아 숫자, 금액, 비율(%), 한글 배수·분수(두 배, 절반, 과반, 반토막 등), [[SLOT]] 표기를 절대 쓰지 않는다.
증감·유불리 판단을 덧붙이지 않는다(수치와 증감·유불리는 별도 표에 표시된다).
'KPI', '매출 총이익' 용어를 쓰지 않고, 주어진 정보에 없는 원인을 지어내지 않는다.
""".strip()
MONTH_VALIDATOR = TypeAdapter(YearMonth)
MAX_LOCAL_ISSUES_SHOWN = 5   # ③ 국소 이슈를 1장 분량으로 싣는 상위 건수(정성 해설 입력과 같은 한도)


class _Section3QualitativeDraft(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    section3_bullets: list[str] = Field(min_length=1, max_length=3)


def _direction(value: int | Decimal | None) -> SlotDirection:
    if value is None or value == 0:
        return SlotDirection.FLAT
    return SlotDirection.UP if value > 0 else SlotDirection.DOWN


def classify_gap_direction(gap_amount: int, *, is_opex: bool) -> tuple[SlotDirection, SlotFavorability]:
    """단일 방향·유불리 판정 규칙: 매출/영업이익 증가=유리, 영업비용 증가=불리, 0=FLAT/NEUTRAL."""
    direction = _direction(gap_amount)
    if direction is SlotDirection.FLAT:
        return direction, SlotFavorability.NEUTRAL
    is_favorable = (direction is SlotDirection.DOWN) if is_opex else (direction is SlotDirection.UP)
    return direction, (SlotFavorability.FAVORABLE if is_favorable else SlotFavorability.UNFAVORABLE)


def _amount_slot(
    slot_id: str,
    hint: str,
    amount: int,
    *,
    signed: bool = False,
    direction: SlotDirection = SlotDirection.FLAT,
    favorability: SlotFavorability = SlotFavorability.NEUTRAL,
    required: bool = False,
) -> BoundSlot:
    value = to_eok(amount)
    return BoundSlot(
        slot_id=slot_id,
        semantic_hint=hint,
        amount_krw_thousand=amount,
        unit="억원",
        formatted=f"{value:+,.2f}억원" if signed else f"{value:,.2f}억원",
        numeric_direction=direction if signed else SlotDirection.FLAT,
        business_favorability=favorability,
        required=required,
    )


def _rate_slot(slot_id: str, hint: str, rate: Decimal | None, *, signed: bool = True) -> BoundSlot:
    return BoundSlot(
        slot_id=slot_id,
        semantic_hint=hint,
        rate_decimal=rate,
        unit="%",
        formatted="해당 없음" if rate is None else (f"{rate:+.2%}" if signed else f"{rate:.1%}"),
        numeric_direction=_direction(rate if signed else None),
        business_favorability=SlotFavorability.NEUTRAL,
    )


def _count_slot(slot_id: str, hint: str, count: int, unit: str, *, signed: bool = False) -> BoundSlot:
    return BoundSlot(
        slot_id=slot_id,
        semantic_hint=hint,
        unit=unit,
        formatted=f"{count:+,}{unit}" if signed else f"{count:,}{unit}",
        numeric_direction=_direction(count if signed else None),
        business_favorability=SlotFavorability.NEUTRAL,
    )


def _financial_slots(
    prefix: str, hint: str, row: ThreeTierSummaryRow | TopGapSummaryRow, *, is_opex: bool, required: bool = False,
) -> tuple[BoundSlot, ...]:
    direction, favorability = classify_gap_direction(row.gap_amount, is_opex=is_opex)
    return (
        _amount_slot(f"{prefix}_BASE", f"{hint} 계획", row.base_amount),
        _amount_slot(f"{prefix}_CURR", f"{hint} 현재 값", row.curr_amount),
        _amount_slot(
            f"{prefix}_GAP", f"{hint} 갭", row.gap_amount,
            signed=True, direction=direction, favorability=favorability, required=required,
        ),
        _rate_slot(f"{prefix}_RATE", f"{hint} 증감률", row.gap_rate),
    )


def build_report_slots(
    gap: ReportSection1Gap,
    trend: ReportSection2Trend,
    insights: ReportSection3Insights,
    *,
    impact_counts: Mapping[ImpactNature, int] | None = None,
) -> dict[str, BoundSlot]:
    """Python이 확정한 리포트 수치·방향·유불리 매니페스트(BoundSlot)를 생성한다."""
    slots: list[BoundSlot] = []
    for (prefix, name, _), row in zip(METRICS, gap.three_tier, strict=True):
        slots.extend(_financial_slots(prefix, name, row, is_opex=prefix == "OPEX", required=True))
    for index, row in enumerate(gap.top_gaps, 1):
        slots.extend(
            _financial_slots(f"TOP{index}", f"{row.org_name} {row.account_name}", row,
                             is_opex=row.sheet_type is SheetType.OPEX),
        )
    for index, row in enumerate(gap.contrib_by_org_account, 1):
        prefix = f"CONTRIB{index}"
        slots.extend((
            _count_slot(f"{prefix}_COUNT", f"{row.label} 갭 건수", row.count, "건"),
            _rate_slot(f"{prefix}_COUNT_SHARE", f"{row.label} 건수 비중", row.count_share_pct.scaleb(-2), signed=False),
            _amount_slot(f"{prefix}_AMOUNT", f"{row.label} 절대 갭", row.abs_amount),
            _rate_slot(f"{prefix}_AMOUNT_SHARE", f"{row.label} 액수 비중", row.amount_share_pct.scaleb(-2), signed=False),
        ))
    slots.extend((
        _count_slot("BIZ_DAYS_CURR", "당월 영업일수", trend.business_days, "일"),
        _count_slot("BIZ_DAYS_PY", "전년 동월 영업일수", trend.prev_year_business_days, "일"),
        _count_slot("BIZ_DAYS_DIFF", "영업일수 차이", trend.business_days_diff, "일", signed=True),
        _rate_slot("YOY_RATE", "상위 갭 항목 전년 동월비", trend.yoy_rate),
        _rate_slot("QOQ_RATE", "상위 갭 항목 전분기비", trend.qoq_rate),
    ))
    for index, row in enumerate(insights.tag_aggregates, 1):
        slots.extend((
            _count_slot(f"TAG{index}_COUNT", f"{row.tag.value} 소명 건수", row.doc_count, "건"),
            _amount_slot(f"TAG{index}_GAP", f"{row.tag.value} 절대 갭 합계", row.total_abs_gap),
        ))
    for index, (nature, count) in enumerate((impact_counts or {}).items(), 1):
        slots.append(_count_slot(f"IMPACT{index}_COUNT", f"{nature.value} 소명 건수", count, "건"))
    for prefix, clusters in (("COMMON", insights.common_clusters), ("LOCAL", insights.local_clusters)):
        for index, cluster in enumerate(clusters, 1):
            slots.extend((
                _amount_slot(f"{prefix}{index}_GAP", f"{prefix} {index} 이슈의 절대 갭 합계", cluster.total_abs_gap),
                _count_slot(f"{prefix}{index}_ORG_COUNT", f"{prefix} {index} 이슈의 조직 수", len(cluster.org_ids), "개"),
            ))
    hidden_local = len(insights.local_clusters) - MAX_LOCAL_ISSUES_SHOWN
    if hidden_local > 0:
        slots.append(_count_slot("LOCAL_MORE_COUNT", "표시 한도를 넘어 생략한 국소 이슈 건수", hidden_local, "건"))
    return {slot.slot_id: slot for slot in slots}


def verify_qualitative_bullets(texts: Sequence[str], allowed_literals: Sequence[str] = ()) -> list[str]:
    """③ 정성 해설에서 금지 용어·슬롯 표기·숫자 유출을 검사한다(방향어는 검사하지 않음)."""
    if not texts:
        raise ValueError("INVALID_NARRATIVE: 서술이 비어 있습니다")
    literals = sorted(filter(None, allowed_literals), key=len, reverse=True)
    allowed = (
        re.compile(r"(?<![0-9A-Za-z])(?:" + "|".join(map(re.escape, literals)) + r")(?![0-9A-Za-z])")
        if literals else None
    )
    cleaned: list[str] = []
    for text in texts:
        stripped = " ".join(text.split())
        if not stripped or FORBIDDEN_TERMS.search(stripped):
            raise ValueError("INVALID_NARRATIVE: 비어 있거나 금지 용어가 포함된 서술")
        if "[[" in stripped or "]]" in stripped:
            raise ValueError("UNKNOWN_SLOT: 정성 해설에는 슬롯 표기를 사용할 수 없습니다")
        remaining = allowed.sub(" ", stripped) if allowed else stripped
        remaining = SAFE_NON_NUMERIC_WORDS.sub(" ", remaining)
        if RAW_NUMBER.search(remaining):
            raise ValueError("RAW_NUMBER_LEAK: 정성 해설에 숫자 또는 배수 표현 포함")
        cleaned.append(stripped)
    return cleaned


def _gap_section(rows: Sequence[MonthlyPnl], top: Sequence[MonthlyPnl], year_month: str) -> ReportSection1Gap:
    totals = three_tier_gap(rows, year_month)
    return ReportSection1Gap(
        three_tier=tuple(
            ThreeTierSummaryRow(
                metric_name=metric,
                base_amount=getattr(totals, f"{field}_base"),
                curr_amount=getattr(totals, f"{field}_curr"),
                gap_amount=getattr(totals, f"{field}_gap"),
                gap_rate=getattr(totals, f"{field}_rate"),
            )
            for _, metric, field in METRICS
        ),
        top_gaps=tuple(
            TopGapSummaryRow(
                org_id=row.org_id,
                org_name=_clean_label(row.org_name),
                sheet_type=row.sheet_type,
                account_code=row.account_code,
                account_name=_clean_label(row.account_name),
                base_amount=row.base_amount,
                curr_amount=row.curr_amount,
                gap_amount=row.gap_amount,
                gap_rate=row.gap_rate,
            )
            for row in top
        ),
        contrib_by_org_account=tuple(
            ContribSummaryRow(
                label=" × ".join(row.key),
                count=row.count,
                count_share_pct=row.count_share_pct,
                abs_amount=row.amount,
                amount_share_pct=row.amount_share_pct,
            )
            for row in contribution(rows, year_month).by_org_account
        ),
        narrative_bullets=(),
    )


def _trend_section(rows: Sequence[MonthlyPnl], top: Sequence[MonthlyPnl], cal: CalendarMeta) -> ReportSection2Trend:
    trend = (
        trend_comparison(rows, top[0].org_id, top[0].account_code, cal.year_month)
        if top else trend_comparison((), "", "", cal.year_month)
    )
    baseline = recommended_baseline(trend, cal)
    return ReportSection2Trend(
        recommended_baseline=baseline.choice,
        baseline_reason_code=baseline.reason_code,
        business_days=cal.business_days,
        prev_year_business_days=cal.prev_year_business_days,
        business_days_diff=cal.business_days_diff,
        yoy_rate=trend.yoy_rate,
        qoq_rate=trend.qoq_rate,
        narrative_bullets=(),
    )


def _tag_aggregates(docs: Sequence[ExplanationDoc], taggings: Mapping[str, TaggingResult]) -> tuple[TagAggregateRow, ...]:
    counts = Counter(taggings[doc.doc_id].primary_tag for doc in docs)
    amounts: dict[ReasonTag, int] = defaultdict(int)
    seen: set[CellKey] = set()
    # 같은 셀에 태그가 여럿이면 갭 절댓값이 가장 큰 소명, 동률이면 문서 ID가 앞선 소명에 귀속한다.
    for doc in sorted(docs, key=lambda item: (-abs(item.metadata.gap_amount), item.doc_id)):
        meta = doc.metadata
        cell = CellKey(org_id=meta.org_id, account_code=meta.account_code, year_month=meta.year_month)
        if cell not in seen:
            seen.add(cell)
            amounts[taggings[doc.doc_id].primary_tag] += abs(meta.gap_amount)
    return tuple(
        TagAggregateRow(tag=tag, doc_count=counts[tag], total_abs_gap=amounts[tag])
        for tag in ReasonTag if tag in counts
    )


def _allowed_literals_for(year_month: str) -> tuple[str, ...]:
    year, month = year_month.split("-")
    return (year_month, f"{year}년", f"{month}월", f"{int(month)}월", "OpEx")


def _safe_issue_text(text: str, tag: ReasonTag, allowed_literals: Sequence[str] = ()) -> str:
    try:
        return verify_qualitative_bullets([text], allowed_literals)[0]
    except ValueError:
        return tag.value


def _insights_section(
    docs: Sequence[ExplanationDoc], taggings: Sequence[TaggingResult], clusters: Sequence[ClusterGroup], year_month: str,
) -> tuple[ReportSection3Insights, dict[ImpactNature, int]]:
    tags_by_id = {tagging.doc_id: tagging for tagging in taggings}
    monthly_docs = {doc.doc_id: doc for doc in docs if doc.metadata.year_month == year_month}
    tagged_docs = [doc for doc_id, doc in monthly_docs.items() if doc_id in tags_by_id]
    allowed = _allowed_literals_for(year_month)
    monthly_clusters = [
        cluster.model_copy(update={
            "title": _safe_issue_text(cluster.title, cluster.primary_tag, allowed),
            "common_cause": _safe_issue_text(cluster.common_cause, cluster.primary_tag, allowed),
            "org_names": tuple(map(_clean_label, cluster.org_names)),
        })
        for cluster in clusters
        if all(cell.year_month == year_month for cell in cluster.cell_keys)
        and set(cluster.doc_ids) <= monthly_docs.keys()
    ]
    counts = Counter(tags_by_id[doc.doc_id].impact_nature for doc in tagged_docs)
    return ReportSection3Insights(
        tag_aggregates=_tag_aggregates(tagged_docs, tags_by_id),
        common_clusters=tuple(c for c in monthly_clusters if c.scope is ClusterScope.ENTERPRISE_COMMON),
        local_clusters=tuple(c for c in monthly_clusters if c.scope is ClusterScope.LOCAL_ISSUE),
        followup_doc_ids=tuple(sorted(doc.doc_id for doc in tagged_docs if tags_by_id[doc.doc_id].needs_followup)),
        narrative_bullets=(),
    ), {nature: counts[nature] for nature in ImpactNature if counts[nature]}


# ---------- 헤드라인 · ① · ② 100% Python 결정론적 템플릿 ----------


def _deterministic_headline(year_month: str, slots: Mapping[str, BoundSlot]) -> str:
    op_gap = slots["OP_GAP"]
    return (
        f"{year_month} 전사 영업이익은 계획 대비 {op_gap.formatted}"
        f"({DIRECTION_KO[op_gap.numeric_direction]}, {FAVORABILITY_KO[op_gap.business_favorability]})입니다."
    )


def _deterministic_section1_bullets(slots: Mapping[str, BoundSlot]) -> tuple[str, ...]:
    bullets: list[str] = []
    for prefix, name, _ in METRICS:
        gap = slots[f"{prefix}_GAP"]
        rate = slots[f"{prefix}_RATE"]
        bullets.append(
            f"{name}은 계획 대비 {gap.formatted}"
            f"({DIRECTION_KO[gap.numeric_direction]}, {FAVORABILITY_KO[gap.business_favorability]}, "
            f"증감률 {rate.formatted})입니다."
        )
    return tuple(bullets)


def _deterministic_section2_bullets(slots: Mapping[str, BoundSlot], trend: ReportSection2Trend) -> tuple[str, ...]:
    return (
        (
            f"당월 영업일수는 {slots['BIZ_DAYS_CURR'].formatted}"
            f"(전년 동월 대비 {slots['BIZ_DAYS_DIFF'].formatted})이며, "
            f"상위 갭 항목의 전년 동월비(YoY)는 {slots['YOY_RATE'].formatted}, "
            f"전분기비(QoQ)는 {slots['QOQ_RATE'].formatted}입니다."
        ),
        f"추천 비교 기준은 {BASELINE_LABELS[trend.recommended_baseline]}이며, {BASELINE_REASONS[trend.baseline_reason_code]}",
    )


def _fallback_section3_bullets(insights: ReportSection3Insights) -> tuple[str, ...]:
    bullets: list[str] = []
    if insights.common_clusters:
        first = insights.common_clusters[0]
        bullets.append(f"타조직 공통 이슈는 {first.title}({', '.join(first.org_names)})입니다.")
    else:
        bullets.append("타조직 공통 이슈는 탐지되지 않았습니다.")
    if insights.local_clusters:
        first_local = insights.local_clusters[0]
        bullets.append(f"주요 국소 이슈는 {first_local.title}({', '.join(first_local.org_names)})입니다.")
    if insights.followup_doc_ids:
        bullets.append("원인 보완이 필요한 소명 건이 포함되어 있어 담당자 확인이 필요합니다.")
    return tuple(bullets)


def _section3_narrative(
    insights: ReportSection3Insights, year_month: str, client: LLMClient | None, retries: int,
) -> tuple[tuple[str, ...], bool]:
    """③ 정성 원인 해설만 LLM으로 생성한다. 금액·수치는 프롬프트에 절대 포함하지 않는다."""
    if client is None or (not insights.common_clusters and not insights.local_clusters):
        return _fallback_section3_bullets(insights), True

    allowed = _allowed_literals_for(year_month)
    # 금액·건수·비율을 전혀 포함하지 않는 순수 정성 컨텍스트만 전달
    payload = {
        "allowed_literals": list(allowed),
        "common_issues": [
            {
                "title": cluster.title,
                "common_cause": cluster.common_cause,
                "primary_tag": cluster.primary_tag.value,
                "impact_nature": cluster.impact_nature.value,
                "org_names": list(cluster.org_names),
            }
            for cluster in insights.common_clusters
        ],
        "local_issues": [
            {
                "title": cluster.title,
                "common_cause": cluster.common_cause,
                "primary_tag": cluster.primary_tag.value,
                "impact_nature": cluster.impact_nature.value,
                "org_names": list(cluster.org_names),
            }
            for cluster in insights.local_clusters[:MAX_LOCAL_ISSUES_SHOWN]
        ],
        "has_followup_items": bool(insights.followup_doc_ids),
    }
    prompt = json.dumps(payload, ensure_ascii=False)
    feedback = ""
    for _ in range(retries + 1):
        try:
            draft = client.call_structured(
                prompt + feedback, _Section3QualitativeDraft, system_prompt=SECTION3_SYSTEM_PROMPT,
            )
            verified = verify_qualitative_bullets(draft.section3_bullets, allowed)
            return tuple(verified), False
        except (LLMBudgetExceeded, OpenAIError, RuntimeError) as error:
            logger.warning("%s", type(error).__name__)
            break
        except ValueError as error:
            code = str(error).partition(":")[0]
            if code not in {"INVALID_NARRATIVE", "UNKNOWN_SLOT", "RAW_NUMBER_LEAK"}:
                code = "INVALID_NARRATIVE_SCHEMA"
            logger.warning("%s", code)
            feedback = f"\n이전 초안 검증 오류: {code}. 숫자와 금지 용어를 제거해 원인 요약만 다시 작성한다."
    return _fallback_section3_bullets(insights), True


# ---------- Markdown 조립 ----------


def _clean_label(text: str) -> str:
    return FORBIDDEN_TERMS.sub("주요 경영 지표", " ".join(text.split())) or "해당 없음"


def _inline(text: str) -> str:
    return _clean_label(text).replace("<", "&lt;").replace(">", "&gt;").replace("|", r"\|")


def _table(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    return ["| " + " | ".join(row) + " |" for row in [headers, ["---"] * len(headers), *rows]]


def _bullets(texts: Sequence[str]) -> list[str]:
    return [f"- {_inline(text)}" for text in texts]


def _gap_markdown(gap: ReportSection1Gap, slots: Mapping[str, BoundSlot]) -> list[str]:
    fields = ("BASE", "CURR", "GAP", "RATE")
    numbers = ("계획", "현재 값", "갭", "증감률")
    return [
        "## ① GAP 요약 및 기여도 분석", "", "**주요 경영 지표**", "",
        *_table(("지표", *numbers), [
            (name, *(slots[f"{prefix}_{field}"].formatted for field in fields)) for prefix, name, _ in METRICS
        ]), "", "**상위 GAP**", "",
        *_table(("조직", "계정", *numbers), [
            (_inline(row.org_name), _inline(row.account_name), *(slots[f"TOP{index}_{field}"].formatted for field in fields))
            for index, row in enumerate(gap.top_gaps, 1)
        ]), "", "**조직 × 계정 기여도**", "",
        *_table(("조직 × 계정", "건수", "건수 비중", "절대 갭", "액수 비중"), [
            (_inline(row.label), *(slots[f"CONTRIB{index}_{field}"].formatted
                                  for field in ("COUNT", "COUNT_SHARE", "AMOUNT", "AMOUNT_SHARE")))
            for index, row in enumerate(gap.contrib_by_org_account, 1)
        ]), "", *_bullets(gap.narrative_bullets),
    ]


def _trend_markdown(
    trend: ReportSection2Trend, top: Sequence[MonthlyPnl], cal: CalendarMeta, slots: Mapping[str, BoundSlot],
) -> list[str]:
    target = f"{_inline(top[0].org_name)} × {_inline(top[0].account_name)}" if top else "해당 없음"
    labels = (
        ("전년 동월비 (YoY)", "YOY_RATE"),
        ("전분기비 (QoQ)", "QOQ_RATE"),
        ("당월 영업일수", "BIZ_DAYS_CURR"),
        ("전년 동월 영업일수", "BIZ_DAYS_PY"),
        ("영업일수 차이", "BIZ_DAYS_DIFF"),
    )
    return [
        "## ② 추세 비교 및 비교 기준 제안", "",
        *_table(("항목", "결과"), [
            ("추세 비교 대상", target),
            *((label, slots[key].formatted) for label, key in labels),
            ("당월 공휴일", _inline(", ".join(dict.fromkeys(cal.holiday_names)))),
            ("추천 비교 기준", BASELINE_LABELS[trend.recommended_baseline]),
            ("추천 사유", BASELINE_REASONS[trend.baseline_reason_code]),
        ]), "", *_bullets(trend.narrative_bullets),
    ]


def _insights_markdown(
    insights: ReportSection3Insights, impact_counts: Mapping[ImpactNature, int], slots: Mapping[str, BoundSlot],
) -> list[str]:
    lines = [
        "## ③ 세부 소명 분석 (취합 인사이트)", "", "**표준 태그별 집계**", "",
        *_table(("태그", "소명 건수", "중복 제외 절대 갭"), [
            (row.tag.value, slots[f"TAG{index}_COUNT"].formatted, slots[f"TAG{index}_GAP"].formatted)
            for index, row in enumerate(insights.tag_aggregates, 1)
        ]), "", "**재무 영향 지속성 분포**", "",
        *_table(("영향 유형", "소명 건수"), [
            (nature.value, slots[f"IMPACT{index}_COUNT"].formatted) for index, nature in enumerate(impact_counts, 1)
        ]),
    ]
    for label, prefix, clusters in (("타조직 공통 이슈", "COMMON", insights.common_clusters),
                                    ("주요 국소 이슈", "LOCAL", insights.local_clusters[:MAX_LOCAL_ISSUES_SHOWN])):
        issues = [
            f"{cluster.title} ({', '.join(cluster.org_names)}) · "
            f"{slots[f'{prefix}{index}_ORG_COUNT'].formatted} 조직 · 절대 갭 {slots[f'{prefix}{index}_GAP'].formatted}"
            for index, cluster in enumerate(clusters, 1)
        ]
        if "LOCAL_MORE_COUNT" in slots and prefix == "LOCAL":
            issues.append(f"외 {slots['LOCAL_MORE_COUNT'].formatted} 국소 이슈")
        lines.extend(["", f"**{label}**", "", *_bullets(issues or ["해당 없음"])])
    lines.extend([
        "", "**보완 필요 소명**", "", *_bullets(insights.followup_doc_ids or ("해당 없음",)),
        "", *_bullets(insights.narrative_bullets),
    ])
    return lines


def build_report_r(
    pnl_rows: Sequence[MonthlyPnl],
    docs: Sequence[ExplanationDoc],
    taggings: Sequence[TaggingResult],
    clusters: Sequence[ClusterGroup],
    year_month: str,
    llm_client: LLMClient | None = None,
    *,
    top_n: int = 5,
    max_narrative_retries: int = 2,
) -> ReportR:
    MONTH_VALIDATOR.validate_python(year_month)
    if max_narrative_retries < 0:
        raise ValueError("max_narrative_retries는 0 이상이어야 합니다")

    top = top_n_gaps(pnl_rows, year_month, top_n)
    cal = calendar_meta(year_month)
    gap = _gap_section(pnl_rows, top, year_month)
    trend = _trend_section(pnl_rows, top, cal)
    insights, impact_counts = _insights_section(docs, taggings, clusters, year_month)
    slots = build_report_slots(gap, trend, insights, impact_counts=impact_counts)

    headline = _deterministic_headline(year_month, slots)
    section1_bullets = _deterministic_section1_bullets(slots)
    section2_bullets = _deterministic_section2_bullets(slots, trend)
    section3_bullets, used_fallback = _section3_narrative(insights, year_month, llm_client, max_narrative_retries)

    gap = gap.model_copy(update={"narrative_bullets": section1_bullets})
    trend = trend.model_copy(update={"narrative_bullets": section2_bullets})
    insights = insights.model_copy(update={"narrative_bullets": section3_bullets})
    markdown = "\n".join([
        f"# [{year_month}] 전사 월간 손익 갭(GAP) 요약 리포트 (기준: 연초 계획 대비)",
        "",
        f"> 한 줄 요약: {_inline(headline)}",
        "",
        *_gap_markdown(gap, slots),
        "",
        *_trend_markdown(trend, top, cal, slots),
        "",
        *_insights_markdown(insights, impact_counts, slots),
    ])
    return ReportR(
        year_month=year_month,
        executive_headline=headline,
        section1_gap_summary=gap,
        section2_trend_baseline=trend,
        section3_reason_insights=insights,
        slots=slots,
        verification_passed=True,
        used_fallback=used_fallback,
        markdown=markdown,
    )
