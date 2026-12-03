"""조회 도구 시험. BE·모델 없이 가짜 API로 돈다: python -m unittest discover -s tests"""

import unittest

from cellsure_ax.cellsure_api import ApiError
from cellsure_ax.tools import get_gaps, list_open_submissions, run_tool


class FakeApi:
    def __init__(self, responses):
        self.responses = responses

    def get(self, path):
        value = self.responses[path]
        if isinstance(value, Exception):
            raise value
        return value


GAPS = {
    "version": {"document_version_workflow_status": "PENDING_REVIEW"},
    "comparisons": [{"gap_comparison_id": "1", "gap_comparison_comparison_kind": "PREVIOUS_VS_CURRENT"},
                    {"gap_comparison_id": "2", "gap_comparison_comparison_kind": "PLAN_VS_CURRENT"}],
    "gaps": [
        {"gap_cell_id": "10", "gap_comparison_id": "1", "gap_cell_match_key": "OpEx|T01|A1000|R1|2026-02-01|2026-02-28",
         "gap_cell_change_kind": "CHANGED", "gap_cell_delta_value": "-22949", "gap_cell_delta_rate": "-0.0599997",
         "gap_cell_exceeds_threshold": True},
        {"gap_cell_id": "11", "gap_comparison_id": "2", "gap_cell_match_key": "OpEx|T01|A1000|R1|2026-02-01|2026-02-28",
         "gap_cell_change_kind": "CHANGED", "gap_cell_delta_value": "-10", "gap_cell_delta_rate": "-0.001",
         "gap_cell_exceeds_threshold": False},
    ],
}


class ToolsTest(unittest.TestCase):

    def test_임계를_넘은_갭만_뜻과_퍼센트를_붙여_준다(self):
        out = get_gaps(FakeApi({"/versions/7/gaps": GAPS}), "7")

        self.assertEqual([g["gap_cell_id"] for g in out["gaps"]], ["10"])
        gap = out["gaps"][0]
        self.assertEqual(gap["account_code"], "A1000")
        self.assertIn("직전 승인본", gap["comparison_meaning"])
        self.assertEqual(gap["delta_rate_percent"], -6.0)
        self.assertEqual(gap["delta_thousand_krw"], "-22949")
        self.assertEqual((gap["period_start"], gap["period_end"]), ("2026-02-01", "2026-02-28"))

    def test_같은_항목_기간의_두_비교_갭을_한_묶음으로_준다(self):
        both = dict(GAPS, gaps=[GAPS["gaps"][0], dict(GAPS["gaps"][1], gap_cell_exceeds_threshold=True),
                                dict(GAPS["gaps"][0], gap_cell_id="12",
                                     gap_cell_match_key="OpEx|T01|A2000|R1|2026-03-01|2026-03-31")])
        out = get_gaps(FakeApi({"/versions/7/gaps": both}), "7")

        self.assertEqual(len(out["gaps"]), 3)
        self.assertEqual([[g["gap_cell_id"] for g in i["gaps"]] for i in out["items"]], [["10", "11"], ["12"]])
        first = out["items"][0]
        self.assertEqual((first["account_code"], first["period_start"]), ("A1000", "2026-02-01"))
        self.assertEqual([g["comparison"] for g in first["gaps"]], ["PREVIOUS_VS_CURRENT", "PLAN_VS_CURRENT"])
        self.assertIn("묶음", out["items_note"])

    def test_행_의미_키_칸_수가_달라도_기간은_뒤의_두_칸이다(self):
        # 매출 시트 키는 시트|사업부|대분류|중분류|세부|기간 시작|기간 끝(7칸). 앞에서 6칸으로 자르면 기간이 밀렸다.
        sales = dict(GAPS["gaps"][0], gap_cell_match_key="매출_세부|사업부2|VAS|1400 부가서비스|퍼펙트콜|2026-02-01|2026-02-28")
        out = get_gaps(FakeApi({"/versions/7/gaps": dict(GAPS, gaps=[sales])}), "7")

        gap = out["gaps"][0]
        self.assertEqual((gap["sheet"], gap["account_code"]), ("매출_세부", "VAS"))
        self.assertEqual(gap["row_key"], "1400 부가서비스|퍼펙트콜")
        self.assertEqual((gap["period_start"], gap["period_end"]), ("2026-02-01", "2026-02-28"))

    def test_열린_회차의_최신_버전과_대기_Ping을_센다(self):
        api = FakeApi({
            "/cycles": [{"collection_cycle_id": "1", "collection_cycle_status": "OPEN",
                         "collection_cycle_collection_month": "2026-02-01", "collection_cycle_due_at": None},
                        {"collection_cycle_id": "2", "collection_cycle_status": "CLOSED"}],
            "/submissions?collection_cycle_id=1": [{
                "ledger": {"ledger_name": "조직B"},
                "versions": [{"document_version_id": "5", "document_version_version_no": 1,
                              "document_version_workflow_status": "APPROVED"},
                             {"document_version_id": "6", "document_version_version_no": 2,
                              "document_version_workflow_status": "PENDING_REVIEW"}],
                "gaps": GAPS["gaps"], "reasons": [],
                "notifications": [{"notification_kind": "PING", "notification_status": "PENDING"}]}],
        })

        [row] = list_open_submissions(api)

        self.assertEqual((row["latest_document_version_id"], row["gaps_over_threshold"], row["pending_pings"]),
                         ("6", 1, 1))

    def test_권한_오류는_모델이_읽을_결과로_돌려준다(self):
        api = FakeApi({"/versions/9/gaps": ApiError(403, "FORBIDDEN", "접근 권한이 없습니다.")})

        self.assertEqual(run_tool(api, "get_gaps", {"document_version_id": "9"})["error"], "FORBIDDEN")

    def test_없는_도구와_잘못된_인자도_오류_결과다(self):
        self.assertIn("없는 도구", run_tool(FakeApi({}), "approve", {})["error"])
        self.assertEqual(run_tool(FakeApi({}), "get_gaps", {"wrong": 1})["error"], "BAD_ARGUMENTS")


