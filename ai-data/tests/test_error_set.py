"""오류 변형본 세트 E01 계산 시험 (규칙 문서 4.9 SR-M14, 오류 정의서 §8). 엑셀·CSV 없이 dict만 쓴다."""
import sys
import unittest
from pathlib import Path

AI_DATA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AI_DATA))

import error_set as es  # noqa: E402
import generate_synthetic_opex as gen  # noqa: E402
import monthly_set as ms  # noqa: E402

PLAN = {"err_hq": "HQ999"}
LINES = {"opex": [dict(role=r, base=b, size=s) for r, b, s in gen.OPEX_LINES], "rev": ms.revenue_specs()}


def plan_value(sheet, i, blk, m):
    return gen.plan_value(LINES[sheet][i], blk, m)


CHAIN = ms.build_chain(ms.base_values(LINES, plan_value, gen.SPECIAL), LINES, plan_value, gen.PROFILE)
BASE = CHAIN[es.TARGET_MONTH - 1]["vals"]


def diff(a, b):
    return {(sheet, i, blk, m) for sheet in ("opex", "rev") for i in range(len(a[sheet]))
            for blk in ms.BLOCKS for m in ms.MONTHS if a[sheet][i][blk][m] != b[sheet][i][blk][m]}


class NamingTest(unittest.TestCase):
    def test_파일_이름과_시나리오_ID(self):
        self.assertEqual(es.file_name("E24"), "합성_첨부1_조직A_2026-09_E24.xlsx")
        self.assertEqual(es.scenario_id("F1"), "E01-F1")
        self.assertEqual(es.prev_file_name(), "합성_첨부1_조직A_2026-08.xlsx")

    def test_기대_처리는_오류_정의서_구분을_따른다(self):
        self.assertEqual(es.EXPECTED, {"E24": "차단", "E25": "차단", "F1": "확인 필요"})
        self.assertEqual(es.CASES, ("E24", "E25", "F1"))


class ApplyCaseTest(unittest.TestCase):
    def test_변형본마다_오류_한_유형만_넣는다(self):
        for code in es.CASES:
            v = es.apply_case(code, BASE, PLAN)
            marks = [v["p_cell"], v["team_override"], v["fixed"]]
            self.assertEqual(sum(m is not None for m in marks), 1, code)

    def test_P열_입력과_팀코드_오입력은_값을_바꾸지_않는다(self):
        for code in ("E24", "E25"):
            self.assertEqual(diff(BASE, es.apply_case(code, BASE, PLAN)["vals"]), set(), code)

    def test_P열_입력은_OpEx_P열_한_줄이다(self):
        row, text = es.apply_case("E24", BASE, PLAN)["p_cell"]
        self.assertEqual(row, 6 + gen.ERR_P_LINE)
        self.assertTrue(text)

    def test_팀코드_오입력은_실본부코드를_넣는다(self):
        self.assertEqual(es.apply_case("E25", BASE, PLAN)["team_override"], (gen.ERR_TEAM_LINE, "HQ999"))

    def test_확정값_변동은_25_마감_실적_한_칸만_바꾼다(self):
        v = es.apply_case("F1", BASE, PLAN)
        sheet, i, blk, m, _ = gen.FIXED_CHANGE
        self.assertEqual(diff(BASE, v["vals"]), {(sheet, i, blk, m)})
        fx = v["fixed"]
        self.assertEqual((fx["old"], fx["new"]), (BASE[sheet][i][blk][m], v["vals"][sheet][i][blk][m]))
        self.assertNotEqual(fx["old"], fx["new"])
        self.assertTrue(fx["old"])

    def test_기반_값은_바뀌지_않는다(self):
        before = {s: [{b: dict(m) for b, m in ln.items()} for ln in BASE[s]] for s in BASE}
        for code in es.CASES:
            es.apply_case(code, BASE, PLAN)
        self.assertEqual(diff(before, BASE), set())

    def test_오류를_넣는_줄은_집계_시험_줄이_아니다_또는_값에_영향이_없다(self):
        self.assertEqual(LINES["opex"][gen.ERR_TEAM_LINE]["role"], "SOLO")
        self.assertEqual(LINES["opex"][gen.FIXED_CHANGE[1]]["role"], "SOLO")


if __name__ == "__main__":
    unittest.main()
