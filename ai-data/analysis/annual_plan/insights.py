"""FR-E4-01 읽기 전용 데이터 연결. BE의 승인 집계와 소명 조회를 사용한다."""
from collections import defaultdict
from decimal import Decimal

from contracts import (
    ApprovalStatus, ExplanationDoc, ExplanationMeta, ImpactNature, MonthlyPnl,
    ReasonTag, SheetType, TaggingResult, ValueType, gap_rate_of,
)
from plan_review import validate_plan_baseline

from .advisor import generate_next_year_plan_advice
from .diagnostics import build_window_months


class CycleNotFound(LookupError):
    pass


def _serialize_amounts(row, *fields):
    return {**row, **{field: None if row[field] is None else str(row[field]) for field in fields}}


def _analysis_response(report):
    # 분석 모델 안에서는 천원 정수를 쓰고, 외부 응답만 공통 Decimal 문자열로 변환한다.
    data = report.model_dump(mode="json", exclude={"markdown"})
    data["recurring_causes"] = [
        _serialize_amounts(cause, "cumulative_gap_amount", "cumulative_abs_gap_amount")
        for cause in data["recurring_causes"]
    ]
    data["account_trends"] = [{
        **_serialize_amounts(trend, "annual_base_amount", "annual_curr_amount", "annual_gap_amount",
                            "one_off_gap_amount", "timing_gap_amount", "normalized_curr_amount", "normalized_gap_amount"),
        "monthly_points": [_serialize_amounts(point, "base_amount", "curr_amount", "gap_amount")
                           for point in trend["monthly_points"]],
    } for trend in data["account_trends"]]
    return data


def _month(value):
    return value[:7]


def _amount(value):
    amount = Decimal(value)
    if amount != amount.to_integral_value():
        raise ValueError("금액은 천원 정수여야 합니다.")
    return int(amount)


# 첨부1 양식(be/.../template-layouts/attachment1.json)의 데이터 시트. BE 응답에는 매출·비용 유형 값이 없어
# 시트 이름이 정확히 같을 때만 매핑하고, 나머지 계정은 excluded_accounts에 사유와 함께 돌려준다.
SHEET_TYPES = {"OpEx_세부_IFRS15後": SheetType.OPEX, "매출_세부_IFRS15後": SheetType.REVENUE}
SHEET_UNMAPPED = "SHEET_UNMAPPED"


def _accounts(grid):
    """data_row_id → (계정 코드, 계정 이름, 시트 유형 또는 None, 시트 이름)."""
    names = {sheet["version_sheet_id"]: sheet["version_sheet_sheet_name"] for sheet in grid["sheets"]}
    return {
        row["data_row_id"]: (
            row["data_row_account_key"],
            row["data_row_account_path"] or row["data_row_account_key"],
            SHEET_TYPES.get(names.get(row["version_sheet_id"])),
            names.get(row["version_sheet_id"]),
        )
        for row in grid["rows"] if row["data_row_account_key"]
    }


def _note_unmapped(unmapped, org, account):
    code, label, sheet, sheet_name = account
    if sheet is None:
        unmapped[org, code] = (label, sheet_name)


