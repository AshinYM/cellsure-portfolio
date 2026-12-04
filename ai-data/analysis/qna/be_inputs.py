"""4.6.6(CELL-191) BE 응답 → QnA 입력 변환 함수 ① (`qna/be_inputs.py`)."""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Any

from contracts import (
    ApprovalStatus,
    ExplanationDoc,
    ExplanationMeta,
    MonthlyPnl,
    SheetType,
    ValueType,
    gap_rate_of,
)
from qna.schemas import QnARequestContext, ResponseType
from qna.service import CLARIFY_HEADER

_DECIMAL_TEXT_RE = re.compile(r"^[+-]?\d+(?:\.\d+)?$")
_YEAR_MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
_FULL_YM_RE = re.compile(
    r"(?<!\d)(?P<y>(?:19|20)\d{2})(?:년\s*(?P<m_ko>0?[1-9]|1[0-2])월|[-./]\s*(?P<m_sep>0?[1-9]|1[0-2])(?:월|(?![\d분기억만원천%])))"
)
_SHORT_YM_RE = re.compile(r"(?<!\d)'?(?P<yy>\d{2})년\s*(?P<m>0?[1-9]|1[0-2])월(?!\d)")
_PREV_YEAR_MONTH_RE = re.compile(r"(?<![가-힣])(?:작년|전년|지난\s*해)\s*(?P<m>0?[1-9]|1[0-2])월(?!\d)")
_CURR_YEAR_MONTH_RE = re.compile(r"(?<![가-힣])(?:올해|금년|당해)\s*(?P<m>0?[1-9]|1[0-2])월(?!\d)")
_OTHER_YEAR_MONTH_RE = re.compile(r"(?<![가-힣])(?:재작년|전전년|내년|다음\s*해)\s*(?:0?[1-9]|1[0-2])월(?!\d)")
_MONTH_ONLY_RE = re.compile(r"(?<!\d)(?P<m>0?[1-9]|1[0-2])월(?!\d)")
_PREV_MONTH_RE = re.compile(r"(?:지난\s*달|전월)")
_CURRENT_CYCLE_RE = re.compile(r"(?:이번\s*달|당월|이번\s*회차|현재\s*회차|최근|검토\s*대기|미승인)")


def _unwrap_data(payload: Any) -> Any:
    """BE 공통 ApiResponse({"data": ...}) envelope를 벗긴다."""
    if isinstance(payload, Mapping) and "data" in payload:
        return payload["data"]
    return payload


def _parse_id_str(raw: Any) -> str:
    """BE Long ID(JSON 숫자 또는 문자열)를 비어 있지 않은 문자열 ID로 정규화한다."""
    if raw is None or isinstance(raw, bool):
        return ""
    if isinstance(raw, int):
        return str(raw)
    if isinstance(raw, str):
        return raw.strip()
    return ""


def parse_krw_thousand_amount(raw: Any) -> int:
    """BE 금액 문자열(KRW_THOUSAND)을 임의 반올림 없이 천원 정수로 변환한다."""
    if not isinstance(raw, str):
        raise TypeError(f"금액은 문자열이어야 합니다: {type(raw).__name__}")
    text = raw.strip()
    if not text or not _DECIMAL_TEXT_RE.fullmatch(text):
        raise ValueError(f"유효한 금액 문자열이 아닙니다: {raw!r}")
    dec = Decimal(text)
    if dec != dec.to_integral_value():
        raise ValueError(f"소수점 이하가 0이 아닌 금액은 정수로 변환할 수 없습니다: {raw!r}")
    return int(dec)


def _is_clarify_turn(turn: Mapping[str, Any]) -> bool:
    raw_type = turn.get("response_type")
    if raw_type is not None:
        return str(raw_type).strip().upper() == ResponseType.CLARIFY.value
    return str(turn.get("reply_text") or "").lstrip().startswith(CLARIFY_HEADER)


def build_user_query(
    message: str,
    history: Sequence[Mapping[str, Any]],
) -> str:
    """직전 되묻기(CLARIFY)가 이어지는 동안의 사용자 질문을 시간순으로 합친다."""
    if not isinstance(message, str):
        raise TypeError(f"message는 문자열이어야 합니다: {type(message).__name__}")
    current = message.strip()
    if not current:
        raise ValueError("message는 비어 있을 수 없습니다.")

    # 연속 되묻기(예: 연월 → 조직) 시 원 질문이 유실되지 않도록 뒤에서부터 연속 CLARIFY 턴을 모은다.
    # 이전 답변 본문(예시 날짜 포함 가능)은 절대 합치지 않는다.
    clarify_messages: list[str] = []
    for turn in reversed(history):
        if not _is_clarify_turn(turn):
            break
        prev_message = str(turn.get("message") or "").strip()
        if prev_message:
            clarify_messages.append(prev_message)

    if clarify_messages:
        clarify_messages.reverse()
        return " ".join([*clarify_messages, current])
    return current


