from itertools import product
from pathlib import Path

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
            "sheets": [{"version_sheet_id": "1", "version_sheet_sheet_name": "OpEx_세부_IFRS15後"}],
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
                # 실제 BE처럼 판본은 검토 요청(SUBMIT)에만 붙고 승인(APPROVE)에는 없다
                "events": [{"review_event_id": "8", "review_event_action": "SUBMIT"},
                           {"review_event_id": "9", "review_event_action": "APPROVE"}],
                "reasons": [{"review_event_id": "8", "gap_reason_id": month, "original_reason_revision_id": month} for month in ("11", "12")],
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


def citation_quotes(result):
    return {item["evidence_quote"] for item in result["analysis"]["citations"]}


def test_only_exact_template_sheet_names_are_mapped_and_the_rest_are_returned_with_a_reason():
    sheets = {"2": "매출원가", "3": "판매비와관리비", "4": "인건비"}

    class OtherSheets(Source):
        def get(self, path):
            result = super().get(path)
            if path == "/parse-runs/1/grid":
                result["sheets"] += [{"version_sheet_id": id, "version_sheet_sheet_name": name} for id, name in sheets.items()]
                result["rows"] += [{"data_row_id": id, "version_sheet_id": id, "data_row_account_key": f"{id}000",
                                    "data_row_account_path": name} for id, name in sheets.items()]
            if path.startswith("/aggregates?"):
                result["organization_values"] += [
                    {"ledger_id": "1", "period_month": month, "account_key": f"{id}000", "value_type": kind, "approved_amount": "50"}
                    for id in sheets for month, kind in product(self.months, ["ACTUAL", "PLAN"])
                ]
            return result

    result = read_insights(OtherSheets(), "12")

    assert {trend["account_code"] for trend in result["analysis"]["account_trends"]} == {"5100"}
    assert {account["account_code"] for account in result["accounts"]} == {"5100"}
    assert result["excluded_accounts"] == [
        {"org_id": "1", "org_name": "조직 A", "account_code": f"{id}000", "account_name": name,
         "sheet_name": name, "reason": "SHEET_UNMAPPED"}
        for id, name in sorted(sheets.items())
    ]


def test_latest_of_two_approvals_selects_the_reason_revision():
    class TwoApprovals(Source):
        def get(self, path):
            result = super().get(path)
            if path == "/versions/1/review-history":
                result["events"][:0] = [{"review_event_id": "6", "review_event_action": "SUBMIT"},
                                        {"review_event_id": "7", "review_event_action": "APPROVE"}]
                result["reasons"] += [{"review_event_id": "6", "gap_reason_id": month, "original_reason_revision_id": f"old{month}"}
                                      for month in ("11", "12")]
            if path.startswith("/gap-analysis/reasons?"):
                for view in result:
                    id = view["reason"]["gap_reason_id"]
                    view["revisions"].append({**view["revisions"][0], "reason_revision_id": f"old{id}",
                                              "reason_revision_content": "첫 승인 때 문구"})
                    view["links"].append({"reason_revision_id": f"old{id}", "gap_cell_id": id})
            return result

    assert citation_quotes(read_insights(TwoApprovals(), "12")) == {"공통 캠페인 집행 증가"}


def test_revision_written_after_approval_is_not_used_for_text_or_links():
    class RevisedAfterApproval(Source):
        def get(self, path):
            result = super().get(path)
            if path == "/parse-runs/1/grid":
                result["rows"].append({"data_row_id": "2", "version_sheet_id": "1", "data_row_account_key": "5200",
                                       "data_row_account_path": "지급수수료"})
            if path.startswith("/aggregates?"):
                result["organization_values"] += [
                    {"ledger_id": "1", "period_month": month, "account_key": "5200", "value_type": kind, "approved_amount": amount}
                    for month, (kind, amount) in product(self.months, [("ACTUAL", "90"), ("PLAN", "100")])
                ]
            if path.startswith("/gap-analysis?"):
                month = path.split("period_month=")[1].split("&")[0]
                result["rows"].append({"data_row_id": "2", "data_row_account_key": "5200"})
                result["cells"].append({"cell_value_id": "2", "data_row_id": "2", "cell_value_period_start": month})
                result["gaps"].append({"gap_cell_id": f"b{month[-2:]}", "current_cell_value_id": "2", "baseline_cell_value_id": None})
            if path.startswith("/gap-analysis/reasons?"):
                for view in result:
                    id = view["reason"]["gap_reason_id"]
                    # 승인 뒤에 쓴 리비전이 앞에 오고, 다른 계정(5200)의 갭에 연결된다.
                    view["revisions"].insert(0, {**view["revisions"][0], "reason_revision_id": f"late{id}",
                                                 "reason_revision_revision_no": 2, "reason_revision_content": "승인 뒤 수정"})
                    view["links"].append({"reason_revision_id": f"late{id}", "gap_cell_id": f"b{id}"})
            return result

    result = read_insights(RevisedAfterApproval(), "12")

    assert citation_quotes(result) == {"공통 캠페인 집행 증가"}
    assert all("-5200-" not in item["doc_id"] for item in result["analysis"]["citations"])