def _approved_history(api, cycles, org_names, unmapped):
    amounts = defaultdict(lambda: defaultdict(int))
    accounts = {}
    for cycle in cycles:
        result = api.get(f"/aggregates?collection_cycle_id={cycle['collection_cycle_id']}")
        year = str(cycle["collection_cycle_planning_year"])
        ledgers = {}
        for used in result["used_versions"]:
            if not used["review_event"] or not used["review_event"]["parse_run_id"]:
                continue
            ledger = used["ledger"]
            org_id = str(ledger["organization_id"])
            ledgers[str(ledger["ledger_id"])] = org_id
            run = used["review_event"]["parse_run_id"]
            for account in _accounts(api.get(f"/parse-runs/{run}/grid")).values():
                code, label, sheet, _ = account
                if sheet:
                    accounts[org_id, code] = (label, sheet)
                _note_unmapped(unmapped, org_id, account)
        for row in result["organization_values"]:
            org = ledgers.get(str(row["ledger_id"]))
            month, code = _month(row["period_month"]), row["account_key"]
            kind, value = row["value_type"], row["approved_amount"]
            if org and month.startswith(year + "-") and code and kind in {"ACTUAL", "PLAN"} and value is not None:
                amounts[org, code, month][kind] += _amount(value)
    rows = {}
    for (org, code, month), values in amounts.items():
        account = accounts.get((org, code))
        if not account or not {"ACTUAL", "PLAN"} <= values.keys():
            continue
        actual, plan = values["ACTUAL"], values["PLAN"]
        rows[org, code, month] = MonthlyPnl(
            fiscal_year=int(month[:4]), month=int(month[5:]), year_month=month, value_type=ValueType.ACTUAL,
            org_id=org, org_name=org_names.get(org, org), sheet_type=account[1],
            account_code=code, account_name=account[0], base_amount=plan, curr_amount=actual,
            gap_amount=actual - plan, gap_rate=gap_rate_of(plan, actual - plan),
        )
    return rows, amounts, accounts


def _approval_revisions(api, version_id):
    # BE는 소명 판본을 검토 요청(SUBMIT) 때만 남긴다. 승인된 판본 = 마지막 승인 직전 요청 판본(이력은 id 오름차순).
    history = api.get(f"/versions/{version_id}/review-history")
    actions = [event["review_event_action"] for event in history["events"]]
    if "APPROVE" not in actions:
        return {}
    last_approve = len(actions) - 1 - actions[::-1].index("APPROVE")
    submits = [event for event in history["events"][:last_approve] if event["review_event_action"] == "SUBMIT"]
    if not submits:
        return {}
    event_id = str(submits[-1]["review_event_id"])
    return {
        str(item["gap_reason_id"]): str(item["original_reason_revision_id"])
        for item in history["reasons"] if str(item["review_event_id"]) == event_id
    }


def _gap_accounts(api, cycle_id, month):
    overview = api.get(f"/gap-analysis?collection_cycle_id={cycle_id}&period_month={month}&comparison_basis=PLAN")
    rows = {str(row["data_row_id"]): row["data_row_account_key"] for row in overview["rows"]}
    cells = {str(cell["cell_value_id"]): cell for cell in overview["cells"]}
    accounts = {}
    for gap in overview["gaps"]:
        cell = cells.get(str(gap["current_cell_value_id"])) or cells.get(str(gap["baseline_cell_value_id"]))
        if cell and _month(cell["cell_value_period_start"] or "") == month:
            accounts[str(gap["gap_cell_id"])] = rows.get(str(cell["data_row_id"]))
    return accounts


def _eligible_reasons(api, cycles, history):
    result = {}
    snapshots = {}
    months = {key[2] for key in history}
    for cycle in cycles:
        month, cycle_id = _month(cycle["collection_cycle_collection_month"]), cycle["collection_cycle_id"]
        if month not in months:
            continue
        approved = {
            str(version["document_version_id"]): str(item["ledger"]["organization_id"])
            for item in api.get(f"/submissions?collection_cycle_id={cycle_id}") if item["ledger"]
            for version in item["versions"] if version["document_version_workflow_status"] == "APPROVED"
        }
        if not approved:
            continue
        accounts = _gap_accounts(api, cycle_id, month)
        for view in api.get(f"/gap-analysis/reasons?collection_cycle_id={cycle_id}&period_month={month}"):
            version = str(view["reason"]["document_version_id"])
            if version not in approved:
                continue
            if version not in snapshots:
                snapshots[version] = _approval_revisions(api, version)
            _collect_approved_reason(view, month, approved[version], snapshots[version], accounts, history, result)
    return list(result.values())