def _extract_org_entries(be: Mapping[str, Any]) -> list[tuple[str, str]]:
    """OpenAPI ApiAuth06Response({"data": [{"organization_id", "organization_name"}]}) 또는 봉투를 벗긴 목록에서 조직을 읽는다."""
    items = _unwrap_data(be.get("organizations"))
    if not isinstance(items, Sequence) or isinstance(items, (str, bytes)):
        return []

    entries: list[tuple[str, str]] = []
    seen_ids: set[str] = set()
    for item in items:
        if not isinstance(item, Mapping):
            continue
        org_id = _parse_id_str(item.get("organization_id"))
        raw_name = item.get("organization_name")
        org_name = raw_name.strip() if isinstance(raw_name, str) else ""
        if not org_id or not org_name or org_id in seen_ids:
            continue
        seen_ids.add(org_id)
        entries.append((org_id, org_name))
    return entries


def match_requested_org_ids(
    user_query: str,
    orgs: Sequence[tuple[str, str]],
) -> tuple[str, ...]:
    """질문에 등장한 조직 이름을 대조해 requested_org_ids를 반환한다(없으면 빈 튜플)."""
    if not user_query or not orgs:
        return ()

    candidates = [(-len(org_name), org_idx, org_id, org_name) for org_idx, (org_id, org_name) in enumerate(orgs)]
    # 긴 이름 우선 매칭으로 부분 문자열 오탐(예: '사업부' vs '1사업부')을 방지한다.
    candidates.sort()

    remaining = user_query
    matched_indices: set[int] = set()
    for _, org_idx, _, org_name in candidates:
        pattern = re.compile(re.escape(org_name))
        if pattern.search(remaining):
            matched_indices.add(org_idx)
            remaining = pattern.sub(" " * len(org_name), remaining)

    if not matched_indices:
        return ()
    return tuple(orgs[idx][0] for idx in sorted(matched_indices))


def _shift_year_month(year_month: str, delta_months: int) -> str:
    year, month = int(year_month[:4]), int(year_month[5:7])
    total = year * 12 + (month - 1) + delta_months
    return f"{total // 12:04d}-{total % 12 + 1:02d}"


def _blank_match(match: re.Match[str]) -> str:
    return " " * (match.end() - match.start())


def extract_requested_year_months(user_query: str, cycle_year_month: str) -> tuple[str, ...]:
    """질문의 자연어 연월·상대 시점 표현을 기준 회차(cycle_year_month) 기준으로 YYYY-MM 목록으로 정규화한다.

    - 명시적 연월(2026-10, 2026년 10월, 26년 9월, 작년/올해 9월, 회차 이하 단독 9월)을 우선 추출한다.
    - 명시적 연월이 없을 때만 상대·회차 표현(지난달/전월, 이번 달/최근/검토 대기/미승인)을 기준 회차로 해석한다.
    - 시간 단서가 없거나 모호하면(예: 2026년 3분기, 회차 이후 단독 월) 빈 튜플을 반환해 CLARIFY를 유지한다.
    """
    if not user_query or not _YEAR_MONTH_RE.fullmatch(cycle_year_month):
        return ()

    cycle_year, cycle_month = int(cycle_year_month[:4]), int(cycle_year_month[5:7])
    found: list[tuple[int, str]] = []
    remaining = user_query

    for pattern, to_ym in (
        (_FULL_YM_RE, lambda m: f"{int(m.group('y')):04d}-{int(m.group('m_ko') or m.group('m_sep')):02d}"),
        (_SHORT_YM_RE, lambda m: f"20{int(m.group('yy')):02d}-{int(m.group('m')):02d}"),
        (_PREV_YEAR_MONTH_RE, lambda m: f"{cycle_year - 1:04d}-{int(m.group('m')):02d}"),
        (_CURR_YEAR_MONTH_RE, lambda m: f"{cycle_year:04d}-{int(m.group('m')):02d}"),
    ):
        for match in pattern.finditer(remaining):
            found.append((match.start(), to_ym(match)))
        remaining = pattern.sub(_blank_match, remaining)

    remaining = _OTHER_YEAR_MONTH_RE.sub(_blank_match, remaining)
    for match in _MONTH_ONLY_RE.finditer(remaining):
        month = int(match.group("m"))
        if month <= cycle_month:
            found.append((match.start(), f"{cycle_year:04d}-{month:02d}"))

    if found:
        found.sort(key=lambda item: item[0])
        return tuple(dict.fromkeys(ym for _, ym in found))

    inferred: list[str] = []
    if _PREV_MONTH_RE.search(user_query):
        inferred.append(_shift_year_month(cycle_year_month, -1))
    if _CURRENT_CYCLE_RE.search(user_query):
        inferred.append(cycle_year_month)
    return tuple(dict.fromkeys(inferred))