if __name__ == "__main__":
    unittest.main()


class LimitGapsTest(unittest.TestCase):
    """QA A-1(12/4): 갭 1,032건 버전의 get_gaps가 61만 자라 리포트 초안이 외부 모델 입력 한도(400)를 넘었다."""

    @staticmethod
    def result(n):
        gaps = [{"gap_cell_id": str(i), "comparison": "PLAN_VS_CURRENT" if i % 2 else "PREVIOUS_VS_CURRENT",
                 "sheet": "OpEx" if i % 3 else "매출", "account_code": f"A{i}", "row_key": None,
                 "period_start": "2026-02-01", "period_end": "2026-02-28", "organization_code": "T01",
                 "delta_thousand_krw": str(i * (-1 if i % 4 else 1))} for i in range(1, n + 1)]
        return {"document_version_id": "9", "status": "PENDING_REVIEW", "gaps": gaps, "items_note": "x", "items": []}

    def test_상한_이하는_그대로_돌려준다(self):
        from cellsure_ax.tools import limit_gaps
        r = self.result(60)
        self.assertIs(limit_gaps(r), r)

    def test_많으면_증감액이_큰_갭만_남기고_전체_건수를_적는다(self):
        from cellsure_ax.tools import MAX_GAPS_SHOWN, limit_gaps
        out = limit_gaps(self.result(1032))
        self.assertEqual((out["total_gaps"], out["shown_gaps"], len(out["gaps"])), (1032, MAX_GAPS_SHOWN, MAX_GAPS_SHOWN))
        self.assertEqual(out["gaps"][0]["gap_cell_id"], "1032")   # |증감액| 가장 큰 것부터
        self.assertEqual(sum(out["gaps_by_comparison"].values()), 1032)
        self.assertEqual(sum(out["gaps_by_sheet"].values()), 1032)
        self.assertEqual(sum(len(i["gaps"]) for i in out["items"]), MAX_GAPS_SHOWN)
        self.assertIn("지어내지", out["truncated_note"])

    def test_오류_응답은_건드리지_않는다(self):
        from cellsure_ax.tools import limit_gaps
        err = {"error": "NOT_FOUND", "message": "없음"}
        self.assertIs(limit_gaps(err), err)
