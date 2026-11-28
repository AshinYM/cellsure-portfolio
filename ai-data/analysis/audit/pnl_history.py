"""F6 연월 창 계산 및 MonthlyPnl 전월 갭 조회 순수 함수 모듈 (담당 B, CELL-207).

패키지 경계 규칙(`AGENTS.md` 4장 3번)에 따라 공용 `contracts.py`만 참조하며,
금액·비교 연산은 천원 정수(`int`)로만 수행한다(`float` 금지).
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
import re

from contracts import YEAR_MONTH_PATTERN, MonthlyPnl

_YEAR_MONTH_RE = re.compile(YEAR_MONTH_PATTERN)
CellMonthKey = tuple[str, str, str]


def _parse_year_month(year_month: str) -> tuple[int, int]:
    if not isinstance(year_month, str) or not _YEAR_MONTH_RE.fullmatch(year_month):
        raise ValueError(f"유효한 연월(YYYY-MM) 형식이 아닙니다: {year_month!r}")
    return int(year_month[:4]), int(year_month[5:])


def _to_month_ordinal(year_month: str) -> int:
    year, month = _parse_year_month(year_month)
    return year * 12 + (month - 1)


def shift_year_month(year_month: str, delta_months: int) -> str:
    """연월 문자열(`YYYY-MM`)을 달력 기준으로 `delta_months`만큼 이동한다."""
    total = _to_month_ordinal(year_month) + delta_months
    year, month_zero = divmod(total, 12)
    return f"{year:04d}-{month_zero + 1:02d}"


def previous_months(year_month: str, count: int) -> tuple[str, ...]:
    """당월(`t`)을 제외한 직전 `count`개월(`t-count ~ t-1`)을 과거순으로 반환한다."""
    if count < 1:
        raise ValueError(f"count는 1 이상이어야 합니다: {count}")
    return tuple(shift_year_month(year_month, -offset) for offset in range(count, 0, -1))


def extract_adjacent_months(year_months: Iterable[str]) -> frozenset[str]:
    """달력상 인접한(1개월 차이) 2개월 이상 구간에 속하는 연월 집합을 반환한다."""
    unique_sorted = sorted(set(year_months), key=_to_month_ordinal)
    adjacent: set[str] = set()
    for prev_ym, curr_ym in zip(unique_sorted, unique_sorted[1:]):
        if _to_month_ordinal(curr_ym) - _to_month_ordinal(prev_ym) == 1:
            adjacent.add(prev_ym)
            adjacent.add(curr_ym)
    return frozenset(adjacent)


def build_pnl_gap_index(monthly_pnl: Sequence[MonthlyPnl]) -> dict[CellMonthKey, int]:
    """`MonthlyPnl` 목록을 `(org_id, account_code, year_month) -> gap_amount(천원 int)`로 색인한다."""
    index: dict[CellMonthKey, int] = {}
    for row in monthly_pnl:
        key: CellMonthKey = (row.org_id, row.account_code, row.year_month)
        if key in index:
            raise ValueError(f"중복된 MonthlyPnl 키가 있습니다: {key}")
        index[key] = row.gap_amount
    return index


def get_cell_gap(
    pnl_index: Mapping[CellMonthKey, int],
    org_id: str,
    account_code: str,
    year_month: str,
) -> int:
    """셀×연월의 갭 금액(천원 정수)을 조회한다. `MonthlyPnl` 행이 없으면 0으로 간주한다."""
    return pnl_index.get((org_id, account_code, year_month), 0)


def has_valid_prior_reversal_gap(
    pnl_index: Mapping[CellMonthKey, int],
    *,
    org_id: str,
    account_code: str,
    year_month: str,
    curr_gap: int,
    window_months: int = 2,
) -> bool:
    """직전 N개월(`t-2 ~ t-1`) 중 반대 부호이면서 `abs(prev_gap) * 2 >= abs(curr_gap)`인 달이 있는지 판정한다."""
    if curr_gap == 0:
        return False
    for prev_ym in previous_months(year_month, window_months):
        prev_gap = get_cell_gap(pnl_index, org_id, account_code, prev_ym)
        if prev_gap * curr_gap < 0 and abs(prev_gap) * 2 >= abs(curr_gap):
            return True
    return False
