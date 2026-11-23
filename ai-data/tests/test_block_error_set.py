"""차단·오류 변형본 세트 E02 계산 시험 (오류 정의서 §9, 11/20 AI/Data 결정). 엑셀·CSV 없이 dict만 쓴다."""
import sys
import unittest
from pathlib import Path

AI_DATA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AI_DATA))

import block_error_set as bes  # noqa: E402
import generate_synthetic_opex as gen  # noqa: E402
import monthly_set as ms  # noqa: E402

PLAN = {
    "lines": [
        {"team": f"T0{i}", "budget": f"1000{i}", "task": f"P000{i}"}
        for i in range(len(gen.OPEX_LINES))
    ]
}
LINES = {"opex": [dict(role=r, base=b, size=s) for r, b, s in gen.OPEX_LINES], "rev": ms.revenue_specs()}


def plan_value(sheet, i, blk, m):
    return gen.plan_value(LINES[sheet][i], blk, m)


CHAIN = ms.build_chain(ms.base_values(LINES, plan_value, gen.SPECIAL), LINES, plan_value, gen.PROFILE)
BASE = CHAIN[bes.TARGET_MONTH - 1]["vals"]


class NamingAndSpecTest(unittest.TestCase):
    def test_파일_이름과_시나리오_ID(self):
        self.assertEqual(bes.file_name("E3"), "합성_첨부1_조직A_2026-09_E3.xlsx")
        self.assertEqual(bes.file_name("VALUE_UNDECIDED"), "합성_첨부1_조직A_2026-09_VALUE_UNDECIDED.xlsx")
        self.assertEqual(bes.scenario_id("E11"), "E02-E11")
        self.assertEqual(bes.prev_file_name(), "합성_첨부1_조직A_2026-08.xlsx")

    def test_범위는_차단_5종과_비차단_E14_E11_총_7종이다(self):
        self.assertEqual(bes.CASES, ("E3", "E6", "E14", "E20", "VALUE_UNDECIDED", "CODE_NA", "E11"))
        self.assertEqual(len(bes.CASES), 7)
        self.assertNotIn("E9", bes.CASES)

    def test_기대_처리는_오류_정의서_9장과_11월20일_합의를_따른다(self):
        for code in ("E3", "E6", "E20", "VALUE_UNDECIDED", "CODE_NA"):
            self.assertEqual(bes.EXPECTED[code], "차단", code)
        for code in ("E14", "E11"):
            self.assertEqual(bes.EXPECTED[code], "확인 필요", code)


class MutationSpecTest(unittest.TestCase):
    def test_모든_유형이_단일_오류_명세를_반환한다(self):
        for code in bes.CASES:
            spec = bes.mutation_spec(code, BASE, PLAN)
            self.assertEqual(spec["code"], code)
            self.assertIn(spec["kind"], ("cell_override", "delete_sheet", "duplicate_key"))
            self.assertTrue(spec["sheet"])

    def test_E3과_VALUE_UNDECIDED는_월별_숫자_칸에_문자열을_넣는다(self):
        e3 = bes.mutation_spec("E3", BASE, PLAN)
        self.assertEqual(e3["kind"], "cell_override")
        self.assertEqual(e3["cell"], "BB11")
        self.assertIsInstance(e3["new_value"], str)

        vu = bes.mutation_spec("VALUE_UNDECIDED", BASE, PLAN)
        self.assertEqual(vu["kind"], "cell_override")
        self.assertEqual(vu["cell"], "BB11")
        self.assertEqual(vu["new_value"], "TBD")

    def test_E6은_예산코드_J열에_미등록_코드를_넣는다(self):
        e6 = bes.mutation_spec("E6", BASE, PLAN)
        self.assertEqual(e6["cell"], "J11")
        self.assertEqual(e6["new_value"], bes.UNKNOWN_BUDGET_CODE)

    def test_E14는_연간_합계_수식_칸을_상수로_덮어쓴다(self):
        e14 = bes.mutation_spec("E14", BASE, PLAN)
        self.assertEqual(e14["cell"], "AS11")
        self.assertIsInstance(e14["new_value"], int)

    def test_E20은_필수_매출_시트를_삭제한다(self):
        e20 = bes.mutation_spec("E20", BASE, PLAN)
        self.assertEqual(e20["kind"], "delete_sheet")
        self.assertEqual(e20["sheet"], gen.SH_REV)

    def test_CODE_NA는_실행과제코드_H열만_미등록_코드로_바꾼다(self):
        na = bes.mutation_spec("CODE_NA", BASE, PLAN)
        self.assertEqual(na["cell"], "H11")
        self.assertEqual(na["new_value"], bes.UNKNOWN_TASK_CODE)

    def test_E11은_SOLO_두_줄의_확정_줄_키를_겹치게_한다(self):
        e11 = bes.mutation_spec("E11", BASE, PLAN)
        self.assertEqual(e11["kind"], "duplicate_key")
        self.assertEqual(e11["source_row"], 11)
        self.assertEqual(e11["target_row"], 12)
        self.assertEqual(LINES["opex"][bes.TARGET_LINE]["role"], "SOLO")
        self.assertEqual(LINES["opex"][bes.DUP_TARGET_LINE]["role"], "SOLO")

    def test_알_수_없는_코드는_예외를_낸다(self):
        with self.assertRaises(ValueError):
            bes.mutation_spec("E9", BASE, PLAN)


if __name__ == "__main__":
    unittest.main()
