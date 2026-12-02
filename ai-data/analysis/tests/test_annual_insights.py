from itertools import product

from annual_plan.insights import read_insights


def cycle(id, month):
    return {"collection_cycle_id": id, "collection_cycle_collection_month": month, "collection_cycle_planning_year": int(month[:4])}


def version(id, status):
    return {"document_version_id": id, "document_version_version_no": int(id), "document_version_workflow_status": status}


def ledger(id):
    return {"ledger_id": id, "organization_id": "1"}


def reason(version_id, reason_id, text):
    return {
        "reason": {"document_version_id": version_id, "gap_reason_id": reason_id},
        "revisions": [{"reason_revision_id": reason_id, "reason_revision_reason_kind": "ORIGINAL", "reason_revision_revision_no": 1,
                       "reason_revision_submitted_at": "2026-12-01", "reason_revision_content": text}],
        "links": [{"reason_revision_id": reason_id, "gap_cell_id": reason_id}],
    }


class Source:
    def __init__(self):
        self.calls = []
        self.months = [f"2026-{month:02d}" for month in range(1, 13)]

    def get(self, path):
        self.calls.append(path)
        grid = {
            "sheets": [{"version_sheet_id": "1", "version_sheet_sheet_name": "OpEx"}],
            "rows": [{"data_row_id": "1", "version_sheet_id": "1",
                      "data_row_account_key": "5100", "data_row_account_path": "광고선전비"}],
            "cells": [],
        }
        if path == "/cycles":
            return [cycle("11", "2026-11"), cycle("12", "2026-12"), cycle("13", "2027-01")]
        if path == "/organizations":
            return [{"organization_id": "1", "organization_name": "조직 A"}]
        if path.startswith("/aggregates?"):
            return {
                "used_versions": [{"ledger": ledger("1"), "review_event": {"parse_run_id": "1"}}],
                "organization_values": [
                    {"ledger_id": "1", "period_month": month, "account_key": "5100",
                     "value_type": kind, "approved_amount": amount}
                    for month, (kind, amount) in product(self.months, [("ACTUAL", "140"), ("PLAN", "100")])
                ],
            }
        if path == "/parse-runs/1/grid":
            return grid
        if path == "/parse-runs/3/grid":
            grid["cells"] = [
                {"data_row_id": "1", "cell_value_period_start": f"2027-{month:02d}-01",
                 "cell_value_normalized_value": "160", "cell_value_period_kind": "MONTH",
                 "cell_value_value_type": "PLAN", "cell_value_unit_code": "KRW_THOUSAND", "cell_value_value_kind": "AMOUNT"}
                for month in range(1, 13)
            ]
            return grid
        if path == "/ledgers?ledger_planning_year=2027":
            return [ledger("2")]
        if path == "/ledgers/2/lineage":
            return {"versions": [version("3", "PENDING_REVIEW")],
                    "review_events": [{"document_version_id": "3", "review_event_action": "SUBMIT", "parse_run_id": "3"}]}
        if path == "/versions/1/review-history":
            return {
                "events": [{"review_event_id": "9", "review_event_action": "APPROVE"}],
                "reasons": [{"review_event_id": "9", "gap_reason_id": month, "original_reason_revision_id": month} for month in ("11", "12")],
            }
        if path.startswith("/gap-analysis?"):
            month = path.split("period_month=")[1].split("&")[0]
            return {
                "rows": [{"data_row_id": "1", "data_row_account_key": "5100"}],
                "cells": [{"cell_value_id": "1", "data_row_id": "1", "cell_value_period_start": month}],
                "gaps": [{"gap_cell_id": month[-2:], "current_cell_value_id": "1", "baseline_cell_value_id": None}],
            }
        if path.startswith("/submissions?"):
            return [{"ledger": ledger("1"), "versions": [version("1", "APPROVED"), version("2", "REJECTED")]}]
        if path.startswith("/gap-analysis/reasons?"):
            return [reason("1", path[-2:], "공통 캠페인 집행 증가"), reason("2", "reject", "반려 소명")]
        raise AssertionError(path)


def test_existing_f8_is_used_for_approved_evidence_and_f9_uses_submitted_amounts():
    source = Source()
    result = read_insights(source, "12")
    assert result["analysis"]["db_verification_passed"]
    assert result["analysis"]["recurring_causes"][0]["cumulative_gap_amount"] == "80"
    assert result["analysis"]["account_trends"][0]["monthly_points"][0]["base_amount"] == "100"
    assert result["accounts"][0]["history"][0] == {"month": "2026-01", "plan": "100", "actual": "140"}
    assert result["accounts"][0]["baseline"]["plan_total"] == "1920"
    assert result["analysis"]["recurring_causes"][0]["repeat_month_count"] == 2
    assert result["analysis"]["account_trends"][0]["annual_gap_amount"] == "480"
    assert {item["evidence_quote"] for item in result["analysis"]["citations"]} == {"공통 캠페인 집행 증가"}
    assert result["analysis"]["advice_items"][0]["citation_ids"]
    account = result["accounts"][0]
    assert account["submitted_versions"] == [{"id": "3", "status": "PENDING_REVIEW"}]
    assert account["submitted"][0] == {"month": "2027-01", "amount": "160"}
    assert account["baseline_status"] == "READY"
    assert account["baseline"]["months"][0]["year_month"] == "2027-01"
    assert account["baseline"]["months"][0]["baseline"] == "140"


def test_does_not_shift_forecast_to_january_or_turn_missing_months_into_zeros():
    source = Source()
    source.months.remove("2026-03")
    result = read_insights(source, "11")
    account = result["accounts"][0]
    assert account["baseline_status"] == "HISTORY_UNALIGNED"
    assert account["baseline"] is None
    assert account["submitted"][0]["amount"] == "160"
    assert {"month": "2026-03", "plan": None, "actual": None} in account["history"]


def test_unrelated_approved_reason_text_does_not_become_a_repeated_cause():
    class DifferentReasons(Source):
        def get(self, path):
            if path.startswith("/gap-analysis/reasons?"):
                return [reason("1", path[-2:], "부품 고장" if path.endswith("-11") else "전력 단가 인상")]
            return super().get(path)

    assert read_insights(DifferentReasons(), "12")["analysis"]["recurring_causes"] == []



def test_uploaded_but_unsubmitted_plan_is_not_displayed():
    class Unsubmitted(Source):
        def get(self, path):
            result = super().get(path)
            if path == "/ledgers/2/lineage":
                result["review_events"] = []
            return result

    source = Unsubmitted()
    account = read_insights(source, "12")["accounts"][0]
    assert account["submitted"] == []
    assert account["baseline_status"] == "PLAN_INCOMPLETE"
    assert "/parse-runs/3/grid" not in source.calls
