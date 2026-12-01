"""P2 F5 소명 금액 정산기 (담당 A, FR-M6-14 · CELL-207).

`reconcile/labeling.py`(담당 B)가 구조 라벨링·1:1 검증·부호 충돌 차단을 마친
`tuple[MentionedAmountItem, ...]`와 `masking.py`의 거절 사유·비율 참고 항목을 받아
100% Python(`StrictInt` 천원 + `Decimal` 비율)으로 합산·상태 판정·보완 질문을 산출한다.

패키지 경계 규칙(`AGENTS.md` 4장 3번):
- `contracts.py`, `gates.py`와 표준 라이브러리만 참조한다(`audit/`·`qna/`·`llm_client` 미import).
- 합산 대상(leaf) 0건(금액 미기재·비교 기준 금액(`NEUTRAL`) 또는 소계만 존재·모든 항목 거절) → `ReconciliationStatus.NO_AMOUNT_MENTIONED`.
- `is_range_match=True` → `status=MATCHED`, `explained_sum=target_gap`, `unexplained_gap=0`.
- `within_materiality_tolerance`는 보완 질문 억제·우선순위용 별도 플래그이며 상태를 바꾸지 않는다.

입력 계약(11/29 담당 B 합의 완료):
- a. 마스킹이 거절한 항목은 `items`에 넣지 않고 사유만 `MaskingResult.unit_rejections`에서 진입점이 `unit_check_rejections`로 넘긴다.
- b. 비율은 `PercentReferenceItem` 한 곳으로만 넘긴다(`items`에는 `unit=PERCENT` 항목을 넣지 않는다).
- c. `has_approximate_item`은 항목의 `is_approximate`만 본다. 범위 항목은 파서·마스킹 단계에서 `is_approximate=True`로 넘긴다.
- d. 자식 없는 단독 변동액은 `is_duplicate_or_subtotal=False`가 원칙이며, 비교 기준 금액(`NEUTRAL`)·소계만 남아 합산 대상(leaf)이 0건이면 `NO_AMOUNT_MENTIONED`로 판정한다.
- e. `MISSING_RECOVERY_MONTH`(`회수시점_누락_이연`) 면제는 정산기가 `raw_text`에 대해 `gates.evaluate_reversal_gate(raw_text).exempt_missing_recovery_month`를 호출해 처리한다.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from contracts import (
    AmountDirection,
    AmountUnit,
    MentionedAmountItem,
    PercentReferenceItem,
    ReconciliationStatus,
    ReconciliationSummary,
)
from gates import evaluate_reversal_gate

DEFAULT_MATERIALITY_RATE = Decimal("0.10")           # 절대 갭의 10%
DEFAULT_MATERIALITY_ABS_KRW_THOUSAND = 50_000        # 또는 절대 5천만원(50,000천원)
_RATE_QUANT = Decimal("0.0001")
_EOK_QUANT = Decimal("0.01")
_KRW_THOUSAND_PER_EOK = Decimal(100_000)

_DEFECT_QUESTION_MAP: dict[str, str] = {
    "동어반복_단순재진술": (
        "[원인 보완] 단순 수치 증감 표현 외에 구체적인 운영 원인(물량·단가·프로젝트·채용 등)을 명시해 주세요."
    ),
    "원인불명_추상표현": (
        "[구체화 요청] '기타 내부 이슈/시장 상황' 등 추상 표현의 구체적 이벤트명과 영향 금액을 보완해 주세요."
    ),
    "회수시점_누락_이연": (
        "[이연 시점] '이연/이월'로 기재한 항목이 어느 월/분기에 실제 반영(해소)될 예정인지 명시해 주세요."
    ),
    "MISSING_RECOVERY_MONTH": (
        "[이연 시점] '이연/이월'로 기재한 항목이 어느 월/분기에 실제 반영(해소)될 예정인지 명시해 주세요."
    ),
}
_RECOVERY_DEFECT_CODES = frozenset({"MISSING_RECOVERY_MONTH", "회수시점_누락_이연"})


@dataclass(frozen=True)
class _PreparedItems:
    leaf_bounds: tuple[tuple[int, int], ...]
    has_range_item: bool
    has_approximate_item: bool
    has_unassigned_cell: bool
    rejections: tuple[str, ...]
    percent_refs: tuple[PercentReferenceItem, ...]


def _require_strict_int(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name}은 bool이 아닌 int(천원)여야 합니다: {value!r}")
    return value


def _require_non_negative_decimal(value: object, name: str) -> Decimal:
    if isinstance(value, (bool, float)) or not isinstance(value, Decimal):
        raise TypeError(f"{name}은 Decimal이어야 합니다(float 금지): {value!r}")
    if not value.is_finite() or value < 0:
        raise ValueError(f"{name}은 0 이상의 유한한 Decimal이어야 합니다: {value!r}")
    return value


def _format_eok(krw_thousand: int, *, signed: bool = True) -> str:
    if abs(krw_thousand) < 100_000:
        if not signed:
            return f"{abs(krw_thousand):,}천원"
        return "0천원" if krw_thousand == 0 else f"{krw_thousand:+,}천원"
    eok = (Decimal(krw_thousand) / _KRW_THOUSAND_PER_EOK).quantize(_EOK_QUANT, rounding=ROUND_HALF_UP)
    if signed:
        return f"{eok:+.2f}억원"
    return f"{abs(eok):.2f}억원"


def _signed_item_bounds(item: MentionedAmountItem) -> tuple[int, int, bool]:
    """유효 leaf 항목 1건의 부호 적용 천원 구간 `(low, high, is_range)`를 산출한다(이중 부호 반전 금지)."""
    if item.normalized_min_krw_thousand is not None and item.normalized_max_krw_thousand is not None:
        raw_low, raw_high = item.normalized_min_krw_thousand, item.normalized_max_krw_thousand
    else:
        assert item.normalized_krw_thousand is not None
        raw_low = raw_high = item.normalized_krw_thousand

    if item.direction is AmountDirection.INCREASE:
        if raw_low < 0 or raw_high < 0:
            raise ValueError(f"INCREASE 항목에 음수 금액을 넣을 수 없습니다: {item.raw_text}")
        return raw_low, raw_high, raw_low != raw_high

    if raw_low < 0 < raw_high:
        raise ValueError(f"단일 항목 범위에 음수와 양수가 섞일 수 없습니다: {item.raw_text}")
    neg_a, neg_b = -abs(raw_low), -abs(raw_high)
    return min(neg_a, neg_b), max(neg_a, neg_b), neg_a != neg_b


def _prepare_items(
    items: Sequence[MentionedAmountItem],
    unit_check_rejections: Sequence[str],
    percent_reference_items: Sequence[PercentReferenceItem],
) -> _PreparedItems:
    rejections = [r.strip() for r in unit_check_rejections if r and r.strip()]
    pct_refs = list(percent_reference_items)
    bounds: list[tuple[int, int]] = []
    has_range = False
    has_approx = False
    has_unassigned = False

    for item in items:
        if item.is_duplicate_or_subtotal or item.direction is AmountDirection.NEUTRAL:
            continue
        if item.unit is AmountUnit.PERCENT:
            pct_refs.append(
                PercentReferenceItem(
                    raw_text=item.raw_text,
                    percent_str=item.amount_str,
                    direction=item.direction,
                    percent_base=item.percent_base,
                )
            )
            continue
        has_value = (
            item.normalized_krw_thousand is not None
            or (item.normalized_min_krw_thousand is not None and item.normalized_max_krw_thousand is not None)
        )
        if item.unit is AmountUnit.UNKNOWN or not has_value:
            rejections.append(f"단위 미상 또는 환산 불가 금액 제외: {item.raw_text}")
            continue
        low, high, is_range = _signed_item_bounds(item)
        bounds.append((low, high))
        has_range = has_range or is_range
        has_approx = has_approx or item.is_approximate
        has_unassigned = has_unassigned or (item.target_cell is None)

    return _PreparedItems(
        leaf_bounds=tuple(bounds),
        has_range_item=has_range,
        has_approximate_item=has_approx,
        has_unassigned_cell=has_unassigned,
        rejections=tuple(rejections),
        percent_refs=tuple(pct_refs),
    )


def _compute_explained(
    target_gap: int,
    leaf_bounds: tuple[tuple[int, int], ...],
    has_range_item: bool,
) -> tuple[int, int, bool, int | None, int | None]:
    """`(explained_sum, unexplained_gap, is_range_match, min_val, max_val)`를 계산한다."""
    sum_min = sum(low for low, _ in leaf_bounds)
    sum_max = sum(high for _, high in leaf_bounds)
    if not has_range_item:
        return sum_min, target_gap - sum_min, False, None, None
    if sum_min <= target_gap <= sum_max:
        return target_gap, 0, True, sum_min, sum_max
    nearest = sum_min if target_gap < sum_min else sum_max
    return nearest, target_gap - nearest, False, sum_min, sum_max


def _classify_status(target_gap: int, explained_sum: int, is_range_match: bool) -> ReconciliationStatus:
    if is_range_match or explained_sum == target_gap:
        return ReconciliationStatus.MATCHED
    if target_gap * explained_sum < 0:
        return ReconciliationStatus.SIGN_MISMATCH
    if abs(explained_sum) < abs(target_gap):
        return ReconciliationStatus.UNDER_EXPLAINED
    return ReconciliationStatus.OVER_EXPLAINED


def _coverage_rate(target_gap: int, explained_sum: int) -> Decimal | None:
    if target_gap == 0:
        return None
    return (Decimal(explained_sum) / Decimal(target_gap)).quantize(_RATE_QUANT, rounding=ROUND_HALF_UP)


def _is_within_materiality(
    target_gap: int,
    unexplained_gap: int,
    status: ReconciliationStatus,
    tolerance_rate: Decimal,
    tolerance_abs_krw_thousand: int,
) -> bool:
    if status not in (ReconciliationStatus.UNDER_EXPLAINED, ReconciliationStatus.OVER_EXPLAINED):
        return False
    allowed = max(Decimal(abs(target_gap)) * tolerance_rate, Decimal(tolerance_abs_krw_thousand))
    return Decimal(abs(unexplained_gap)) <= allowed


def _status_followup_question(
    *,
    target_gap: int,
    explained_sum: int,
    unexplained_gap: int,
    status: ReconciliationStatus,
    within_materiality: bool,
    sign_direction_conflict: bool,
) -> str | None:
    if status is ReconciliationStatus.NO_AMOUNT_MENTIONED:
        if sign_direction_conflict:
            return (
                f"[부호 확인] 소명 문장의 명시 부호(+/-)와 증감 방향이 서로 충돌하여 "
                f"실제 갭 {_format_eok(target_gap)}에 대한 금액 합산을 중단했습니다. "
                "증감 방향과 금액 부호를 확인해 주세요."
            )
        return (
            f"[금액 미기재] 실제 갭 {_format_eok(target_gap)}에 대한 원인별 금액 내역이 확인되지 않았습니다. "
            "주요 원인별 금액을 기입해 주세요."
        )
    if status is ReconciliationStatus.SIGN_MISMATCH:
        return (
            f"[방향 불일치] 실제 갭은 {_format_eok(target_gap)}이나 소명 합계는 반대 방향({_format_eok(explained_sum)})입니다. "
            "증감 방향과 금액 부호를 확인해 주세요."
        )
    if status is ReconciliationStatus.UNDER_EXPLAINED and not within_materiality:
        return (
            f"[금액 미소명] 실제 갭 {_format_eok(target_gap)} 중 {_format_eok(explained_sum)}만 소명되어 "
            f"미소명 잔액 {_format_eok(unexplained_gap)}이 남아 있습니다. 잔액의 주요 원인 항목과 금액을 회신해 주세요."
        )
    if status is ReconciliationStatus.OVER_EXPLAINED and not within_materiality:
        return (
            f"[금액 초과] 소명 합계({_format_eok(explained_sum)})가 실제 갭({_format_eok(target_gap)})을 "
            f"{_format_eok(unexplained_gap, signed=False)} 초과합니다. 중복 기재, 단위 오기 또는 상쇄(감소) 요인 누락을 확인해 주세요."
        )
    return None


def _build_followup_questions(
    *,
    target_gap: int,
    explained_sum: int,
    unexplained_gap: int,
    status: ReconciliationStatus,
    within_materiality: bool,
    sign_direction_conflict: bool,
    rejections: tuple[str, ...],
    needs_cell_split: bool,
    combined_offset: bool,
    detected_defects: Sequence[str],
) -> tuple[str, ...]:
    questions: list[str] = []
    status_q = _status_followup_question(
        target_gap=target_gap, explained_sum=explained_sum, unexplained_gap=unexplained_gap,
        status=status, within_materiality=within_materiality,
        sign_direction_conflict=sign_direction_conflict,
    )
    if status_q:
        questions.append(status_q)
    if rejections:
        questions.append(
            f"[단위 확인] 단위 미상 또는 비정수 천원 금액 {len(rejections)}건이 합산에서 제외되었습니다. 정확한 단위와 금액을 확인해 주세요."
        )
    if needs_cell_split:
        offset_note = " (연결 셀 간 증감 부호 상쇄가 존재합니다)" if combined_offset else ""
        questions.append(f"[셀 분리 요청] 다중 셀 연결 항목의 셀별 금액을 분리해 기재해 주세요.{offset_note}")
    for defect in detected_defects:
        mapped = _DEFECT_QUESTION_MAP.get(defect)
        if mapped and mapped not in questions:
            questions.append(mapped)
    return tuple(questions)


def _resolve_multi_cell_flags(
    linked_cell_gaps: Sequence[int] | None,
    has_unassigned_cell: bool,
) -> tuple[bool, bool]:
    if not linked_cell_gaps:
        return False, False
    cell_gaps = tuple(_require_strict_int(g, "linked_cell_gaps") for g in linked_cell_gaps)
    if len(cell_gaps) < 2:
        return False, False
    needs_split = has_unassigned_cell
    has_offset = any(g > 0 for g in cell_gaps) and any(g < 0 for g in cell_gaps)
    return needs_split, has_offset


def _filter_defects(detected_defects: Sequence[str], raw_text: str | None) -> tuple[str, ...]:
    deduped = tuple(dict.fromkeys(detected_defects))
    if raw_text is None:
        return deduped
    if not isinstance(raw_text, str):
        raise TypeError(f"raw_text는 문자열 또는 None이어야 합니다: {raw_text!r}")
    if raw_text.strip() and evaluate_reversal_gate(raw_text).exempt_missing_recovery_month:
        return tuple(d for d in deduped if d not in _RECOVERY_DEFECT_CODES)
    return deduped


def _validate_reconcile_args(
    target_gap: int,
    items: Sequence[MentionedAmountItem],
    tolerance_rate: Decimal,
    tolerance_abs_krw_thousand: int,
    sign_direction_conflict: bool,
) -> tuple[int, Decimal, int]:
    gap = _require_strict_int(target_gap, "target_gap")
    rate = _require_non_negative_decimal(tolerance_rate, "tolerance_rate")
    abs_tol = _require_strict_int(tolerance_abs_krw_thousand, "tolerance_abs_krw_thousand")
    if abs_tol < 0:
        raise ValueError(f"tolerance_abs_krw_thousand는 0 이상이어야 합니다: {abs_tol}")
    if not isinstance(sign_direction_conflict, bool):
        raise TypeError(f"sign_direction_conflict는 bool이어야 합니다: {sign_direction_conflict!r}")
    if sign_direction_conflict and items:
        raise ValueError("sign_direction_conflict=True일 때는 items가 비어 있어야 합니다")
    return gap, rate, abs_tol


def reconcile_amounts(
    target_gap: int,
    items: Sequence[MentionedAmountItem],
    *,
    raw_text: str | None = None,
    unit_check_rejections: Sequence[str] = (),
    percent_reference_items: Sequence[PercentReferenceItem] = (),
    detected_defects: Sequence[str] = (),
    linked_cell_gaps: Sequence[int] | None = None,
    sign_direction_conflict: bool = False,
    tolerance_rate: Decimal = DEFAULT_MATERIALITY_RATE,
    tolerance_abs_krw_thousand: int = DEFAULT_MATERIALITY_ABS_KRW_THOUSAND,
) -> ReconciliationSummary:
    """구조 라벨링 완료 금액 항목을 천원 정수로 합산해 정합 상태와 보완 질문을 산출한다."""
    gap, rate, abs_tol = _validate_reconcile_args(
        target_gap, items, tolerance_rate, tolerance_abs_krw_thousand, sign_direction_conflict,
    )
    prep = _prepare_items(items, unit_check_rejections, percent_reference_items)
    needs_split, has_offset = _resolve_multi_cell_flags(linked_cell_gaps, prep.has_unassigned_cell)
    active_defects = _filter_defects(detected_defects, raw_text)

    if not prep.leaf_bounds:
        status, explained, unexplained = ReconciliationStatus.NO_AMOUNT_MENTIONED, 0, gap
        is_range_match, exp_min, exp_max, within_mat = False, None, None, False
    else:
        explained, unexplained, is_range_match, exp_min, exp_max = _compute_explained(
            gap, prep.leaf_bounds, prep.has_range_item,
        )
        status = _classify_status(gap, explained, is_range_match)
        within_mat = _is_within_materiality(gap, unexplained, status, rate, abs_tol)

    questions = _build_followup_questions(
        target_gap=gap, explained_sum=explained, unexplained_gap=unexplained,
        status=status, within_materiality=within_mat, sign_direction_conflict=sign_direction_conflict,
        rejections=prep.rejections, needs_cell_split=needs_split, combined_offset=has_offset,
        detected_defects=active_defects,
    )
    return ReconciliationSummary(
        target_gap=gap, explained_sum=explained, unexplained_gap=unexplained,
        coverage_rate=_coverage_rate(gap, explained), status=status,
        has_approximate_item=prep.has_approximate_item if prep.leaf_bounds else False,
        is_range_match=is_range_match, within_materiality_tolerance=within_mat,
        explained_min_krw_thousand=exp_min, explained_max_krw_thousand=exp_max,
        unit_check_rejections=prep.rejections, percent_reference_items=prep.percent_refs,
        needs_cell_split_followup=needs_split, combined_gap_has_offset=has_offset,
        sign_direction_conflict=sign_direction_conflict, detected_defects=active_defects,
        followup_questions=questions,
    )