def _extract_cycle_info(be: Mapping[str, Any]) -> tuple[str, str]:
    """CycleResponse에서 (collection_cycle_id, YYYY-MM)을 추출한다(누락·형식 오류 시 Fail-Closed)."""
    cycle = _unwrap_data(be.get("cycle"))
    if not isinstance(cycle, Mapping):
        raise ValueError("기준 회차(cycle) 정보가 없어 base_version_id를 결정할 수 없습니다.")

    cycle_id = _parse_id_str(cycle.get("collection_cycle_id"))
    raw_month = cycle.get("collection_cycle_collection_month")
    month_str = raw_month.strip() if isinstance(raw_month, str) else ""
    year_month = month_str[:7] if len(month_str) >= 7 else ""

    if not cycle_id or not _YEAR_MONTH_RE.fullmatch(year_month):
        raise ValueError(
            "CycleResponse에 유효한 collection_cycle_id와 collection_cycle_collection_month가 필요합니다."
        )
    return cycle_id, year_month


def _build_base_version_id(be: Mapping[str, Any]) -> tuple[str, str]:
    """회차 기반 기준 버전 식별자(base_version_id)와 기준 연월(YYYY-MM)을 반환한다."""
    cycle_id, year_month = _extract_cycle_info(be)
    return f"cycle-{cycle_id}-{year_month}-approved", year_month


def _sheet_type_from_sheet_name(sheet_name: str) -> SheetType | None:
    upper = sheet_name.upper()
    if "매출" in sheet_name or "REVENUE" in upper:
        return SheetType.REVENUE
    if "OPEX" in upper or "비용" in sheet_name or "판관" in sheet_name:
        return SheetType.OPEX
    return None


def _collect_grid_sheet_types(
    grid: Mapping[str, Any],
    by_org_account: dict[tuple[str, str], SheetType],
    by_account: dict[str, SheetType],
) -> None:
    sheets = grid.get("sheets")
    rows = grid.get("rows")
    if not isinstance(sheets, Sequence) or not isinstance(rows, Sequence):
        return

    sheet_type_by_id: dict[str, SheetType] = {}
    for sheet in sheets:
        if not isinstance(sheet, Mapping):
            continue
        sheet_id = _parse_id_str(sheet.get("version_sheet_id"))
        st = _sheet_type_from_sheet_name(str(sheet.get("version_sheet_sheet_name") or ""))
        if sheet_id and st is not None:
            sheet_type_by_id[sheet_id] = st

    for row in rows:
        if not isinstance(row, Mapping):
            continue
        st = sheet_type_by_id.get(_parse_id_str(row.get("version_sheet_id")))
        account_key = str(row.get("data_row_account_key") or "").strip()
        if st is None or not account_key:
            continue
        org_id = _parse_id_str(row.get("organization_id"))
        if org_id:
            by_org_account[(org_id, account_key)] = st
        by_account[account_key] = st


def _build_grid_sheet_type_map(
    be: Mapping[str, Any],
) -> tuple[dict[tuple[str, str], SheetType], dict[str, SheetType]]:
    """/parse-runs/{id}/grid 응답 목록에서 (org_id, account_key) 및 account_key별 SheetType을 추출한다."""
    raw_grids = be.get("grids")
    if not isinstance(raw_grids, Sequence) or isinstance(raw_grids, (str, bytes)):
        return {}, {}

    by_org_account: dict[tuple[str, str], SheetType] = {}
    by_account: dict[str, SheetType] = {}
    for raw_grid in raw_grids:
        grid = _unwrap_data(raw_grid)
        if isinstance(grid, Mapping):
            _collect_grid_sheet_types(grid, by_org_account, by_account)
    return by_org_account, by_account


def _resolve_sheet_type(
    org_id: str,
    account_key: str,
    by_org_account: Mapping[tuple[str, str], SheetType],
    by_account: Mapping[str, SheetType],
) -> SheetType | None:
    """grid 매핑으로만 SheetType을 결정한다(계정명 추측 금지, 미확인 시 None)."""
    if (org_id, account_key) in by_org_account:
        return by_org_account[(org_id, account_key)]
    return by_account.get(account_key)


