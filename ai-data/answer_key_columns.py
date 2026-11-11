"""정답표 열 추가: 갭 종류 두 축(ERD 이름) (I-1·I-2).

기존 열은 그대로 두고 새 열만 덧붙인다. 금액은 천원 기준이라 원 단위 열은 두지 않는다
(정규값 기준 단위 천원, 사용자 결정 11/11).
- gap_comparison_comparison_kind: ERD gap_comparisons 열 (PLAN_VS_CURRENT / PREVIOUS_VS_CURRENT)
- baseline_value_type, current_value_type: ERD에 없는 이름. 비교 양쪽 셀의 cell_value_value_type 값이다
"""

GAP_AXES = {
    ("PLAN", "EST"): ("PLAN_VS_CURRENT", "PLAN", "ESTIMATE"),
    ("PLAN", "ACT"): ("PLAN_VS_CURRENT", "PLAN", "ACTUAL"),
    ("ACT_EST", ""): ("PREVIOUS_VS_CURRENT", "ESTIMATE", "ACTUAL"),
    ("EST_EST", ""): ("PREVIOUS_VS_CURRENT", "ESTIMATE", "ESTIMATE"),
}
VALUE_TYPE_EN = {"실적": "ACTUAL", "추정": "ESTIMATE"}

GAP_COLS = ["gap_comparison_comparison_kind", "baseline_value_type", "current_value_type"]
NEW_CSV_COLS = list(GAP_COLS)
NEW_AGG_COLS = list(GAP_COLS)


def gap_axes(gap_type, compare_value_type):
    """(gap_type, compare_value_type) → (gap_comparison_comparison_kind, baseline_value_type, current_value_type)"""
    if not gap_type:
        return ("", "", "")
    try:
        return GAP_AXES[(gap_type, compare_value_type)]
    except KeyError:
        raise ValueError(f"알 수 없는 갭 종류 조합: {gap_type!r}, {compare_value_type!r}") from None


def finish_row(row):
    """정답표 한 줄에 갭 종류 세 열을 덧붙인 새 dict를 돌려준다 (원래 행은 바꾸지 않는다)."""
    return {**row, **dict(zip(GAP_COLS, gap_axes(row["gap_type"], row["compare_value_type"])))}


def finish_aggregate(row):
    """집계 정답표 한 줄에 갭 종류 세 열을 덧붙인다. 집계 갭은 계획 대비 실적이다."""
    return {**row, "gap_comparison_comparison_kind": "PLAN_VS_CURRENT", "baseline_value_type": "PLAN",
            "current_value_type": VALUE_TYPE_EN[row["값 유형"]]}