def _collect_approved_reason(view, month, org, revisions, accounts, history, result):
    reason_id = str(view["reason"]["gap_reason_id"])
    selected_revision = revisions.get(reason_id)
    revision = next((rev for rev in view["revisions"]
                     if str(rev["reason_revision_id"]) == selected_revision
                     and rev["reason_revision_reason_kind"] == "ORIGINAL"), None)
    if not revision or not revision["reason_revision_submitted_at"]:
        return
    text = revision["reason_revision_content"].strip()
    if not text:
        return
    for link in view["links"]:
        if str(link["reason_revision_id"]) != selected_revision:
            continue
        code = accounts.get(str(link["gap_cell_id"]))
        row = history.get((org, code, month))
        if row is None:
            continue
        doc_id = f"reason-{reason_id}-{code}-{month}"
        result[doc_id] = ExplanationDoc(
            doc_id=doc_id, text=text,
            metadata=ExplanationMeta(
                org_id=org, org_name=row.org_name, account_code=code, sheet_type=row.sheet_type,
                year_month=month, gap_amount=row.gap_amount, tags=[], approval_status=ApprovalStatus.APPROVED,
            ),
        )


def _plan_versions(api, year):
    for ledger in api.get(f"/ledgers?ledger_planning_year={year}"):
        lineage = api.get(f"/ledgers/{ledger['ledger_id']}/lineage")
        runs = {(str(event["document_version_id"]), event["review_event_action"]): event["parse_run_id"]
                for event in lineage["review_events"] if event["parse_run_id"]}
        candidates = []
        for version in lineage["versions"]:
            status = version["document_version_workflow_status"]
            kind = {"APPROVED": "APPROVE", "PENDING_REVIEW": "SUBMIT"}.get(status)
            run = runs.get((str(version["document_version_id"]), kind))
            if run:
                candidates.append((version, run))
        if candidates:
            version, run = max(candidates, key=lambda entry: entry[0]["document_version_version_no"])
            yield ledger, version, run


def _submitted_plans(api, year, unmapped):
    amounts = defaultdict(lambda: defaultdict(int))
    sources = defaultdict(dict)
    for ledger, version, run in _plan_versions(api, year):
        version_id = version["document_version_id"]
        grid = api.get(f"/parse-runs/{run}/grid")
        accounts = _accounts(grid)
        for account in accounts.values():
            _note_unmapped(unmapped, str(ledger["organization_id"]), account)
        for cell in grid["cells"]:
            account = accounts.get(cell["data_row_id"])
            period = cell["cell_value_period_start"]
            value = cell["cell_value_normalized_value"]
            if not account or not account[2] or not period or not period.startswith(f"{year}-") or value is None:
                continue
            if (cell["cell_value_period_kind"], cell["cell_value_value_type"], cell["cell_value_unit_code"], cell["cell_value_value_kind"]) != ("MONTH", "PLAN", "KRW_THOUSAND", "AMOUNT"):
                continue
            key = str(ledger["organization_id"]), account[0]
            amounts[key][_month(period)] += _amount(value)
            sources[key][str(version_id)] = version["document_version_workflow_status"]
    return amounts, sources


def _baseline(past, submitted, year):
    months = [f"{year}-{month:02d}" for month in range(1, 13)]
    if any(month not in submitted for month in months):
        return None, "PLAN_INCOMPLETE"
    if not past or past[-1][0] != f"{year - 1}-12":
        return None, "HISTORY_UNALIGNED"
    contiguous = [past[-1]]
    for month, value in reversed(past[:-1]):
        y, m = map(int, contiguous[-1][0].split("-"))
        previous = f"{y if m > 1 else y - 1}-{m - 1 if m > 1 else 12:02d}"
        if month != previous:
            break
        contiguous.append((month, value))
    if len(contiguous) < 6:
        return None, "HISTORY_INCOMPLETE"
    result = validate_plan_baseline(list(reversed(contiguous)), [submitted[month] for month in months])
    data = _serialize_amounts(result.model_dump(mode="json"), "baseline_total", "plan_total")
    data["months"] = [_serialize_amounts(month, "baseline", "lo80", "hi80", "lo95", "hi95")
                      for month in data["months"]]
    return data, "READY"