def _extract_approved_mappings(
    aggregate_data: Mapping[str, Any],
) -> tuple[dict[str, str], dict[str, str]]:
    """AggregateResponse.used_versions에서 승인본이 있는 (ledger_id→org_id, document_version_id→org_id)를 추출한다."""
    used_versions = aggregate_data.get("used_versions")
    if not isinstance(used_versions, Sequence) or isinstance(used_versions, (str, bytes)):
        return {}, {}

    ledger_to_org: dict[str, str] = {}
    version_to_org: dict[str, str] = {}
    for entry in used_versions:
        if not isinstance(entry, Mapping):
            continue
        # 승인본 없는 원장은 review_event·version이 null → 건너뜀
        review_event = entry.get("review_event")
        version = entry.get("version")
        ledger = entry.get("ledger")
        if not isinstance(review_event, Mapping) or not isinstance(version, Mapping) or not isinstance(ledger, Mapping):
            continue
        ledger_id = _parse_id_str(ledger.get("ledger_id"))
        org_id = _parse_id_str(ledger.get("organization_id"))
        version_id = _parse_id_str(version.get("document_version_id"))
        if ledger_id and org_id:
            ledger_to_org[ledger_id] = org_id
        if version_id and org_id:
            version_to_org[version_id] = org_id
    return ledger_to_org, version_to_org


def _group_approved_org_values(
    aggregate_data: Mapping[str, Any] | None,
    ledger_to_org: Mapping[str, str],
) -> tuple[dict[tuple[str, str, str], dict[ValueType, int]], set[tuple[str, str, str]]]:
    if not isinstance(aggregate_data, Mapping):
        return {}, set()
    org_values = aggregate_data.get("organization_values")
    if not isinstance(org_values, Sequence) or isinstance(org_values, (str, bytes)):
        return {}, set()

    grouped: dict[tuple[str, str, str], dict[ValueType, int]] = {}
    null_plan_keys: set[tuple[str, str, str]] = set()
    for item in org_values:
        if not isinstance(item, Mapping):
            continue
        org_id = ledger_to_org.get(_parse_id_str(item.get("ledger_id")))
        period_month = str(item.get("period_month") or "").strip()
        account_key = str(item.get("account_key") or "").strip()
        if not org_id or not _YEAR_MONTH_RE.fullmatch(period_month) or not account_key:
            continue
        try:
            vtype = ValueType(str(item.get("value_type") or "").strip().upper())
        except ValueError:
            continue
        key = (org_id, period_month, account_key)
        raw_amount = item.get("approved_amount")
        if raw_amount is None:
            if vtype is ValueType.PLAN:
                null_plan_keys.add(key)
            continue
        amount = parse_krw_thousand_amount(raw_amount)
        bucket = grouped.setdefault(key, {})
        bucket[vtype] = bucket.get(vtype, 0) + amount
    return grouped, null_plan_keys


def _build_monthly_pnl(
    aggregate_data: Mapping[str, Any] | None,
    ledger_to_org: Mapping[str, str],
    org_name_by_id: Mapping[str, str],
    grid_by_org_account: Mapping[tuple[str, str], SheetType],
    grid_by_account: Mapping[str, SheetType],
) -> tuple[MonthlyPnl, ...]:
    """AggregateResponse.organization_values(PLAN=base, ACTUAL/ESTIMATE=curr)를 MonthlyPnl 목록으로 변환한다."""
    grouped, null_plan_keys = _group_approved_org_values(aggregate_data, ledger_to_org)
    if grouped and not grid_by_org_account and not grid_by_account:
        raise ValueError("aggregates.organization_values가 존재하지만 grids 매핑이 비어 있어 SheetType을 판별할 수 없습니다.")

    rows: list[MonthlyPnl] = []
    for key, amounts in sorted(grouped.items()):
        if key in null_plan_keys:
            continue
        org_id, period_month, account_key = key
        if ValueType.ACTUAL in amounts:
            curr_type, curr_amount = ValueType.ACTUAL, amounts[ValueType.ACTUAL]
        elif ValueType.ESTIMATE in amounts:
            curr_type, curr_amount = ValueType.ESTIMATE, amounts[ValueType.ESTIMATE]
        else:
            continue

        sheet_type = _resolve_sheet_type(org_id, account_key, grid_by_org_account, grid_by_account)
        if sheet_type is None:
            continue

        # PLAN 없는 연도(첨부1 전년 실적 블록)도 전년 동월비용으로 유지. '계획 대비' 거절은 프리즈 후 tools(12/2 BE 확인).
        base_amount = amounts.get(ValueType.PLAN, 0)
        gap_amount = curr_amount - base_amount
        rows.append(
            MonthlyPnl(
                fiscal_year=int(period_month[:4]),
                month=int(period_month[5:7]),
                year_month=period_month,
                value_type=curr_type,
                org_id=org_id,
                org_name=org_name_by_id.get(org_id, org_id),
                sheet_type=sheet_type,
                account_code=account_key,
                account_name=account_key,
                base_amount=base_amount,
                curr_amount=curr_amount,
                gap_amount=gap_amount,
                gap_rate=gap_rate_of(base_amount, gap_amount),
            )
        )
    return tuple(rows)


