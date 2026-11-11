"""정답표 열 추가: 갭 종류 두 축(ERD 표기)과 원 단위 정규값 (I-1·I-2).

기존 열은 그대로 두고 새 열만 덧붙인다. 정규값 기준 단위는 1원이다(천원은 표시 형식).
ERD 대응: 단위 배수 = cell_values.cell_value_unit_multiplier, 정규값(원) = cell_value_normalized_value,
comparison_kind = gap_comparisons.gap_comparison_comparison_kind,
baseline·current_value_type = 비교 두 쪽 셀의 cell_value_value_type.
"""

GAP_AXES = {
    ("PLAN", "EST"): ("PLAN_VS_CURRENT", "PLAN", "ESTIMATE"),
    ("PLAN", "ACT"): ("PLAN_VS_CURRENT", "PLAN", "ACTUAL"),
    ("ACT_EST", ""): ("PREVIOUS_VS_CURRENT", "ESTIMATE", "ACTUAL"),
    ("EST_EST", ""): ("PREVIOUS_VS_CURRENT", "ESTIMATE", "ESTIMATE"),
}
UNIT_MULTIPLIER = {"천원": 1_000, "억원": 100_000_000}          # 단위 → 원 환산 배수
VALUE_TYPE_EN = {"실적": "ACTUAL", "추정": "ESTIMATE"}

NEW_CSV_COLS = ["comparison_kind", "baseline_value_type", "current_value_type",
                "단위 배수", "정규값(원)", "비교 기준 정규값(원)", "변동 금액(원)"]
NEW_AGG_COLS = ["comparison_kind", "baseline_value_type", "current_value_type",
                "계획 합계(원)", "해당 값 합계(원)", "변동 금액(원)"]


def gap_axes(gap_type, compare_value_type):
    """(gap_type, compare_value_type) → (comparison_kind, baseline_value_type, current_value_type)"""
    if not gap_type:
        return ("", "", "")
    try:
        return GAP_AXES[(gap_type, compare_value_type)]
    except KeyError:
        raise ValueError(f"알 수 없는 갭 종류 조합: {gap_type!r}, {compare_value_type!r}") from None


def _to_won(value, multiplier):
    return "" if value in ("", None) or multiplier == "" else round(value * multiplier)


def finish_row(row):
    """정답표 한 줄에 새 열을 덧붙인 새 dict를 돌려준다 (원래 행은 바꾸지 않는다)."""
    kind, base_type, cur_type = gap_axes(row["gap_type"], row["compare_value_type"])
    mult = UNIT_MULTIPLIER.get(row["단위"], "")
    preset = row.get("정규값(원)", "")
    return {**row, "comparison_kind": kind, "baseline_value_type": base_type, "current_value_type": cur_type,
            "단위 배수": mult,
            "정규값(원)": preset if preset != "" else _to_won(row["값"], mult),
            "비교 기준 정규값(원)": _to_won(row["비교 기준 값"], mult),
            "변동 금액(원)": _to_won(row["변동 금액"], mult)}


def finish_aggregate(row):
    """집계 정답표 한 줄에 새 열을 덧붙인다. 집계 갭은 계획 대비 실적이다."""
    k = UNIT_MULTIPLIER["천원"]
    return {**row, "comparison_kind": "PLAN_VS_CURRENT", "baseline_value_type": "PLAN",
            "current_value_type": VALUE_TYPE_EN[row["값 유형"]],
            "계획 합계(원)": _to_won(row["계획 합계(천원)"], k),
            "해당 값 합계(원)": _to_won(row["해당 값 합계(천원)"], k),
            "변동 금액(원)": _to_won(row["변동 금액"], k)}
