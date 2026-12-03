"""CELL-227 B안: BE 조회 API → 소명 검증 입력(`MonthlyPnl`·`ExplanationDoc`) 로더.

BE 의미와 데이터 원천:
- 대상 월의 갭·금액: `/gap-analysis`(제출 대상별 최신 버전의 PLAN 대비 기준 초과 갭). 승인 전 제출본도 포함한다.
  `/aggregates`는 승인 사건의 승인분만 합산하므로 대상 월 갭에 쓰지 않는다.
- 과거월 손익(F6 판정용): `/aggregates` 승인분(ACTUAL 우선·ESTIMATE 폴백). 계획연도마다 한 번씩 읽어 연도 경계를 넘는다.
- 이력 소명: 직전 6개월 회차의 APPROVED 버전 소명만, 그때 소명한 갭(`/gap-analysis`)과 함께 읽는다.
- 읽을 수 없는 입력(천원 정수 아님, 기준·현재 쌍 없음, 시트 미매핑 등)은 사유 코드별 건수만 로그에 남기고 제외한다.
  소명 원문·금액은 로그에 남기지 않는다.

알려진 한계:
- 당월 갭·금액은 하위 행 단위(`/gap-analysis`), 과거월 손익(F6용)은 계정 합계 단위(`/aggregates`)라 단위가 섞일 수 있다.
  이로 인해 F6 역분개 판정(반대 부호이면서 `abs(prev)*2 >= abs(curr)`)과 이연 부호 판정이 단위가 다른 값을 비교할 수 있다.
- 같은 달 같은 `(조직, 계정)`에 하위 행 갭이 2건 이상이면 시트 매핑 여부와 무관하게 어느 갭이 소명 대상인지 계정 키로 구분할 수
  없어 덮어쓰지 않고 `DUPLICATE_ACCOUNT_GAP`으로 세고 제외한다(로그 건수는 계정 수가 아니라 제외된 갭 행 수다).
- 월간 변동 원인 로더(`load_monthly_cause_inputs_with_stats`)는 `/aggregates`(승인분, 같은 `account_key`의 행을 SQL에서 합산)를 바탕으로
  깔고 `/gap-analysis`(기준 초과 갭만) 칸을 덮어쓴다. 승인 격자(`/parse-runs/{id}/grid`, BE가 전체 행을 준다)에서 같은 계정 키 행이
  둘 이상인 칸은 갭 목록에 일부 행만 있을 수 있어 덮어쓰지 않고 승인값을 유지한다(`PARTIAL_ROW_GAP_KEPT_APPROVED`). 승인본이 없는 조직은 기준 초과 칸만 들어와 영업이익이 부분합이 되며,
  이는 응답의 `input_coverage`(approved/gap_only/overridden 칸 수)로 알린다.
- BE 소명 응답에 태그 필드가 없어 본문의 `#해시태그`만 태그로 읽는다. F6 반복 일회성·이연 판정은
  이력 소명에 해당 태그가 있을 때만 발동한다(태깅 단계 추가 여부는 별도 결정).
"""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
import hashlib
import logging
import re
from typing import Any, Protocol

from contracts import (
    ApprovalStatus,
    ExplanationDoc,
    ExplanationMeta,
    MonthlyPnl,
    SheetType,
    ValueType,
    gap_rate_of,
)
from gap_ranker_contrib import shift_month

logger = logging.getLogger(__name__)


SHEET_TYPES: dict[str, SheetType] = {
    "OpEx_세부_IFRS15後": SheetType.OPEX,
    "매출_세부_IFRS15後": SheetType.REVENUE,
}


_HASH_TAG_RE = re.compile(r"#[0-9A-Za-z가-힣_]+")


_HISTORY_LOOKBACK_MONTHS = 6


_AGGREGATE_VALUE_TYPES = frozenset({"PLAN", "ACTUAL", "ESTIMATE"})

# 월간 변동 원인: 다중 행 계정의 행별 가상 코드 `계정#row:해시`(`monthly_causes._strip_row_code`가 출력에서 지운다).
ROW_CODE_SEP = "#row:"


class CycleNotFound(LookupError):
    """요청한 collection_cycle_id가 BE 회차 목록에 없음(404)."""


class MonthMismatch(ValueError):
    """요청 year_month가 회차의 수집월과 다름(400)."""


