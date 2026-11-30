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
from reconcile.defect_detector import detect_logic_defects
from reconcile.labeling import SignDirectionConflictError, label_masked_amounts
from reconcile.masking import MaskingResult, mask_explanation_amounts

MAX_TIME_EXPR_SCAN_CHARS = 4_000
_TIME_CUE_WINDOW_CHARS = 15

# 11/29 A·B 합의 + #452 리뷰 반영:
# - `{시점}(으)로 이연/이월/연기/순연` 형태를 해소 시점 명시로 인정(03 문서 143행, history_13m 실측).
# - 시점↔회수 단서 양방향(시점 선행 / 단서 선행)은 같은 절(`.!?。;` 미횡단) 0~15자 창에서만 인정.
# - 과거 지시어(`지난`/`작년`)·부정 표현(`불가`/`미정` 등)·완료 표현(`입금 완료`)은 제외하고,
#   고정 폭 수량자와 입력 길이 상한으로 선형 시간을 보장한다.
_TIME_POINT_PATTERN = (
    r"(?<!지난 )(?<!지난)(?<!작년 )(?<!작년)"
    r"(?:(?<![가-힣])(?:익월|차월|내달|내년|익년|차년도|익분기|차분기|연내|연말|년말|상반기|하반기"
    r"|다음[ \u00a0]{0,2}(?:달|분기|해|연도))"
    r"|(?<!\d)[1-4][ \u00a0]{0,2}분기"
    r"|(?<![A-Za-z0-9])(?:Q[1-4]|[1-4]Q)(?![A-Za-z0-9])"
    r"|(?<!\d)(?:19|20)\d{2}[-./](?:1[0-2]|0?[1-9])(?!\d)"
    r"|(?<!\d)(?:1[0-2]|[1-9])월)"
)
_RECOVERY_NEG_LOOKAHEAD = (
    r"(?!(?:[ \u00a0]{0,2}(?:일정|시점|시기|계획|여부|가능성)[은는이가]?)?"
    r"[ \u00a0]{0,2}(?:불가|미정|불투명|불확실|어려|곤란|지연|실패|무산|못))"
)
_RECOVERY_CUE_PATTERN = (
    rf"(?:회수|환입|정상화|해소|재집행|만회|상환|입금)"
    rf"{_RECOVERY_NEG_LOOKAHEAD}"
    rf"(?![ \u00a0]{{0,2}}완료)"
)
_GAP_PATTERN = rf"[^.!?。;]{{0,{_TIME_CUE_WINDOW_CHARS}}}?"
_FUTURE_MARKER_PATTERN = r"(?:[ \u00a0]{0,2}(?:중|말|초|내))?(?:에)?[ \u00a0]{0,2}(?:예정|목표|까지|경(?![가-힣]))"
_RECOVERY_TIME_EXPR_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(rf"{_TIME_POINT_PATTERN}(?:으로|로)[ \u00a0]{{0,2}}(?:이연|이월|연기|순연){_RECOVERY_NEG_LOOKAHEAD}"),
    re.compile(rf"{_TIME_POINT_PATTERN}{_GAP_PATTERN}{_RECOVERY_CUE_PATTERN}"),
    re.compile(rf"{_RECOVERY_CUE_PATTERN}{_GAP_PATTERN}{_TIME_POINT_PATTERN}{_FUTURE_MARKER_PATTERN}"),
)


def _has_recovery_time_expression(raw_text: str) -> bool:
    window = raw_text[:MAX_TIME_EXPR_SCAN_CHARS]
    return any(pattern.search(window) is not None for pattern in _RECOVERY_TIME_EXPR_PATTERNS)


def _collect_detected_defects(
    items: Sequence[MentionedAmountItem],
    raw_text: str,
    extra_defects: Sequence[str],
    logic_defects: Sequence[str] = (),
) -> tuple[str, ...]:
    defects = list(dict.fromkeys((*extra_defects, *logic_defects)))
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


def _run_labeling(
    raw_text: str,
    llm_client: LLMClient,
    *,
    account_name: str | None,
    sheet_type: SheetType | None,
    doc_index: int,
) -> tuple[MaskingResult, tuple[MentionedAmountItem, ...], bool]:
    mask_result = mask_explanation_amounts(raw_text, doc_index=doc_index)
    if not mask_result.slots:
        return mask_result, (), False
    try:
        items = label_masked_amounts(
            mask_result, llm_client, account_name=account_name, sheet_type=sheet_type,
        )
        return mask_result, items, False
    except SignDirectionConflictError:
        return mask_result, (), True


def reconcile_explanation(
    raw_text: str,
    target_gap: int,
    llm_client: LLMClient,
    *,
    account_name: str | None = None,
    sheet_type: SheetType | None = None,
    doc_index: int = 1,
    extra_defects: Sequence[str] = (),
    enable_logic_defects: bool = False,
    defect_llm_client: LLMClient | None = None,
    defect_model: str | None = None,
    linked_cell_gaps: Sequence[int] | None = None,
    tolerance_rate: Decimal = DEFAULT_MATERIALITY_RATE,
    tolerance_abs_krw_thousand: int = DEFAULT_MATERIALITY_ABS_KRW_THOUSAND,
) -> tuple[tuple[MentionedAmountItem, ...], ReconciliationSummary]:
    """소명 원문 1건에 대해 마스킹 → 구조 라벨링 → (선택) 논리 결함 판정 → 천원 정수 정산을 수행한다.

    `enable_logic_defects=True`이면 `detect_logic_defects`를 `account_name`과 함께 독립 호출해
    `extra_defects`와 합산한다(전용 `defect_llm_client`는 `max_tokens=256`, `timeout_seconds=15` 권장).
    전파 예외: `LabelingProtocolError`, `LLMBudgetExceeded`, (`enable_logic_defects=True` 시) `RuntimeError`·`ValueError`·`TypeError`.
    """
    if not isinstance(enable_logic_defects, bool):
        raise TypeError(f"enable_logic_defects는 bool이어야 합니다: {enable_logic_defects!r}")
    mask_result, items, sign_conflict = _run_labeling(
        raw_text, llm_client, account_name=account_name, sheet_type=sheet_type, doc_index=doc_index,
    )
    logic_defects = (
        detect_logic_defects(raw_text, defect_llm_client or llm_client, account_name=account_name, model=defect_model)
        if enable_logic_defects else ()
    )
    detected_defects = _collect_detected_defects(items, raw_text, extra_defects, logic_defects)
    summary = reconcile_amounts(
        target_gap, items, raw_text=raw_text,
        unit_check_rejections=mask_result.unit_rejections, percent_reference_items=mask_result.percent_refs,
        detected_defects=detected_defects, linked_cell_gaps=linked_cell_gaps,
        sign_direction_conflict=sign_conflict, tolerance_rate=tolerance_rate,
        tolerance_abs_krw_thousand=tolerance_abs_krw_thousand,
    )
    return items, summary