def test_rejected_version_with_a_submit_event_is_not_used_as_the_submitted_plan():
    class RejectedResubmit(Source):
        def get(self, path):
            if path == "/ledgers/2/lineage":
                return {"versions": [version("3", "PENDING_REVIEW"), version("4", "REJECTED")],
                        "review_events": [{"document_version_id": id, "review_event_action": "SUBMIT", "parse_run_id": id}
                                          for id in ("3", "4")]}
            return super().get(path)

    source = RejectedResubmit()
    account = read_insights(source, "12")["accounts"][0]

    assert account["submitted_versions"] == [{"id": "3", "status": "PENDING_REVIEW"}]
    assert "/parse-runs/4/grid" not in source.calls


def test_baseline_uses_only_the_contiguous_months_after_a_missing_month():
    source = Source()
    source.months.remove("2026-05")

    account = read_insights(source, "12")["accounts"][0]

    assert account["baseline_status"] == "READY"
    assert account["baseline"]["used_history_months"] == 7


def test_five_months_of_history_are_not_enough_for_a_baseline():
    source = Source()
    source.months = [f"2026-{month:02d}" for month in range(8, 13)]

    account = read_insights(source, "12")["accounts"][0]

    assert account["baseline_status"] == "HISTORY_INCOMPLETE"
    assert account["baseline"] is None


def test_aggregate_rows_outside_the_cycle_year_or_without_an_amount_are_ignored():
    class NoisyAggregate(Source):
        def get(self, path):
            result = super().get(path)
            if path.startswith("/aggregates?"):
                result["organization_values"] += [
                    {"ledger_id": "1", "period_month": "2025-12", "account_key": "5100", "value_type": kind, "approved_amount": "140"}
                    for kind in ("ACTUAL", "PLAN")
                ] + [{"ledger_id": "1", "period_month": "2026-01", "account_key": "5100", "value_type": "ACTUAL", "approved_amount": None}]
            return result

    account = read_insights(NoisyAggregate(), "12")["accounts"][0]

    assert account["baseline"]["used_history_months"] == 12


class PlanWithUnmappedSheet(Source):
    """차년도 계획 grid에 미매핑 시트("인건비")가 있고, 그 시트에 승인 이력에서는 매핑된 5100과 새 계정 6100이 있다."""

    def get(self, path):
        result = super().get(path)
        if path == "/parse-runs/3/grid":
            result["sheets"].append({"version_sheet_id": "2", "version_sheet_sheet_name": "인건비"})
            result["rows"] += [{"data_row_id": id, "version_sheet_id": "2", "data_row_account_key": code,
                                "data_row_account_path": code} for id, code in (("2", "5100"), ("3", "6100"))]
            result["cells"] += [
                {**result["cells"][0], "data_row_id": id, "cell_value_period_start": f"2027-{month:02d}-01",
                 "cell_value_normalized_value": amount}
                for id, amount in (("2", "50"), ("3", "70")) for month in range(1, 13)
            ]
        return result


def test_account_mapped_in_another_version_is_not_reported_as_excluded():
    result = read_insights(PlanWithUnmappedSheet(), "12")

    assert [item["account_code"] for item in result["excluded_accounts"]] == ["6100"]


def test_unmapped_plan_sheet_is_reported_and_kept_out_of_submitted_amounts():
    result = read_insights(PlanWithUnmappedSheet(), "12")

    assert {account["account_code"] for account in result["accounts"]} == {"5100"}
    assert result["accounts"][0]["submitted"][0] == {"month": "2027-01", "amount": "160"}
    assert result["excluded_accounts"][0]["sheet_name"] == "인건비"



A2A = Path(__file__).resolve().parents[2] / "a2a"   # 서비스가 쓰는 CellSure API 클라이언트(cellsure_ax)


def test_서비스는_설정이_없으면_루프백에만_바인딩한다(monkeypatch):
    monkeypatch.syspath_prepend(str(A2A))
    from annual_plan.insights_service import bind_address

    assert bind_address({}) == ("127.0.0.1", 8087)


def test_클러스터_배포에서는_환경변수의_주소와_포트로_바인딩한다(monkeypatch):
    monkeypatch.syspath_prepend(str(A2A))
    from annual_plan.insights_service import bind_address

    env = {"CELLSURE_ANNUAL_ANALYSIS_HOST": "0.0.0.0", "CELLSURE_ANNUAL_ANALYSIS_PORT": "9000"}

    assert bind_address(env) == ("0.0.0.0", 9000)
