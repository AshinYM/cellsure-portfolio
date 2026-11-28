"""F6 `audit/pnl_history.py` 순수 함수 오프라인 단위 테스트."""
from __future__ import annotations

import pytest

from audit.pnl_history import (
    build_pnl_gap_index,
    extract_adjacent_months,
    get_cell_gap,
    has_valid_prior_reversal_gap,
    previous_months,
    shift_year_month,
)
from contracts import MonthlyPnl, SheetType, ValueType, gap_rate_of


def _make_pnl(
    year_month: str,
    *,
    org_id: str = "ORG_MKT",
    account_code: str = "OPEX_02",
    base_amount: int = 50_000,
    curr_amount: int = 60_000,
) -> MonthlyPnl:
    year, month = int(year_month[:4]), int(year_month[5:])
    gap = curr_amount - base_amount
    return MonthlyPnl(
        fiscal_year=year,
        month=month,
        year_month=year_month,
        value_type=ValueType.ACTUAL,
        org_id=org_id,
        org_name="마케팅본부",
        sheet_type=SheetType.OPEX,
        account_code=account_code,
        account_name="광고선전비",
        base_amount=base_amount,
        curr_amount=curr_amount,
        gap_amount=gap,
        gap_rate=gap_rate_of(base_amount, gap),
    )


def test_shift_and_previous_months_across_year_boundary() -> None:
    assert shift_year_month("2026-01", -1) == "2025-12"
    assert shift_year_month("2025-12", 1) == "2026-01"
    assert previous_months("2026-02", 3) == ("2025-11", "2025-12", "2026-01")
    assert previous_months("2026-04", 6) == (
        "2025-10",
        "2025-11",
        "2025-12",
        "2026-01",
        "2026-02",
        "2026-03",
    )


def test_previous_months_and_format_validation() -> None:
    with pytest.raises(ValueError):
        shift_year_month("2026-13", -1)
    with pytest.raises(ValueError):
        previous_months("2026-10", 0)


def test_extract_adjacent_months_calendar_rules() -> None:
    assert extract_adjacent_months(["2026-07", "2026-09"]) == frozenset()
    assert extract_adjacent_months(["2026-07", "2026-08"]) == frozenset({"2026-07", "2026-08"})
    assert extract_adjacent_months(["2025-12", "2026-01"]) == frozenset({"2025-12", "2026-01"})
    assert extract_adjacent_months(["2026-07", "2026-08", "2026-09"]) == frozenset(
        {"2026-07", "2026-08", "2026-09"}
    )


def test_pnl_gap_index_and_missing_defaults_to_zero() -> None:
    rows = [_make_pnl("2026-09", base_amount=50_000, curr_amount=55_000)]
    index = build_pnl_gap_index(rows)
    assert get_cell_gap(index, "ORG_MKT", "OPEX_02", "2026-09") == 5_000
    assert get_cell_gap(index, "ORG_MKT", "OPEX_02", "2026-08") == 0

    with pytest.raises(ValueError):
        build_pnl_gap_index([rows[0], rows[0]])


def test_has_valid_prior_reversal_gap_exact_integer_50pct_boundary() -> None:
    # curr_gap = -10_000 -> prev_gap >= +5_000 (abs(prev) * 2 >= abs(curr))
    index_exact = build_pnl_gap_index([_make_pnl("2026-09", base_amount=50_000, curr_amount=55_000)])
    assert has_valid_prior_reversal_gap(
        index_exact, org_id="ORG_MKT", account_code="OPEX_02", year_month="2026-10", curr_gap=-10_000
    )

    index_below = build_pnl_gap_index([_make_pnl("2026-09", base_amount=50_000, curr_amount=54_999)])
    assert not has_valid_prior_reversal_gap(
        index_below, org_id="ORG_MKT", account_code="OPEX_02", year_month="2026-10", curr_gap=-10_000
    )

    index_same_sign = build_pnl_gap_index(
        [_make_pnl("2026-09", base_amount=50_000, curr_amount=40_000)]
    )
    assert not has_valid_prior_reversal_gap(
        index_same_sign, org_id="ORG_MKT", account_code="OPEX_02", year_month="2026-10", curr_gap=-10_000
    )

    # t-3은 범위 밖(t-2 ~ t-1만 검사)
    index_t3 = build_pnl_gap_index([_make_pnl("2026-07", base_amount=50_000, curr_amount=60_000)])
    assert not has_valid_prior_reversal_gap(
        index_t3, org_id="ORG_MKT", account_code="OPEX_02", year_month="2026-10", curr_gap=-10_000
    )