def _pick_latest_submitted_original_content(revisions: Any) -> str:
    """최신 ORIGINAL 개정이 제출된 경우에만 그 본문을 반환한다(최신 ORIGINAL이 미제출이면 제외)."""
    if not isinstance(revisions, Sequence) or isinstance(revisions, (str, bytes)):
        return ""
    originals: list[tuple[int, bool, str]] = []
    for rev in revisions:
        if not isinstance(rev, Mapping):
            continue
        if str(rev.get("reason_revision_reason_kind") or "").strip().upper() != "ORIGINAL":
            continue
        rev_no = rev.get("reason_revision_revision_no")
        order = rev_no if isinstance(rev_no, int) and not isinstance(rev_no, bool) else 0
        submitted_at = rev.get("reason_revision_submitted_at")
        is_submitted = isinstance(submitted_at, str) and bool(submitted_at.strip())
        content = str(rev.get("reason_revision_content") or "").strip()
        originals.append((order, is_submitted, content))
    if not originals:
        return ""
    originals.sort(key=lambda item: item[0], reverse=True)
    _, latest_submitted, latest_content = originals[0]
    return latest_content if latest_submitted else ""


def _is_sequence(value: Any) -> bool:
    return isinstance(value, Sequence) and not isinstance(value, (str, bytes))


def _extract_pending_version_orgs(
    be: Mapping[str, Any],
    approved_versions: Mapping[str, str],
    allowed_org_ids: frozenset[str],
) -> dict[str, str]:
    """/submissions 응답(Submission 목록)에서 권한 범위 조직의 검토 대기 버전 (document_version_id→org_id)을 추출한다.

    상태는 BE `document_version_workflow_status`만 읽고, 명시적으로 PENDING_REVIEW인 버전만 받는다(Fail-Closed).
    `verify_document_version_id`가 있으면(None 아님) 그 버전 하나만 남기고, 검토 대기 버전 id가 아니면(빈 값 포함) 아무것도 열지 않는다.
    """
    items = _unwrap_data(be.get("submissions"))
    if not _is_sequence(items):
        return {}

    pending: dict[str, str] = {}
    for item in items:
        ledger = item.get("ledger") if isinstance(item, Mapping) else None
        versions = item.get("versions") if isinstance(item, Mapping) else None
        org_id = _parse_id_str(ledger.get("organization_id")) if isinstance(ledger, Mapping) else ""
        if org_id not in allowed_org_ids or not _is_sequence(versions):
            continue
        for version in versions:
            if not isinstance(version, Mapping):
                continue
            status = str(version.get("document_version_workflow_status") or "").strip().upper()
            version_id = _parse_id_str(version.get("document_version_id"))
            if status == "PENDING_REVIEW" and version_id and version_id not in approved_versions:
                pending[version_id] = org_id
    raw_target = be.get("verify_document_version_id")
    if raw_target is not None:
        target = _parse_id_str(raw_target)
        return {target: pending[target]} if target in pending else {}
    return pending


def _plan_gap_cell(
    gap: Mapping[str, Any],
    cells: Mapping[str, Mapping[str, Any]],
    rows: Mapping[str, Mapping[str, Any]],
    year_month: str,
) -> tuple[str, str, ValueType, int, int] | None:
    """/gap-analysis 갭 1건에서 (org_id, account_key, 현재값 유형, 계획, 현재)를 읽는다. 당월 PLAN 대비 금액 갭만 받는다."""
    current = cells.get(_parse_id_str(gap.get("current_cell_value_id")))
    baseline = cells.get(_parse_id_str(gap.get("baseline_cell_value_id")))
    if current is None or baseline is None:
        return None
    for cell in (current, baseline):
        if (
            cell.get("cell_value_period_kind") != "MONTH"
            or cell.get("cell_value_value_kind") != "AMOUNT"
            or str(cell.get("cell_value_period_start") or "")[:7] != year_month
        ):
            return None
    curr_type = str(current.get("cell_value_value_type") or "")
    if baseline.get("cell_value_value_type") != "PLAN" or curr_type not in {"ACTUAL", "ESTIMATE"}:
        return None
    row = rows.get(_parse_id_str(current.get("data_row_id")))
    if row is None:
        return None
    org_id = _parse_id_str(row.get("organization_id"))
    account_key = str(row.get("data_row_account_key") or "").strip()
    try:
        base = parse_krw_thousand_amount(baseline.get("cell_value_normalized_value"))
        curr = parse_krw_thousand_amount(current.get("cell_value_normalized_value"))
        delta = gap.get("gap_cell_delta_value")
        delta_ok = delta is None or parse_krw_thousand_amount(delta) == curr - base
    except (TypeError, ValueError):
        return None
    if not org_id or not account_key or not delta_ok:
        return None
    return org_id, account_key, ValueType(curr_type), base, curr


