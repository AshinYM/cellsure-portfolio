"""P2 F5 소명 금액 정합성 검증 파이프라인 진입점 (담당 A, FR-M6-14 · CELL-207).

마스킹(`masking.py`) → 구조 라벨링(`labeling.py`) → 금액 정산(`amount_reconciler.py`)을
단일 공개 함수 `reconcile_explanation`으로 연결한다.
- 유효 금액 슬롯이 0건이면 LLM을 호출하지 않는다(호출 0회).
- `SignDirectionConflictError`는 진입점에서 잡아 `items=()`, `sign_direction_conflict=True`로 정산한다.
- 이연(`ImpactNature.TIMING`) leaf 항목에 `expected_reversal_month`가 비어 있고 원문에
  회수 시점 표현이 없을 때만 `MISSING_RECOVERY_MONTH`를 부여한다(역분개 면제는 정산기가 처리).
"""
from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
import re

from contracts import ImpactNature, MentionedAmountItem, ReconciliationSummary, SheetType
from llm_client import LLMClient
from reconcile.amount_reconciler import (
    DEFAULT_MATERIALITY_ABS_KRW_THOUSAND,
    DEFAULT_MATERIALITY_RATE,
    reconcile_amounts,
)
from reconcile.labeling import SignDirectionConflictError, label_masked_amounts
from reconcile.masking import mask_explanation_amounts

MAX_TIME_EXPR_SCAN_CHARS = 4_000

# 11/29 A·B 합의: labeling이 YYYY-MM만 받으므로 원문에 시점 표현 뒤 0~15자 내 회수 단서가
# 함께 있을 때만 회수월 누락을 면제한다. 고정 폭 수량자와 입력 길이 상한으로 선형 시간을 보장한다.
_TIME_POINT_PATTERN = (
    r"(?:(?<![가-힣])(?:익월|차월|내달|내년|익년|차년도|익분기|차분기|연내|연말|년말|상반기|하반기"
    r"|다음[ \u00a0]{0,2}(?:달|분기|해|연도))"
    r"|(?<!\d)[1-4][ \u00a0]{0,2}분기"
    r"|(?<![A-Za-z0-9])(?:Q[1-4]|[1-4]Q)(?![A-Za-z0-9])"
    r"|(?<!\d)(?:19|20)\d{2}[-./](?:1[0-2]|0?[1-9])(?!\d)"
    r"|(?<!\d)(?:1[0-2]|[1-9])월)"
)
_RECOVERY_NEG_LOOKAHEAD = (
    r"(?!(?:[ \u00a0]{0,2}(?:일정|시점|시기|계획|여부|가능성)[은는이가]?)?"
    r"[ \u00a0]{0,2}(?:불가|미정|불투명|불확실|어려|곤란))"
)
_RECOVERY_CUE_PATTERN = rf"(?:회수|환입|정상화|해소|재집행|만회|상환|입금){_RECOVERY_NEG_LOOKAHEAD}"
_RECOVERY_TIME_EXPR_RE = re.compile(rf"{_TIME_POINT_PATTERN}[\s\S]{{0,15}}?{_RECOVERY_CUE_PATTERN}")


def _has_recovery_time_expression(raw_text: str) -> bool:
    return bool(_RECOVERY_TIME_EXPR_RE.search(raw_text[:MAX_TIME_EXPR_SCAN_CHARS]))


def _collect_detected_defects(
    items: Sequence[MentionedAmountItem],
    raw_text: str,
    extra_defects: Sequence[str],
) -> tuple[str, ...]:
    defects = list(extra_defects)
    has_unscheduled_timing = any(
        (not item.is_duplicate_or_subtotal)
        and item.impact_nature is ImpactNature.TIMING
        and not (item.expected_reversal_month and item.expected_reversal_month.strip())
        for item in items
    )
    if has_unscheduled_timing and not _has_recovery_time_expression(raw_text):
        if "MISSING_RECOVERY_MONTH" not in defects:
            defects.append("MISSING_RECOVERY_MONTH")
    return tuple(defects)


def reconcile_explanation(
    raw_text: str,
    target_gap: int,
    llm_client: LLMClient,
    *,
    account_name: str | None = None,
    sheet_type: SheetType | None = None,
    doc_index: int = 1,
    extra_defects: Sequence[str] = (),
    linked_cell_gaps: Sequence[int] | None = None,
    tolerance_rate: Decimal = DEFAULT_MATERIALITY_RATE,
    tolerance_abs_krw_thousand: int = DEFAULT_MATERIALITY_ABS_KRW_THOUSAND,
) -> tuple[tuple[MentionedAmountItem, ...], ReconciliationSummary]:
    """소명 원문 1건에 대해 마스킹 → 구조 라벨링 → 천원 정수 정산을 수행한다."""
    mask_result = mask_explanation_amounts(raw_text, doc_index=doc_index)
    sign_conflict = False
    if not mask_result.slots:
        items: tuple[MentionedAmountItem, ...] = ()
    else:
        try:
            items = label_masked_amounts(
                mask_result, llm_client, account_name=account_name, sheet_type=sheet_type,
            )
        except SignDirectionConflictError:
            items = ()
            sign_conflict = True

    detected_defects = _collect_detected_defects(items, raw_text, extra_defects)
    summary = reconcile_amounts(
        target_gap,
        items,
        raw_text=raw_text,
        unit_check_rejections=mask_result.unit_rejections,
        percent_reference_items=mask_result.percent_refs,
        detected_defects=detected_defects,
        linked_cell_gaps=linked_cell_gaps,
        sign_direction_conflict=sign_conflict,
        tolerance_rate=tolerance_rate,
        tolerance_abs_krw_thousand=tolerance_abs_krw_thousand,
    )
    return items, summary
