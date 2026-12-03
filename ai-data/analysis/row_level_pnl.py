"""월간 변동 원인의 다중 행 계정 행별 복원(`explanation_audit_inputs`가 사용).

같은 (조직, 계정)에 하위 행이 여럿인 계정을 최신 제출본 격자의 DETAIL 행별 칸으로 풀어, 행마다 가상 코드
`계정#row:해시`를 붙인다. 이 모듈은 `explanation_audit_inputs`를 import하지 않는다(순환 방지).
`monthly_causes`는 출력에서 `strip_row_code`로 가상 코드를 지운다.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
import hashlib
from typing import Any

from contracts import MonthlyPnl, SheetType, ValueType, gap_rate_of

SHEET_TYPES: dict[str, SheetType] = {
    "OpEx_세부_IFRS15後": SheetType.OPEX,
    "매출_세부_IFRS15後": SheetType.REVENUE,
}


# 월간 변동 원인: 다중 행 계정의 행별 가상 코드 `계정#row:해시`(`monthly_causes._strip_row_code`가 출력에서 지운다).
ROW_CODE_SEP = "#row:"


def _month_prefix(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    return value.strip()[:7]


def _parse_krw_thousand_int(raw: Any) -> int:
    """천원 Decimal 문자열을 임의 반올림 없이 정수로 변환한다."""
    try:
        dec = Decimal(str(raw).strip())
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("유효한 금액 문자열이 아닙니다.") from exc
    if not dec.is_finite() or dec != dec.to_integral_value():
        raise ValueError("금액은 천원 정수여야 합니다.")
    return int(dec)


def _clean_key(value: Any) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def _sheet_types_of_grid(grid: Mapping[str, Any]) -> dict[str, SheetType | None]:
    result: dict[str, SheetType | None] = {}
    for sheet in grid.get("sheets", ()):
        name = sheet.get("version_sheet_sheet_name")
        result[str(sheet["version_sheet_id"])] = SHEET_TYPES.get(name) if isinstance(name, str) else None
    return result


def _row_hash(business_key: str) -> str:
    return hashlib.sha1(business_key.encode("utf-8"), usedforsecurity=False).hexdigest()[:8]


def _row_code(code: str, business_key: str) -> str:
    return f"{code}{ROW_CODE_SEP}{_row_hash(business_key)}"


@dataclass(frozen=True)
class _RowAmount:
    business_key: str
    base: int
    curr: int
    value_type: ValueType
    sheet: SheetType
    label: str


@dataclass
class _AccountRows:
    """한 (조직, 계정)의 DETAIL 행별 당월 금액과, 행 분해를 못 하게 하는 문제."""

    rows: list[_RowAmount] = field(default_factory=list)
    keyless: int = 0
    poisoned: bool = False
    incomplete: bool = False

    def problem(self) -> tuple[str, int] | None:
        keys = [row.business_key for row in self.rows]
        if self.keyless:
            return "ROW_KEY_MISSING", self.keyless
        if self.poisoned:
            return "NON_INTEGER_AMOUNT", 1
        if self.incomplete:
            return "ROW_AMOUNT_MISSING", 1
        return ("AMBIGUOUS_ROW_MAPPING", 1) if len(set(keys)) != len(keys) else None


def _month_amount_cells(grid: Mapping[str, Any], month: str) -> dict[str, dict[str, Any]]:
    """data_row_id → {값 유형: 정규화 값}(당월 MONTH·AMOUNT 셀만)."""
    by_row: dict[str, dict[str, Any]] = defaultdict(dict)
    for cell in grid.get("cells", ()):
        if (
            cell.get("cell_value_period_kind") == "MONTH" and cell.get("cell_value_value_kind") == "AMOUNT"
            and _month_prefix(cell.get("cell_value_period_start")) == month
        ):
            by_row[str(cell.get("data_row_id"))][str(cell.get("cell_value_value_type"))] = cell.get("cell_value_normalized_value")
    return by_row


def _add_row_amount(
    account: _AccountRows, key: str | None, sheet: SheetType, values: Mapping[str, Any], label: str,
) -> None:
    if key is None:
        account.keyless += 1
        return
    curr_type = "ACTUAL" if "ACTUAL" in values else "ESTIMATE"
    if "PLAN" not in values or curr_type not in values:
        account.incomplete = True
        return
    try:
        base, curr = _parse_krw_thousand_int(values["PLAN"]), _parse_krw_thousand_int(values[curr_type])
    except ValueError:
        account.poisoned = True
        return
    account.rows.append(_RowAmount(key, base, curr, ValueType(curr_type), sheet, label))


def _grid_row_amounts(grid: Mapping[str, Any], month: str) -> dict[tuple[str, str], _AccountRows]:
    """최신 제출본 격자의 DETAIL 행별 당월 PLAN·ACTUAL(없으면 ESTIMATE) 금액을 (조직, 계정)별로 모은다.

    SUBTOTAL·TOTAL 행은 이중 합산을 막으려고 뺀다. 문제 사유는 호출자가 대상 계정에 한해서만 센다.
    """
    sheets, cells = _sheet_types_of_grid(grid), _month_amount_cells(grid, month)
    result: dict[tuple[str, str], _AccountRows] = {}
    for row in grid.get("rows", ()):
        sheet, code, org_id = sheets.get(str(row.get("version_sheet_id"))), row.get("data_row_account_key"), row.get("organization_id")
        if sheet is None or not code or org_id is None or row.get("data_row_row_role", "DETAIL") != "DETAIL":
            continue
        account = result.setdefault((str(org_id), str(code)), _AccountRows())
        _add_row_amount(
            account, _clean_key(row.get("data_row_business_key")), sheet, cells.get(str(row.get("data_row_id")), {}),
            str(row.get("data_row_account_path") or code),
        )
    return result


def _row_level_accounts(
    gaps: Mapping[str, Any],
    run_rows: Mapping[str, Mapping[tuple[str, str], _AccountRows]],
    multi_row: frozenset[tuple[str, str]],
    skipped: Counter[str],
) -> dict[tuple[str, str], list[_RowAmount]]:
    """행별로 복원할 다중 행 (조직, 계정)과 그 행 금액. 금액을 다 얻지 못한 계정은 세고 기존 규칙에 맡긴다."""
    gap_counts: Counter[tuple[str, str]] = Counter((gap.org_id, gap.code) for gap in gaps.values())
    gap_runs: dict[tuple[str, str], set[str | None]] = defaultdict(set)
    for gap in gaps.values():
        gap_runs[(gap.org_id, gap.code)].add(gap.parse_run_id)
    result: dict[tuple[str, str], list[_RowAmount]] = {}
    for key, count in sorted(gap_counts.items()):
        runs = gap_runs[key]
        account = run_rows.get(next(iter(runs)) or "", {}).get(key) if len(runs) == 1 else None
        if account is None or not (key in multi_row or count > 1 or len(account.rows) + account.keyless > 1):
            continue
        problem = account.problem()
        if problem is not None:
            skipped[problem[0]] += problem[1]
            continue
        result[key] = account.rows
    return result


def _apply_row_level_pnl(
    pnl_by_key: dict[tuple[str, str, str], MonthlyPnl],
    row_accounts: Mapping[tuple[str, str], Sequence[_RowAmount]],
    accounts: Mapping[tuple[str, str], tuple[str, SheetType]],
    month: str,
    org_names: Mapping[str, str],
    sources: dict[str, int],
) -> None:
    """계정 합계 칸을 행별 칸으로 바꾼다. 출처 건수는 계정 단위를 유지한다."""
    for (org_id, code), rows in sorted(row_accounts.items()):
        approved = pnl_by_key.pop((org_id, code, month), None)
        if approved is None:
            sources["gap_only_cells"] += 1
        elif (approved.base_amount, approved.curr_amount) != (sum(r.base for r in rows), sum(r.curr for r in rows)):
            sources["overridden_cells"] += 1
        name = accounts[(org_id, code)][0] if (org_id, code) in accounts else rows[0].label
        for row in rows:
            gap = row.curr - row.base
            pnl_by_key[(org_id, _row_code(code, row.business_key), month)] = MonthlyPnl(
                fiscal_year=int(month[:4]), month=int(month[5:]), year_month=month, value_type=row.value_type,
                org_id=org_id, org_name=org_names.get(org_id, org_id), sheet_type=row.sheet,
                account_code=_row_code(code, row.business_key), account_name=name, base_amount=row.base,
                curr_amount=row.curr, gap_amount=gap, gap_rate=gap_rate_of(row.base, gap),
            )

def strip_row_code(code: str) -> str:
    """행별 가상 코드(`계정#row:해시`)에서 화면에 보일 계정 코드만 남긴다."""
    return code.split(ROW_CODE_SEP, 1)[0]