def _build_pending_plan_pnl(
    be: Mapping[str, Any],
    pending_org_ids: frozenset[str],
    org_name_by_id: Mapping[str, str],
    year_month: str,
    grid_by_org_account: Mapping[tuple[str, str], SheetType],
    grid_by_account: Mapping[str, SheetType],
) -> tuple[MonthlyPnl, ...]:
    """`/gap-analysis?comparison_basis=PLAN` 응답에서 검토 대기 조직의 당월 계획 대비 손익을 만든다.

    /gap-analysis는 제출 대상별 최신 제출본(승인 전 포함) 기준이다. 같은 (조직, 계정)에 하위 행 갭이 2건 이상이면
    어느 갭이 소명 대상인지 계정 키로 구분할 수 없으므로 모두 제외한다.
    """
    overview = _unwrap_data(be.get("gap_analysis_plan"))
    if not pending_org_ids or not isinstance(overview, Mapping) or not _is_sequence(overview.get("gaps")):
        return ()
    cells = {_parse_id_str(c.get("cell_value_id")): c for c in overview.get("cells") or () if isinstance(c, Mapping)}
    rows = {_parse_id_str(r.get("data_row_id")): r for r in overview.get("rows") or () if isinstance(r, Mapping)}
    parsed = [
        item for gap in overview["gaps"] if isinstance(gap, Mapping)
        and (item := _plan_gap_cell(gap, cells, rows, year_month)) is not None and item[0] in pending_org_ids
    ]
    counts = Counter((org_id, account_key) for org_id, account_key, *_ in parsed)

    result: list[MonthlyPnl] = []
    for org_id, account_key, curr_type, base, curr in parsed:
        sheet_type = _resolve_sheet_type(org_id, account_key, grid_by_org_account, grid_by_account)
        if counts[(org_id, account_key)] > 1 or sheet_type is None:
            continue
        result.append(
            MonthlyPnl(
                fiscal_year=int(year_month[:4]), month=int(year_month[5:7]), year_month=year_month,
                value_type=curr_type, org_id=org_id, org_name=org_name_by_id.get(org_id, org_id),
                sheet_type=sheet_type, account_code=account_key, account_name=account_key,
                base_amount=base, curr_amount=curr, gap_amount=curr - base, gap_rate=gap_rate_of(base, curr - base),
            )
        )
    return tuple(sorted(result, key=lambda r: (r.org_id, r.account_code)))


def _build_single_reason_doc(
    acc: Mapping[str, Any],
    *,
    gap_reason_id: str,
    org_id: str,
    org_name: str,
    text: str,
    cycle_year_month: str,
    gap_lookups: Mapping[ApprovalStatus, Mapping[tuple[str, str, str], int]],
    grid_by_org_account: Mapping[tuple[str, str], SheetType],
    grid_by_account: Mapping[str, SheetType],
    approval_status: ApprovalStatus = ApprovalStatus.APPROVED,
) -> ExplanationDoc | None:
    account_key = str(acc.get("data_row_account_key") or "").strip()
    if not account_key:
        return None
    sheet_type = _resolve_sheet_type(org_id, account_key, grid_by_org_account, grid_by_account)
    if sheet_type is None:
        return None
    # 소명 금액은 계획 대비 갭(승인본 /aggregates, 검토 대기 /gap-analysis)이다.
    # account_amounts.amount는 직전 승인본 대비 차액이라 부호·크기가 달라 쓰지 않는다.
    gap_amount = gap_lookups.get(approval_status, {}).get((org_id, cycle_year_month, account_key))
    if gap_amount is None:
        return None
    return ExplanationDoc(
        doc_id=f"reason-{gap_reason_id}-{account_key}",
        text=text,
        metadata=ExplanationMeta(
            org_id=org_id,
            org_name=org_name,
            account_code=account_key,
            sheet_type=sheet_type,
            year_month=cycle_year_month,
            gap_amount=gap_amount,
            tags=[],
            approval_status=approval_status,
        ),
    )


