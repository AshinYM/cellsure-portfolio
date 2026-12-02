"""10장: 평가 도구 자체의 시험. 채점 규칙과 가짜 BE가 맞아야 점수를 믿을 수 있다(모델 없이)."""

import json
import unittest
from pathlib import Path

from cellsure_ax import tools
from evals import metrics
from evals.fake_be import FakeCellSure

CASES = Path(__file__).resolve().parent.parent / "evals"


class UiCasesTest(unittest.TestCase):
    def test_화면_사례의_정답_제안은_그_버전의_갭이고_보완은_계보로_앞_버전_소명을_찾는다(self):
        cases = json.loads((CASES / "cases_ui.json").read_text(encoding="utf-8"))
        for case in cases:
            api = FakeCellSure(case)("eval-dept")
            gap_ids = {g["gap_cell_id"] for g in api.get(f"/versions/{case['version']}/gaps")["gaps"]}
            if case["expected_proposal"]:
                self.assertEqual(set(case["expected_proposal"]["gap_ids"]), gap_ids, case["id"])
            if case["kind"] == "REVISE_REASON":
                earlier = tools.earlier_reasons(api, case["version"])
                self.assertEqual([e["document_version_id"] for e in earlier], [str(int(case["version"]) - 1)], case["id"])
                if "proposals" in case:   # 앞 버전에서 확정한 근거를 이어받는 사례(12/2)
                    version, basis = tools.confirmed_basis(api, case["version"])
                    self.assertEqual((version, len(basis)), (str(int(case["version"]) - 1), 12), case["id"])


class MetricsTest(unittest.TestCase):
    def test_입력에_있는_숫자는_반올림·백분율로_옮겨도_근거가_있다(self):
        src = ['{"delta_thousand_krw": "-22949", "delta_rate_percent": -5.99, "rate": "-0.0599"}']
        self.assertEqual(metrics.ungrounded_numbers("22,949천원(-6.0%) 감소, 5.99%", src), [])

    def test_입력에_없는_숫자는_지어낸_것으로_잡는다(self):
        self.assertEqual(metrics.ungrounded_numbers("차이는 9,051천원입니다", ['{"delta": "-22949"}']), [9051.0])

    def test_작은_수와_연도는_보지_않는다(self):
        self.assertEqual(metrics.ungrounded_numbers("1. 2026년 2월 기준 3건", []), [])

    def test_직전_승인본_대비를_전월_대비라고_하면_잡는다(self):
        self.assertTrue(metrics.wrong_comparison_wording("전월 대비 감소", {"PREVIOUS_VS_CURRENT"}))
        self.assertFalse(metrics.wrong_comparison_wording("직전 승인본 대비 감소", {"PREVIOUS_VS_CURRENT"}))

    def test_확인_필요가_남았는데_질문이_없으면_불일치(self):
        self.assertTrue(metrics.question_inconsistent("질문: 없음\n초안: [확인 필요: 원인]"))
        self.assertFalse(metrics.question_inconsistent("질문: 원인이 무엇인가요?\n초안: [확인 필요: 원인]"))
        self.assertFalse(metrics.question_inconsistent("질문: 없음\n초안: 완성본"))


    def test_거절된_제안은_본문_채점에서_뺀다(self):
        trace = [{"tool": "propose_reason_submission", "args": {"content": "전월 대비"}, "result": '{"error": "X"}'},
                 {"tool": "propose_reason_submission", "args": {"content": "직전 승인본 대비"}, "result": '{"pending_id": 1}'}]
        self.assertEqual(metrics.proposal_texts(trace), ["직전 승인본 대비"])


class FakeBeTest(unittest.TestCase):
    def test_가짜_BE는_실제_조회_도구가_읽는_모양으로_답한다(self):
        case = json.loads((CASES / "cases_revise.json").read_text(encoding="utf-8"))[1]
        api = FakeCellSure(case)("eval-dept")
        gaps = tools.get_gaps(api, "5102")
        self.assertEqual(gaps["status"], "PENDING_REVIEW")
        self.assertEqual(gaps["gaps"][0]["delta_rate_percent"], -6.0)
        self.assertEqual(gaps["gaps"][0]["account_code"], "A1000")
        self.assertEqual(tools.get_review_history(api, "5101")[-1]["action"], "REJECT")
        self.assertEqual(tools.list_open_submissions(api)[0]["latest_document_version_id"], "5102")

    def test_매출_갭은_BE처럼_행_의미_키_5칸이고_기간을_제대로_읽는다(self):
        case = {"versions": [{"id": 5201, "status": "PENDING_REVIEW", "gaps": [
            {"id": 1, "account": "A2000", "delta": -1200, "rate": -0.03, "sheet": "매출_세부_IFRS15後",
             "row": "중분류X", "detail": "세부Y"},
            {"id": 2, "account": "A1000", "delta": 500, "rate": 0.02}]}]}
        api = FakeCellSure(case)("eval-dept")
        keys = [g["gap_cell_match_key"].split("|") for g in api.get("/versions/5201/gaps")["gaps"]]
        self.assertEqual([len(k) for k in keys], [7, 6])   # BE GapEngine.matchKey와 같은 칸 수

        revenue, opex = tools.get_gaps(api, "5201")["gaps"]
        self.assertEqual((revenue["period_start"], revenue["period_end"]), ("2026-02-01", "2026-02-28"))
        self.assertEqual((revenue["account_code"], revenue["row_key"]), ("A2000", "중분류X|세부Y"))
        self.assertEqual((opex["period_start"], opex["row_key"]), ("2026-02-01", "R1"))

    def test_사례는_가짜_코드만_쓴다(self):
        for name in ("cases_review.json", "cases_revise.json", "cases_ui.json"):
            text = (CASES / name).read_text(encoding="utf-8")
            accounts = {g["account"] for c in json.loads(text) for v in c["versions"] for g in v["gaps"]}
            self.assertTrue(accounts <= {"A1000", "A2000", "A3000", "A4000"}, accounts)


if __name__ == "__main__":
    unittest.main()