def read_insights(api, cycle_id):
    cycles = api.get("/cycles")
    selected = next((cycle for cycle in cycles if str(cycle["collection_cycle_id"]) == cycle_id), None)
    if not selected:
        raise CycleNotFound("회차 없음")
    end = _month(selected["collection_cycle_collection_month"])
    if selected["collection_cycle_planning_year"] != int(end[:4]):
        raise ValueError("계획 연도와 기준월의 연도가 일치해야 합니다.")
    next_year = int(end[:4]) + 1
    window = build_window_months(end)
    org_names = {str(org["organization_id"]): org["organization_name"] for org in api.get("/organizations")}
    relevant = [cycle for cycle in cycles if _month(cycle["collection_cycle_collection_month"]) <= end]
    by_year = {cycle["collection_cycle_planning_year"]: cycle for cycle in sorted(
        relevant, key=lambda cycle: cycle["collection_cycle_collection_month"],
    ) if int(end[:4]) - 2 <= cycle["collection_cycle_planning_year"] <= int(end[:4])}
    by_year[selected["collection_cycle_planning_year"]] = selected
    unmapped = {}
    history, amounts, accounts = _approved_history(api, by_year.values(), org_names, unmapped)
    reasons = _eligible_reasons(api, [
        cycle for cycle in relevant if _month(cycle["collection_cycle_collection_month"]) in window
    ], history)
    taggings = [TaggingResult(
        doc_id=doc.doc_id, evidence_quote=doc.text, normalized_cause=" ".join(doc.text.split()),
        primary_tag=ReasonTag.OTHER, impact_nature=ImpactNature.UNKNOWN, needs_followup=False,
    ) for doc in reasons]
    f8 = generate_next_year_plan_advice(tuple(history.values()), reasons, taggings, end_month=end, match_exact_text=True)
    if not f8.db_verification_passed:
        raise ValueError("연간 집계 검산 실패")
    submitted, sources = _submitted_plans(api, next_year, unmapped)
    excluded = _excluded_accounts(unmapped, accounts, org_names)
    excluded_keys = {(item["org_id"], item["account_code"]) for item in excluded}
    return {
        "start_month": window[0], "end_month": end, "plan_year": next_year,
        "analysis": _analysis_response(f8),
        "accounts": _account_reviews(amounts, accounts, submitted, sources, org_names, window, next_year, excluded_keys),
        "excluded_accounts": excluded,
    }


def _excluded_accounts(unmapped, accounts, org_names):
    """매출·비용으로 매핑하지 못해 F8·F9에서 뺀 계정. 다른 버전에서 매핑된 계정은 빼지 않은 것으로 본다."""
    return [{
        "org_id": org, "org_name": org_names.get(org, org), "account_code": code, "account_name": label,
        "sheet_name": sheet_name, "reason": SHEET_UNMAPPED,
    } for (org, code), (label, sheet_name) in sorted(unmapped.items()) if (org, code) not in accounts]


def _account_reviews(amounts, accounts, submitted, sources, org_names, window, next_year, excluded_keys):
    """F9 계정별 검토. 매핑하지 못해 excluded_accounts로 돌려준 계정은 넣지 않는다(새 계정의 차년도 계획은 남긴다)."""
    by_account = defaultdict(dict)
    for (org, code, month), values in amounts.items():
        if month <= window[-1]:
            by_account[org, code][month] = values
    reviews = []
    for key in sorted((by_account.keys() | submitted.keys()) - excluded_keys):
        org, code = key
        history = by_account[key]
        actuals = [(month, row["ACTUAL"]) for month, row in sorted(history.items()) if "ACTUAL" in row]
        future = submitted.get(key, {})
        baseline, status = _baseline(actuals, future, next_year)
        if not future and not any(month in window for month, _ in actuals):
            continue
        reviews.append({
            "org_id": org, "org_name": org_names.get(org, org), "account_code": code,
            "account_name": accounts.get(key, (code,))[0],
            "history": [_serialize_amounts({"month": month, "plan": history.get(month, {}).get("PLAN"),
                                             "actual": history.get(month, {}).get("ACTUAL")}, "plan", "actual")
                        for month in window],
            "submitted": [{"month": month, "amount": str(value)} for month, value in sorted(future.items())],
            "submitted_versions": [{"id": version, "status": version_status} for version, version_status in sorted(sources.get(key, {}).items())],
            "baseline": baseline, "baseline_status": status,
        })
    return reviews