def _build_reason_docs_for_view(
    view: Mapping[str, Any],
    version_to_org: Mapping[str, str],
    version_approval_map: Mapping[str, ApprovalStatus],
    org_name_by_id: Mapping[str, str],
    cycle_year_month: str,
    gap_lookups: Mapping[ApprovalStatus, Mapping[tuple[str, str, str], int]],
    grid_by_org_account: Mapping[tuple[str, str], SheetType],
    grid_by_account: Mapping[str, SheetType],
) -> list[ExplanationDoc]:
    reason = view.get("reason")
    if not isinstance(reason, Mapping):
        return []
    gap_reason_id = _parse_id_str(reason.get("gap_reason_id"))
    version_id = _parse_id_str(reason.get("document_version_id"))
    org_id = version_to_org.get(version_id)
    text = _pick_latest_submitted_original_content(view.get("revisions"))
    account_amounts = view.get("account_amounts")
    if not gap_reason_id or not org_id or not text or not isinstance(account_amounts, Sequence):
        return []

    approval_status = version_approval_map.get(version_id, ApprovalStatus.APPROVED)
    org_name = org_name_by_id.get(org_id, org_id)
    docs: list[ExplanationDoc] = []
    for acc in account_amounts:
        if not isinstance(acc, Mapping):
            continue
        doc = _build_single_reason_doc(
            acc,
            gap_reason_id=gap_reason_id,
            org_id=org_id,
            org_name=org_name,
            text=text,
            cycle_year_month=cycle_year_month,
            gap_lookups=gap_lookups,
            grid_by_org_account=grid_by_org_account,
            grid_by_account=grid_by_account,
            approval_status=approval_status,
        )
        if doc is not None:
            docs.append(doc)
    return docs


def _build_explanations(
    be: Mapping[str, Any],
    version_to_org: Mapping[str, str],
    version_approval_map: Mapping[str, ApprovalStatus],
    org_name_by_id: Mapping[str, str],
    cycle_year_month: str,
    pnl_by_status: Mapping[ApprovalStatus, Sequence[MonthlyPnl]],
    grid_by_org_account: Mapping[tuple[str, str], SheetType],
    grid_by_account: Mapping[str, SheetType],
) -> tuple[ExplanationDoc, ...]:
    """/gap-analysis/reasons(ReasonView 목록)를 ExplanationDoc 목록으로 변환한다."""
    raw_reasons = _unwrap_data(be.get("gap_analysis_reasons"))
    if not isinstance(raw_reasons, Sequence) or isinstance(raw_reasons, (str, bytes)):
        return ()

    gap_lookups = {
        status: {(r.org_id, r.year_month, r.account_code): r.gap_amount for r in rows}
        for status, rows in pnl_by_status.items()
    }
    docs: list[ExplanationDoc] = []
    for view in raw_reasons:
        if isinstance(view, Mapping):
            docs.extend(
                _build_reason_docs_for_view(
                    view,
                    version_to_org,
                    version_approval_map,
                    org_name_by_id,
                    cycle_year_month,
                    gap_lookups,
                    grid_by_org_account,
                    grid_by_account,
                )
            )
    return tuple(docs)


def _build_run_kwargs(
    be: Mapping[str, Any],
    org_name_by_id: Mapping[str, str],
    base_version_id: str,
    cycle_year_month: str,
    *,
    load_pending: bool = False,
) -> dict[str, Any]:
    aggregate_raw = _unwrap_data(be.get("aggregates"))
    aggregate_data = aggregate_raw if isinstance(aggregate_raw, Mapping) else None
    ledger_to_org, approved_version_to_org = (
        _extract_approved_mappings(aggregate_data) if aggregate_data else ({}, {})
    )
    pending_version_to_org = (
        _extract_pending_version_orgs(be, approved_version_to_org, frozenset(org_name_by_id))
        if load_pending else {}
    )
    version_to_org = {**pending_version_to_org, **approved_version_to_org}
    version_approval_map = {
        **{vid: ApprovalStatus.UNAPPROVED for vid in pending_version_to_org},
        **{vid: ApprovalStatus.APPROVED for vid in approved_version_to_org},
    }
    grid_by_org_account, grid_by_account = _build_grid_sheet_type_map(be)

    monthly_pnl = _build_monthly_pnl(
        aggregate_data, ledger_to_org, org_name_by_id, grid_by_org_account, grid_by_account
    )
    pending_pnl = _build_pending_plan_pnl(
        be, frozenset(pending_version_to_org.values()), org_name_by_id, cycle_year_month,
        grid_by_org_account, grid_by_account,
    )
    explanations = _build_explanations(
        be,
        version_to_org,
        version_approval_map,
        org_name_by_id,
        cycle_year_month,
        {ApprovalStatus.APPROVED: monthly_pnl, ApprovalStatus.UNAPPROVED: pending_pnl},
        grid_by_org_account,
        grid_by_account,
    )
    return {"monthly_pnl": monthly_pnl, "explanations": explanations, **_version_maps(base_version_id, monthly_pnl, pending_pnl)}