class _SkipCell(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class BeApiClient(Protocol):
    def get(self, path: str) -> Any: ...


def map_be_approval_status(raw_status: Any) -> ApprovalStatus:
    """BE `document_version_workflow_status`를 명시적으로 매핑한다(누락·미지 값은 UNAPPROVED Fail-Closed)."""
    if not isinstance(raw_status, str):
        return ApprovalStatus.UNAPPROVED
    normalized = raw_status.strip().upper()
    if normalized == "APPROVED":
        return ApprovalStatus.APPROVED
    if normalized == "REJECTED":
        return ApprovalStatus.REJECTED
    return ApprovalStatus.UNAPPROVED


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


def _extract_tags(text: str) -> list[str]:
    return list(dict.fromkeys(_HASH_TAG_RE.findall(text)))


def _grid_accounts(grid: Mapping[str, Any]) -> dict[str, tuple[str, str, SheetType | None]]:
    """data_row_id → (account_code, account_name, sheet_type)."""
    sheet_names = {
        str(sheet["version_sheet_id"]): sheet.get("version_sheet_sheet_name")
        for sheet in grid.get("sheets", ())
    }
    result: dict[str, tuple[str, str, SheetType | None]] = {}
    for row in grid.get("rows", ()):
        account_key = row.get("data_row_account_key")
        if not account_key:
            continue
        sheet_name = sheet_names.get(str(row.get("version_sheet_id")))
        result[str(row["data_row_id"])] = (
            str(account_key),
            str(row.get("data_row_account_path") or account_key),
            SHEET_TYPES.get(sheet_name) if isinstance(sheet_name, str) else None,
        )
    return result


def _collect_aggregate_accounts(
    api: BeApiClient,
    aggregate: Mapping[str, Any],
) -> tuple[dict[str, str], dict[tuple[str, str], tuple[str, SheetType]], frozenset[tuple[str, str]]]:
    """승인 집계가 쓴 원장·계정 시트와, 승인 격자에서 같은 계정 키 행이 둘 이상이라 집계가 행을 합산한 (조직, 계정)을 모은다."""
    ledgers: dict[str, str] = {}
    accounts: dict[tuple[str, str], tuple[str, SheetType]] = {}
    row_counts: Counter[tuple[str, str]] = Counter()
    for used in aggregate.get("used_versions", ()):
        review_event, ledger = used.get("review_event"), used.get("ledger")
        if not review_event or not review_event.get("parse_run_id") or not ledger:
            continue
        org_id = str(ledger["organization_id"])
        ledgers[str(ledger["ledger_id"])] = org_id
        grid = api.get(f"/parse-runs/{review_event['parse_run_id']}/grid")
        for code, label, sheet_type in _grid_accounts(grid).values():
            row_counts[(org_id, code)] += 1
            if sheet_type is not None:
                accounts[(org_id, code)] = (label, sheet_type)
    return ledgers, accounts, frozenset(key for key, count in row_counts.items() if count > 1)


def _build_aggregate_pnl_row(
    org_id: str,
    code: str,
    month: str,
    values: Mapping[str, int],
    account: tuple[str, SheetType],
    org_names: Mapping[str, str],
) -> MonthlyPnl | None:
    if "PLAN" not in values:
        return None
    if "ACTUAL" in values:
        curr_type, curr_amount = ValueType.ACTUAL, values["ACTUAL"]
    elif "ESTIMATE" in values:
        curr_type, curr_amount = ValueType.ESTIMATE, values["ESTIMATE"]
    else:
        return None
    base_amount = values["PLAN"]
    gap_amount = curr_amount - base_amount
    return MonthlyPnl(
        fiscal_year=int(month[:4]), month=int(month[5:]), year_month=month, value_type=curr_type,
        org_id=org_id, org_name=org_names.get(org_id, org_id), sheet_type=account[1],
        account_code=code, account_name=account[0], base_amount=base_amount, curr_amount=curr_amount,
        gap_amount=gap_amount, gap_rate=gap_rate_of(base_amount, gap_amount),
    )


def _aggregate_pnl(
    api: BeApiClient,
    cycle_id: str,
    org_names: Mapping[str, str],
    months: frozenset[str],
    skipped: Counter[str],
) -> tuple[
    dict[tuple[str, str, str], MonthlyPnl], dict[tuple[str, str], tuple[str, SheetType]], frozenset[tuple[str, str]],
]:
    """회차 계획연도의 승인 집계에서 `months` 월의 (org, account, month)별 손익, (org, account)별 시트, 다중 행 계정을 만든다."""
    aggregate = api.get(f"/aggregates?collection_cycle_id={cycle_id}")
    ledgers, accounts, multi_row = _collect_aggregate_accounts(api, aggregate)
    amounts: dict[tuple[str, str, str], dict[str, int]] = defaultdict(lambda: defaultdict(int))
    poisoned: set[tuple[str, str, str]] = set()
    for row in aggregate.get("organization_values", ()):
        org_id = ledgers.get(str(row.get("ledger_id")))
        month, code = _month_prefix(row.get("period_month")), row.get("account_key")
        value_type, raw_amount = row.get("value_type"), row.get("approved_amount")
        if not org_id or month not in months or not code or value_type not in _AGGREGATE_VALUE_TYPES or raw_amount is None:
            continue
        key = (org_id, str(code), month)
        try:
            amounts[key][str(value_type)] += _parse_krw_thousand_int(raw_amount)
        except ValueError:
            poisoned.add(key)  # 일부 행만 합치면 부분합이 되므로 그 월·계정 전체를 뺀다
            skipped["NON_INTEGER_AMOUNT"] += 1

    pnl: dict[tuple[str, str, str], MonthlyPnl] = {}
    for key, values in sorted(amounts.items()):
        org_id, code, month = key
        account = accounts.get((org_id, code))
        if key in poisoned or account is None:
            continue
        built = _build_aggregate_pnl_row(org_id, code, month, values, account, org_names)
        if built is not None:
            pnl[key] = built
    return pnl, accounts, multi_row


def _approved_pnl(
    api: BeApiClient,
    cycles: Sequence[Mapping[str, Any]],
    cycle_id: str,
    target_cycle: Mapping[str, Any],
    months: Sequence[str],
    org_names: Mapping[str, str],
    skipped: Counter[str],
) -> tuple[dict[tuple[str, str, str], MonthlyPnl], dict[tuple[str, str], tuple[str, SheetType]]]:
    """필요한 월이 걸친 계획연도마다 승인 집계를 한 번씩 읽어 합친다(연도 경계 이력 포함)."""
    year_cycle: dict[int, str] = {}
    for cycle in sorted(cycles, key=lambda c: int(c["collection_cycle_id"]), reverse=True):  # 낮은 ID가 남는다
        year_cycle[int(cycle["collection_cycle_planning_year"])] = str(cycle["collection_cycle_id"])
    year_cycle[int(target_cycle["collection_cycle_planning_year"])] = cycle_id

    pnl: dict[tuple[str, str, str], MonthlyPnl] = {}
    accounts: dict[tuple[str, str], tuple[str, SheetType]] = {}
    for year in sorted({int(month[:4]) for month in months}):
        year_cycle_id = year_cycle.get(year)
        if year_cycle_id is None:
            continue
        year_months = frozenset(month for month in months if month.startswith(f"{year}-"))
        part_pnl, part_accounts, _ = _aggregate_pnl(api, year_cycle_id, org_names, year_months, skipped)
        pnl.update(part_pnl)
        accounts.update(part_accounts)
    return pnl, accounts


@dataclass(frozen=True)
class _GapCell:
    org_id: str
    code: str
    label: str
    parse_run_id: str | None
    version_sheet_id: str | None
    value_type: ValueType
    base: int
    curr: int
    row_key: str | None = None  # data_row_business_key(월간 변동 원인의 행별 복원용)

    @property
    def gap(self) -> int:
        return self.curr - self.base


def _optional_id(value: Any) -> str | None:
    return None if value is None else str(value)


def _clean_key(value: Any) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def _build_gap_cell(
    gap: Mapping[str, Any],
    current: Mapping[str, Any],
    baseline: Mapping[str, Any],
    row: Mapping[str, Any] | None,
    month: str,
) -> _GapCell:
    for cell in (current, baseline):
        if (
            cell.get("cell_value_period_kind") != "MONTH"
            or cell.get("cell_value_value_kind") != "AMOUNT"
            or _month_prefix(cell.get("cell_value_period_start")) != month
        ):
            raise _SkipCell("GAP_NOT_MONTH_AMOUNT")
    if baseline.get("cell_value_value_type") != "PLAN" or current.get("cell_value_value_type") not in {"ACTUAL", "ESTIMATE"}:
        raise _SkipCell("GAP_UNSUPPORTED_VALUE_TYPE")
    if row is None or not row.get("data_row_account_key") or row.get("organization_id") is None:
        raise _SkipCell("GAP_WITHOUT_ROW")
    try:
        base = _parse_krw_thousand_int(baseline.get("cell_value_normalized_value"))
        curr = _parse_krw_thousand_int(current.get("cell_value_normalized_value"))
        delta = gap.get("gap_cell_delta_value")
        delta_amount = None if delta is None else _parse_krw_thousand_int(delta)
    except ValueError:
        raise _SkipCell("NON_INTEGER_AMOUNT") from None
    if delta_amount is not None and delta_amount != curr - base:
        raise _SkipCell("GAP_DELTA_MISMATCH")
    code = str(row["data_row_account_key"])
    return _GapCell(
        org_id=str(row["organization_id"]), code=code, label=str(row.get("data_row_account_path") or code),
        parse_run_id=_optional_id(row.get("parse_run_id")), version_sheet_id=_optional_id(row.get("version_sheet_id")),
        value_type=ValueType(current["cell_value_value_type"]), base=base, curr=curr,
        row_key=_clean_key(row.get("data_row_business_key")),
    )


def _gap_cells(api: BeApiClient, cycle_id: str, month: str, skipped: Counter[str]) -> dict[str, _GapCell]:
    """회차·월의 PLAN 대비 기준 초과 갭을 gap_cell_id별로 읽는다(기준·현재 셀 쌍이 있는 것만)."""
    overview = api.get(f"/gap-analysis?collection_cycle_id={cycle_id}&period_month={month}&comparison_basis=PLAN")
    rows = {str(row["data_row_id"]): row for row in overview.get("rows", ())}
    cells = {str(cell["cell_value_id"]): cell for cell in overview.get("cells", ())}
    result: dict[str, _GapCell] = {}
    for gap in overview.get("gaps", ()):
        current = cells.get(str(gap.get("current_cell_value_id")))
        baseline = cells.get(str(gap.get("baseline_cell_value_id")))
        try:
            if current is None or baseline is None:
                raise _SkipCell("GAP_WITHOUT_PLAN_OR_CURRENT")
            result[str(gap["gap_cell_id"])] = _build_gap_cell(
                gap, current, baseline, rows.get(str(current.get("data_row_id"))), month,
            )
        except _SkipCell as skip:
            skipped[skip.reason] += 1
    return result


def _sheet_types_of_grid(grid: Mapping[str, Any]) -> dict[str, SheetType | None]:
    result: dict[str, SheetType | None] = {}
    for sheet in grid.get("sheets", ()):
        name = sheet.get("version_sheet_sheet_name")
        result[str(sheet["version_sheet_id"])] = SHEET_TYPES.get(name) if isinstance(name, str) else None
    return result


def _sheet_types_by_sheet_id(api: BeApiClient, parse_run_ids: Iterable[str]) -> dict[str, SheetType | None]:
    """최신 제출본 파싱 실행의 시트별 유형(시트명 정확 일치 매핑)."""
    result: dict[str, SheetType | None] = {}
    for run_id in sorted(set(parse_run_ids)):
        result.update(_sheet_types_of_grid(api.get(f"/parse-runs/{run_id}/grid")))
    return result


def _resolve_gaps(
    gaps: Mapping[str, _GapCell],
    sheet_by_id: Mapping[str, SheetType | None],
    accounts: Mapping[tuple[str, str], tuple[str, SheetType]],
    skipped: Counter[str],
    row_keys: Mapping[tuple[str, str], frozenset[str]] | None = None,
) -> dict[str, tuple[_GapCell, SheetType]]:
    """같은 (조직, 계정) 하위 행 갭이 2건 이상이면 시트 매핑 전에 먼저 중복 제외하고, 남은 갭의 시트 유형을 정한다.

    `row_keys`(월간 변동 원인만): 행별로 복원한 (조직, 계정)의 알려진 행 키. 그 계정의 갭은 중복 제외 없이 두되,
    행 키가 없거나 격자에 없는 갭만 `ROW_KEY_MISSING`으로 뺀다. 없으면(기본) 기존 동작 그대로다.
    """
    account_counts = Counter((gap.org_id, gap.code) for gap in gaps.values())
    duplicated = {key for key, count in account_counts.items() if count > 1}
    resolved: dict[str, tuple[_GapCell, SheetType]] = {}
    for gap_id, gap in gaps.items():
        known_rows = (row_keys or {}).get((gap.org_id, gap.code))
        if known_rows is not None:
            if gap.row_key not in known_rows:
                skipped["ROW_KEY_MISSING"] += 1
                continue
        elif (gap.org_id, gap.code) in duplicated:
            skipped["DUPLICATE_ACCOUNT_GAP"] += 1
            continue
        sheet = sheet_by_id.get(gap.version_sheet_id or "") or (accounts.get((gap.org_id, gap.code)) or (None, None))[1]
        if sheet is None:
            skipped["SHEET_UNMAPPED"] += 1
            continue
        resolved[gap_id] = (gap, sheet)
    return resolved


def _pnl_from_gap(gap: _GapCell, sheet: SheetType, month: str, org_names: Mapping[str, str]) -> MonthlyPnl:
    return MonthlyPnl(
        fiscal_year=int(month[:4]), month=int(month[5:]), year_month=month, value_type=gap.value_type,
        org_id=gap.org_id, org_name=org_names.get(gap.org_id, gap.org_id), sheet_type=sheet,
        account_code=gap.code, account_name=gap.label, base_amount=gap.base, curr_amount=gap.curr,
        gap_amount=gap.gap, gap_rate=gap_rate_of(gap.base, gap.gap),
    )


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
    gaps: Mapping[str, _GapCell],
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


def _overlay_audit_month(
    api: BeApiClient,
    gaps: Mapping[str, _GapCell],
    pnl_by_key: dict[tuple[str, str, str], MonthlyPnl],
    accounts: Mapping[tuple[str, str], tuple[str, SheetType]],
    multi_row: frozenset[tuple[str, str]],
    month: str,
    org_names: Mapping[str, str],
    skipped: Counter[str],
) -> tuple[dict[str, int], dict[str, tuple[_GapCell, SheetType]], frozenset[tuple[str, str]]]:
    """소명 검증: 기존처럼 같은 계정의 하위 행 갭은 중복 제외하고 최신 갭으로 승인값을 덮어쓴다."""
    sheet_by_id = _sheet_types_by_sheet_id(api, {gap.parse_run_id for gap in gaps.values() if gap.parse_run_id is not None})
    resolved = _resolve_gaps(gaps, sheet_by_id, accounts, skipped)
    sources = _overlay_gap_pnl(pnl_by_key, resolved, month, org_names, skipped, multi_row_accounts=multi_row)
    return sources, resolved, frozenset()


def _overlay_row_level_month(
    api: BeApiClient,
    gaps: Mapping[str, _GapCell],
    pnl_by_key: dict[tuple[str, str, str], MonthlyPnl],
    accounts: Mapping[tuple[str, str], tuple[str, SheetType]],
    multi_row: frozenset[tuple[str, str]],
    month: str,
    org_names: Mapping[str, str],
    skipped: Counter[str],
) -> tuple[dict[str, int], dict[str, tuple[_GapCell, SheetType]], frozenset[tuple[str, str]]]:
    """월간 변동 원인: 최신 제출본 격자를 한 번씩만 읽어 시트 유형과 행별 금액을 함께 얻고 다중 행 계정을 행별로 푼다."""
    grids = {run_id: api.get(f"/parse-runs/{run_id}/grid") for run_id in sorted({g.parse_run_id for g in gaps.values() if g.parse_run_id})}
    sheet_by_id = {sid: sheet for grid in grids.values() for sid, sheet in _sheet_types_of_grid(grid).items()}
    run_rows = {run_id: _grid_row_amounts(grid, month) for run_id, grid in grids.items()}
    row_accounts = _row_level_accounts(gaps, run_rows, multi_row, skipped)
    known = {key: frozenset(row.business_key for row in rows) for key, rows in row_accounts.items()}
    resolved = _resolve_gaps(gaps, sheet_by_id, accounts, skipped, row_keys=known)
    plain = {gap_id: pair for gap_id, pair in resolved.items() if (pair[0].org_id, pair[0].code) not in known}
    sources = _overlay_gap_pnl(pnl_by_key, plain, month, org_names, skipped, multi_row_accounts=multi_row)
    _apply_row_level_pnl(pnl_by_key, row_accounts, accounts, month, org_names, sources)
    return sources, resolved, frozenset(known)


def _version_org_and_status(api: BeApiClient, cycle_id: str) -> dict[str, tuple[str, ApprovalStatus]]:
    """회차의 모든 제출 버전에 대해 (org_id, 명시적 ApprovalStatus)를 수집한다."""
    mapping: dict[str, tuple[str, ApprovalStatus]] = {}
    for item in api.get(f"/submissions?collection_cycle_id={cycle_id}"):
        ledger = item.get("ledger")
        if not ledger:
            continue
        org_id = str(ledger["organization_id"])
        for version in item.get("versions", ()):
            status = map_be_approval_status(version.get("document_version_workflow_status"))
            mapping[str(version["document_version_id"])] = (org_id, status)
    return mapping


def _latest_submitted_original(revisions: Sequence[Mapping[str, Any]]) -> Mapping[str, Any] | None:
    originals = [
        rev for rev in revisions
        if rev.get("reason_revision_reason_kind") == "ORIGINAL"
        and rev.get("reason_revision_submitted_at")
        and isinstance(rev.get("reason_revision_content"), str)
        and rev["reason_revision_content"].strip()
    ]
    if not originals:
        return None
    originals.sort(key=lambda rev: int(rev.get("reason_revision_revision_no", 0)))
    return originals[-1]


def _row_hash(business_key: str) -> str:
    return hashlib.sha1(business_key.encode("utf-8"), usedforsecurity=False).hexdigest()[:8]


def _row_code(code: str, business_key: str) -> str:
    return f"{code}{ROW_CODE_SEP}{_row_hash(business_key)}"


def _reason_targets(
    view: Mapping[str, Any],
    revision_id: str,
    org_id: str,
    resolved: Mapping[str, tuple[_GapCell, SheetType]],
    *,
    row_level: bool = False,
    multi_row_accounts: frozenset[tuple[str, str]] = frozenset(),
    skipped: Counter[str] | None = None,
) -> list[tuple[_GapCell, SheetType]]:
    """소명이 연결된 갭을 찾는다. 연결(links)이 없으면 account_amounts의 계정으로 같은 조직의 갭을 찾는다.

    `row_level`(월간 변동 원인): 연결된 하위 행 갭을 행 키별로 모두 둔다. 연결이 없는 폴백에서 행별로 복원한
    다중 행 계정(`multi_row_accounts`)은 어느 행인지 알 수 없어 `AMBIGUOUS_ROW_MAPPING`으로 뺀다.
    """
    targets: dict[tuple[str, str, str | None], tuple[_GapCell, SheetType]] = {}
    for link in view.get("links", ()):
        if revision_id and str(link.get("reason_revision_id", "")) != revision_id:
            continue
        found = resolved.get(str(link.get("gap_cell_id")))
        if found is not None:
            targets[(found[0].org_id, found[0].code, found[0].row_key if row_level else None)] = found
    if targets:
        return list(targets.values())
    by_account = {(gap.org_id, gap.code): (gap, sheet) for gap, sheet in resolved.values()}
    for item in view.get("account_amounts", ()):
        account = (org_id, str(item.get("data_row_account_key")))
        if row_level and account in multi_row_accounts:
            if skipped is not None:
                skipped["AMBIGUOUS_ROW_MAPPING"] += 1
            continue
        found = by_account.get(account)
        if found is not None:
            targets[(found[0].org_id, found[0].code, None)] = found
    return list(targets.values())


def _reason_doc(
    reason_id: str,
    text: str,
    tags: list[str],
    target: tuple[_GapCell, SheetType],
    *,
    org_id: str,
    month: str,
    org_names: Mapping[str, str],
    approval_status: ApprovalStatus,
    row_coded: frozenset[tuple[str, str]],
) -> ExplanationDoc:
    gap, sheet = target
    coded = gap.row_key is not None and (gap.org_id, gap.code) in row_coded
    doc_id = f"reason-{reason_id}-{gap.code}-{month}" + (f"-r{_row_hash(gap.row_key)}" if coded and gap.row_key else "")
    return ExplanationDoc(
        doc_id=doc_id,
        text=text,
        metadata=ExplanationMeta(
            org_id=org_id, org_name=org_names.get(org_id, org_id),
            account_code=_row_code(gap.code, gap.row_key) if coded and gap.row_key else gap.code,
            sheet_type=sheet, year_month=month, gap_amount=gap.gap, tags=tags, approval_status=approval_status,
        ),
    )


def _docs_from_reasons(
    reasons: Sequence[Mapping[str, Any]],
    *,
    version_map: Mapping[str, tuple[str, ApprovalStatus]],
    resolved: Mapping[str, tuple[_GapCell, SheetType]],
    month: str,
    org_names: Mapping[str, str],
    approved_only: bool,
    skipped: Counter[str],
    row_level: bool = False,
    row_coded: frozenset[tuple[str, str]] = frozenset(),
) -> list[ExplanationDoc]:
    docs: dict[str, ExplanationDoc] = {}
    for view in reasons:
        reason = view.get("reason") or {}
        reason_id = str(reason.get("gap_reason_id", "")).strip()
        version_id = str(reason.get("document_version_id", "")).strip()
        if not reason_id or not version_id:
            continue
        org_id, approval_status = version_map.get(version_id, ("", ApprovalStatus.UNAPPROVED))
        if not org_id:
            skipped["VERSION_UNKNOWN"] += 1
            continue
        if approved_only and approval_status is not ApprovalStatus.APPROVED:
            continue
        revision = _latest_submitted_original(view.get("revisions", ()))
        if revision is None:
            skipped["REASON_WITHOUT_SUBMITTED_TEXT"] += 1
            continue
        text = str(revision["reason_revision_content"]).strip()
        ambiguous_before = skipped["AMBIGUOUS_ROW_MAPPING"]
        targets = _reason_targets(
            view, str(revision.get("reason_revision_id", "")), org_id, resolved,
            row_level=row_level, multi_row_accounts=row_coded, skipped=skipped,
        )
        if not targets:
            if skipped["AMBIGUOUS_ROW_MAPPING"] == ambiguous_before:  # 모호해서 뺀 소명은 이미 센 것이다
                skipped["REASON_WITHOUT_GAP"] += 1
            continue
        for target in targets:
            if target[0].org_id != org_id:
                skipped["ORG_MISMATCH"] += 1
                continue
            doc = _reason_doc(
                reason_id, text, _extract_tags(text), target, org_id=org_id, month=month, org_names=org_names,
                approval_status=approval_status, row_coded=row_coded,
            )
            docs[doc.doc_id] = doc
    return list(docs.values())


def _load_history_docs(
    api: BeApiClient,
    cycles: Sequence[Mapping[str, Any]],
    *,
    cycle_id: str,
    lookback: Sequence[str],
    accounts: Mapping[tuple[str, str], tuple[str, SheetType]],
    org_names: Mapping[str, str],
    skipped: Counter[str],
) -> list[ExplanationDoc]:
    """직전 6개월 승인 이력(F6 대조용): 승인된 버전이 있는 회차만, 그때 소명한 갭과 함께 읽는다."""
    docs: dict[str, ExplanationDoc] = {}
    for cycle in cycles:
        hist_id = str(cycle.get("collection_cycle_id", ""))
        hist_month = _month_prefix(cycle.get("collection_cycle_collection_month"))
        if not hist_id or hist_id == cycle_id or hist_month not in lookback:
            continue
        version_map = _version_org_and_status(api, hist_id)
        if not any(status is ApprovalStatus.APPROVED for _, status in version_map.values()):
            continue
        resolved = _resolve_gaps(_gap_cells(api, hist_id, hist_month, skipped), {}, accounts, skipped)
        for doc in _docs_from_reasons(
            api.get(f"/gap-analysis/reasons?collection_cycle_id={hist_id}&period_month={hist_month}"),
            version_map=version_map, resolved=resolved, month=hist_month, org_names=org_names,
            approved_only=True, skipped=skipped,
        ):
            docs.setdefault(doc.doc_id, doc)
    return list(docs.values())


@dataclass(frozen=True)
class AuditInputs:
    """BE 로드 결과(손익표·소명 목록·사유 코드별 제외 건수)."""

    monthly_pnl: list[MonthlyPnl]
    explanations: list[ExplanationDoc]
    excluded_counts: dict[str, int]
    cell_sources: dict[str, int] = field(default_factory=dict)  # 당월 칸의 출처별 건수(approved/gap_only/overridden)


def _overlay_gap_pnl(
    pnl_by_key: dict[tuple[str, str, str], MonthlyPnl],
    resolved: Mapping[str, tuple[_GapCell, SheetType]],
    month: str,
    org_names: Mapping[str, str],
    skipped: Counter[str],
    *,
    multi_row_accounts: frozenset[tuple[str, str]] = frozenset(),
) -> dict[str, int]:
    """승인 집계 위에 최신 제출본 갭을 얹고 당월 칸의 출처별 건수를 돌려준다.

    `multi_row_accounts`(승인 격자에서 같은 계정 키 행이 둘 이상이라 집계가 행을 합산한 (조직, 계정))의 칸은,
    갭 목록에 일부 행만 있을 수 있어 갭으로 덮으면 부분합이 되므로 값이 다를 때 승인값을 유지한다.
    """
    sources = {
        "approved_cells": sum(1 for key in pnl_by_key if key[2] == month), "gap_only_cells": 0, "overridden_cells": 0,
    }
    for gap, sheet in resolved.values():
        key = (gap.org_id, gap.code, month)
        approved = pnl_by_key.get(key)
        if approved is None:
            sources["gap_only_cells"] += 1
        elif (approved.base_amount, approved.curr_amount) != (gap.base, gap.curr):
            if (gap.org_id, gap.code) in multi_row_accounts:
                skipped["PARTIAL_ROW_GAP_KEPT_APPROVED"] += 1
                continue
            sources["overridden_cells"] += 1
        pnl_by_key[key] = _pnl_from_gap(gap, sheet, month, org_names)
    return sources


def _resolve_target_cycle(
    api: BeApiClient, *, cycle_id: str, year_month: str,
) -> tuple[list[Mapping[str, Any]], Mapping[str, Any], dict[str, str]]:
    cycles = api.get("/cycles")
    target_cycle = next((c for c in cycles if str(c.get("collection_cycle_id")) == cycle_id), None)
    if target_cycle is None:
        raise CycleNotFound(f"회차를 찾을 수 없습니다: cycle_id={cycle_id}")
    if _month_prefix(target_cycle.get("collection_cycle_collection_month")) != year_month:
        raise MonthMismatch("year_month가 회차의 수집월과 다릅니다.")
    org_names = {
        str(org["organization_id"]): str(org["organization_name"])
        for org in api.get("/organizations")
    }
    return cycles, target_cycle, org_names


def _load_inputs(
    api: BeApiClient,
    *,
    cycle_id: str,
    year_month: str,
    include_history: bool,
    log_label: str,
) -> AuditInputs:
    cycles, target_cycle, org_names = _resolve_target_cycle(api, cycle_id=cycle_id, year_month=year_month)
    skipped: Counter[str] = Counter()
    lookback = [shift_month(year_month, -offset) for offset in range(1, _HISTORY_LOOKBACK_MONTHS + 1)]
    if include_history:
        pnl_by_key, accounts = _approved_pnl(
            api, cycles, cycle_id, target_cycle, [year_month, *lookback], org_names, skipped,
        )
        multi_row: frozenset[tuple[str, str]] = frozenset()  # 소명 검증은 기존처럼 최신 갭으로 덮어쓴다
    else:
        pnl_by_key, accounts, multi_row = _aggregate_pnl(api, cycle_id, org_names, frozenset({year_month}), skipped)

    # 대상 월: 승인 전 제출본도 포함하는 최신 제출본의 갭이 정합성 기준이다(승인 집계의 해당 월 값을 덮어쓴다).
    target_gaps = _gap_cells(api, cycle_id, year_month, skipped)
    overlay = _overlay_audit_month if include_history else _overlay_row_level_month
    cell_sources, resolved, row_coded = overlay(
        api, target_gaps, pnl_by_key, accounts, multi_row, year_month, org_names, skipped,
    )
    explanations = _docs_from_reasons(
        api.get(f"/gap-analysis/reasons?collection_cycle_id={cycle_id}&period_month={year_month}"),
        version_map=_version_org_and_status(api, cycle_id), resolved=resolved, month=year_month,
        org_names=org_names, approved_only=False, skipped=skipped,
        row_level=not include_history, row_coded=row_coded,
    )
    if include_history:
        explanations.extend(_load_history_docs(
            api, cycles, cycle_id=cycle_id, lookback=lookback, accounts=accounts, org_names=org_names, skipped=skipped,
        ))
    excluded = dict(sorted(skipped.items()))
    if excluded:
        logger.info("%s 입력에서 제외된 항목(사유별 건수): %s", log_label, excluded)
    return AuditInputs(
        monthly_pnl=list(pnl_by_key.values()), explanations=explanations, excluded_counts=excluded,
        cell_sources=cell_sources,
    )


def load_audit_inputs_with_stats(
    api: BeApiClient,
    *,
    cycle_id: str,
    year_month: str,
) -> AuditInputs:
    """요청자 권한의 BE API로 회차 손익표·소명(당월 + 직전 6개월 승인 이력)과 사유별 제외 건수를 로드한다."""
    return _load_inputs(api, cycle_id=cycle_id, year_month=year_month, include_history=True, log_label="소명 검증")


def load_monthly_cause_inputs_with_stats(
    api: BeApiClient,
    *,
    cycle_id: str,
    year_month: str,
) -> AuditInputs:
    """월간 변동 원인용 당월 손익표·소명만 로드한다(직전 6개월 이력 조회 생략)."""
    return _load_inputs(api, cycle_id=cycle_id, year_month=year_month, include_history=False, log_label="월간 변동 원인")


def load_audit_inputs(
    api: BeApiClient,
    *,
    cycle_id: str,
    year_month: str,
) -> tuple[list[MonthlyPnl], list[ExplanationDoc]]:
    """요청자 권한의 BE API로 회차 손익표와 소명(당월 + 직전 6개월 승인 이력)을 로드한다."""
    loaded = load_audit_inputs_with_stats(api, cycle_id=cycle_id, year_month=year_month)
    return loaded.monthly_pnl, loaded.explanations
