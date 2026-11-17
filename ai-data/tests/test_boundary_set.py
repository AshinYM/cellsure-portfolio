"""임계 경계 사례 세트 G01 계산 시험 (규칙 문서 4.9 SR-M22). 엑셀·CSV 없이 dict만 쓴다."""
import sys
import unittest
from fractions import Fraction
from pathlib import Path

AI_DATA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AI_DATA))

import boundary_set as bs  # noqa: E402
import generate_synthetic_opex as gen  # noqa: E402
import monthly_set as ms  # noqa: E402

PROFILE = gen.PROFILE
AMOUNT = PROFILE["amount"]
PCT = Fraction(str(PROFILE["pct"]))


def make_lines():
    opex = [dict(role=r, base=b, size=s) for r, b, s in gen.OPEX_LINES]
    return {"opex": opex, "rev": ms.revenue_specs()}


LINES = make_lines()


def plan_value(sheet, i, blk, m):
    return gen.plan_value(LINES[sheet][i], blk, m)


CHAIN = ms.build_chain(ms.base_values(LINES, plan_value, gen.SPECIAL), LINES, plan_value, PROFILE)
G01 = bs.build(CHAIN, LINES, plan_value, PROFILE)
BY_CASE = {c["case"]: c for c in G01["changes"]}


def frac(change):
    return Fraction(change["new"] - change["prev"], abs(change["prev"]))


class TargetTest(unittest.TestCase):
    def test_대상은_조직A_9월_파일이고_비교_기준은_8월이다(self):
        self.assertEqual((bs.TARGET_ORG, bs.TARGET_MONTH), ("조직A", 9))
        self.assertEqual(bs.file_name(), "합성_첨부1_조직A_2026-09_G01.xlsx")
        self.assertEqual(bs.prev_file_name(), "합성_첨부1_조직A_2026-08.xlsx")

    def test_세트와_시나리오_ID(self):
        self.assertEqual(bs.SET_ID, "G01")
        self.assertEqual(bs.scenario_id(), "G01-BOUNDARY")


class CandidatesTest(unittest.TestCase):
    def test_후보는_계획_8월_9월_값이_같은_줄이다(self):
        cands = bs.candidates(CHAIN, LINES, plan_value)
        self.assertTrue(cands)
        for sheet, i, base in cands:
            self.assertEqual(plan_value(sheet, i, "26P", 9), base)
            self.assertEqual(CHAIN[7]["vals"][sheet][i]["26AE"][9], base)
            self.assertEqual(CHAIN[8]["vals"][sheet][i]["26AE"][9], base)

    def test_후보는_OpEx_다음_매출_줄_번호_오름차순이다(self):
        cands = bs.candidates(CHAIN, LINES, plan_value)
        order = [(0 if s == "opex" else 1, i) for s, i, _ in cands]
        self.assertEqual(order, sorted(order))


class SixCellsTest(unittest.TestCase):
    def test_경계_칸_6개를_서로_다른_줄에_둔다(self):
        self.assertEqual(set(BY_CASE), set(bs.CASES))
        lines = {(c["sheet"], c["i"]) for c in G01["changes"]}
        self.assertEqual(len(lines), 6)

    def test_금액_칸은_변동이_19999_20000_20001천원이다(self):
        got = [BY_CASE[("amount", w)]["new"] - BY_CASE[("amount", w)]["prev"] for w in ("below", "equal", "above")]
        self.assertEqual(got, [AMOUNT - 1, AMOUNT, AMOUNT + 1])

    def test_금액_칸은_증감률이_임계_미만이다(self):
        for w in ("below", "equal", "above"):
            self.assertLess(abs(frac(BY_CASE[("amount", w)])), PCT)

    def test_증감률_칸은_변동_금액이_임계_미만이다(self):
        for w in ("below", "equal", "above"):
            c = BY_CASE[("rate", w)]
            self.assertLess(abs(c["new"] - c["prev"]), AMOUNT)

    def test_증감률_칸은_5퍼센트_미만_동일_초과다(self):
        self.assertLess(frac(BY_CASE[("rate", "below")]), PCT)
        self.assertEqual(frac(BY_CASE[("rate", "equal")]), PCT)
        self.assertGreater(frac(BY_CASE[("rate", "above")]), PCT)

    def test_판정은_미만_동일이_정상이고_초과가_갭이다(self):
        for (kind, w), c in BY_CASE.items():
            gap = ms.judge(c["prev"], c["new"], PROFILE)[2]
            self.assertEqual(gap, w == "above", (kind, w))
            plan = plan_value(c["sheet"], c["i"], "26P", 9)
            self.assertEqual(ms.judge(plan, c["new"], PROFILE)[2], w == "above", (kind, w, "계획 대비"))

    def test_계획_대비와_직전_달_대비의_변동이_같다(self):
        for c in G01["changes"]:
            self.assertEqual(plan_value(c["sheet"], c["i"], "26P", 9), c["prev"])

    def test_한_줄의_월_값은_서로_다르다_SR_V8(self):
        for sheet in ("opex", "rev"):
            for ln in G01["vals"][sheet]:
                for mv in ln.values():
                    self.assertEqual(len(set(v for v in mv.values() if v is not None)), len([v for v in mv.values() if v is not None]))


class DeclaredTest(unittest.TestCase):
    def test_9월_파일과_달라진_칸은_선언한_6칸뿐이다(self):
        base = CHAIN[8]["vals"]
        diff = {(sheet, i, blk, m) for sheet in ("opex", "rev") for i in range(len(base[sheet]))
                for blk in ms.BLOCKS for m in ms.MONTHS
                if base[sheet][i][blk][m] != G01["vals"][sheet][i][blk][m]}
        declared = {(c["sheet"], c["i"], "26AE", 9) for c in G01["changes"]}
        self.assertEqual(diff, declared)

    def test_선택은_매번_같다_난수_없음(self):
        again = bs.build(CHAIN, LINES, plan_value, PROFILE)
        self.assertEqual(again["changes"], G01["changes"])


if __name__ == "__main__":
    unittest.main()