def _version_maps(
    base_version_id: str,
    monthly_pnl: tuple[MonthlyPnl, ...],
    pending_pnl: tuple[MonthlyPnl, ...],
) -> dict[str, Any]:
    """승인본 기준 버전과, 있으면 검토 대기 제출본 손익을 별도 미승인 버전으로 둔다(Tier-1이 version_id로 조회)."""
    version_pnl_map = {base_version_id: monthly_pnl}
    version_statuses = {base_version_id: ApprovalStatus.APPROVED}
    if pending_pnl:
        pending_version_id = base_version_id.removesuffix("-approved") + "-pending"
        version_pnl_map[pending_version_id] = pending_pnl
        version_statuses[pending_version_id] = ApprovalStatus.UNAPPROVED
    return {"version_pnl_map": version_pnl_map, "version_approval_statuses": version_statuses}


def build_qna_request(
    be: Mapping[str, Any],
    message: str,
    history: Sequence[Mapping[str, Any]],
    requester_app_user_id: str,
    *,
    verify_unapproved_explanations: bool = False,
) -> tuple[QnARequestContext, dict[str, Any]]:
    """BE 응답과 대화 이력을 QnARequestContext 및 run_qna_request 키워드 인자로 변환한다.

    실행기 입력 규격 (`be` dict):
    - 기본 키 5개: `organizations`, `cycle`, `aggregates`, `grids`, `gap_analysis_reasons`
    - 4개 GET(`organizations`·`aggregates`·`grids`·`gap_analysis_reasons`)은 모두 요청자 권한
      (`X-Service-Key` + `X-On-Behalf-Of`)으로 조회한다(실행 전용 키 `agent-run-services`와 별도 키 필요).
    - `grids`는 승인 원장(`used_versions` 중 `review_event` 존재)마다 `parse_run_id`별 1개씩 필수
      (일부 누락 시 해당 원장 행 제외, 전체 비어 있고 `organization_values` 존재 시 `ValueError`).
    - 검토 대기 소명 검증용 선택 키 3개(경영기획만):
      `can_view_unapproved`(bool), `submissions`(`GET /submissions?collection_cycle_id=` 응답),
      `gap_analysis_plan`(`GET /gap-analysis?collection_cycle_id=&period_month=&comparison_basis=PLAN` 응답).
      이때 `grids`에 검토 대기 버전의 grid도 넣는다. `verify_document_version_id`가 있으면 그 버전 하나만 연다.

    검토 대기 소명은 `can_view_unapproved=True`이고 호출자가 `verify_unapproved_explanations=True`로 명시할 때만 읽는다.
    """
    if not isinstance(requester_app_user_id, str) or not requester_app_user_id.strip():
        raise ValueError("requester_app_user_id는 비어 있을 수 없습니다.")

    orgs = _extract_org_entries(be)
    org_name_by_id = dict(orgs)
    user_query = build_user_query(message, history)
    base_version_id, cycle_year_month = _build_base_version_id(be)
    can_view_unapproved = be.get("can_view_unapproved") is True
    load_pending = can_view_unapproved and verify_unapproved_explanations is True
    run_kwargs = _build_run_kwargs(
        be, org_name_by_id, base_version_id, cycle_year_month, load_pending=load_pending
    )
    has_unapproved = load_pending and any(
        doc.metadata.approval_status == ApprovalStatus.UNAPPROVED for doc in run_kwargs["explanations"]
    )

    ctx = QnARequestContext(
        user_query=user_query,
        allowed_org_ids=frozenset(org_name_by_id.keys()),
        base_version_id=base_version_id,
        requested_org_ids=match_requested_org_ids(user_query, orgs),
        requested_year_months=extract_requested_year_months(user_query, cycle_year_month),
        can_view_unapproved=can_view_unapproved,
        include_unapproved=has_unapproved,
        include_unapproved_reason="EXPLANATION_VERIFICATION" if has_unapproved else None,
    )
    return ctx, run_kwargs


__all__ = [
    "CLARIFY_HEADER",
    "build_qna_request",
    "build_user_query",
    "extract_requested_year_months",
    "match_requested_org_ids",
    "parse_krw_thousand_amount",
]
