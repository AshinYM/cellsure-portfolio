"""월별 연간 세트(S02) 12개월 체인 시험 (규칙 문서 4.9 SR-M16·M17). 엑셀·CSV 없이 dict만 쓴다."""
import sys
import unittest
from copy import deepcopy
from pathlib import Path

AI_DATA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AI_DATA))

import generate_synthetic_opex as gen  # noqa: E402
import monthly_set as ms  # noqa: E402

PROFILE = gen.PROFILE


def make_lines():
    opex = [dict(role=r, base=b, size=s) for r, b, s in gen.OPEX_LINES]
    return {"opex": opex, "rev": ms.revenue_specs()}


LINES = make_lines()


def plan_value(sheet, i, blk, m):
    return gen.plan_value(LINES[sheet][i], blk, m)


def build():
    vals1 = ms.base_values(LINES, plan_value, gen.SPECIAL)
    return ms.build_chain(vals1, LINES, plan_value, PROFILE)


CHAIN = build()


class NamingTest(unittest.TestCase):
    def test_파일_이름은_조직과_월로_정한다(self):
        self.assertEqual(ms.file_name("조직C", 3), "합성_첨부1_조직C_2026-03.xlsx")
        self.assertEqual(ms.base_month(12), "2026-12")

    def test_시나리오_ID는_1월만_BASE다(self):
        self.assertEqual(ms.scenario_id(1), "S02-BASE")
        self.assertEqual(ms.scenario_id(2), "S02-MONTH")

    def test_매출은_35줄이고_기준액은_규칙_범위_안이다(self):
        specs = ms.revenue_specs()
        self.assertEqual(len(specs), 35)
        self.assertTrue(all(10_000 <= s["base"] <= 500_000 for s in specs))


class BaseValuesTest(unittest.TestCase):
    def test_1월_파일에는_27_블록이_없다(self):
        for sheet in ("opex", "rev"):
            for ln in CHAIN[0]["vals"][sheet]:
                self.assertEqual(set(ln), {"25A", "26P", "26AE"})

    def test_한_줄의_월_값은_서로_다르다_SR_V8(self):
        for step in CHAIN:
            for sheet in ("opex", "rev"):
                for ln in step["vals"][sheet]:
                    for mv in ln.values():
                        nn = [v for v in mv.values() if v is not None]
                        self.assertEqual(len(set(nn)), len(nn))

    def test_1월_파일의_줄_단위_편차는_임계_미만이다(self):
        for sheet in ("opex", "rev"):
            for i, ln in enumerate(LINES[sheet]):
                for m in ms.MONTHS:
                    _, _, gap, _ = ms.judge(plan_value(sheet, i, "26P", m), CHAIN[0]["vals"][sheet][i]["26AE"][m], PROFILE)
                    self.assertFalse(gap, (sheet, i, m))

    def test_특수_칸이_25_실적에_있다(self):
        flat = [v for ln in CHAIN[0]["vals"]["opex"] for v in ln["25A"].values()]
        self.assertGreaterEqual(sum(1 for v in flat if v is not None and v < 0), 2)
        self.assertIn(0, flat)
        self.assertIn(None, flat)


class ChainTest(unittest.TestCase):
    def test_12개_파일이고_1월은_변경이_없다(self):
        self.assertEqual([s["month"] for s in CHAIN], list(range(1, 13)))
        self.assertEqual(CHAIN[0]["changes"], [])

    def test_같은_입력이면_같은_결과다(self):
        again = build()
        self.assertEqual([s["vals"] for s in again], [s["vals"] for s in CHAIN])
        self.assertEqual([s["changes"] for s in again], [s["changes"] for s in CHAIN])

    def test_달라진_칸은_선언한_변경과_같다_SR_V34(self):
        for prev, cur in zip(CHAIN, CHAIN[1:]):
            diff = set()
            for sheet in ("opex", "rev"):
                for i in range(len(LINES[sheet])):
                    for blk in ms.BLOCKS:
                        for m in ms.MONTHS:
                            if prev["vals"][sheet][i][blk][m] != cur["vals"][sheet][i][blk][m]:
                                diff.add((sheet, i, blk, m))
            declared = {(c["sheet"], c["i"], "26AE", c["month"]) for c in cur["changes"]}
            self.assertEqual(diff, declared, cur["month"])

    def test_모든_회신에서_마감_실적과_계획은_직전_파일과_같다(self):
        for prev, cur in zip(CHAIN, CHAIN[1:]):
            for sheet in LINES:
                for i, (old, new) in enumerate(zip(prev["vals"][sheet], cur["vals"][sheet])):
                    self.assertEqual(new["25A"], old["25A"], (cur["month"], sheet, i))
                    self.assertEqual(new["26P"], old["26P"], (cur["month"], sheet, i))
                    for month in range(1, cur["month"]):
                        self.assertEqual(new["26AE"][month], old["26AE"][month], (cur["month"], sheet, i, month))

    def test_마감_실적을_바꾸면_변경_목록에_있어도_거부한다(self):
        prev, cur = CHAIN[7], deepcopy(CHAIN[8])
        for month in (3, 6, 7, 8):
            with self.subTest(month=month):
                bad = deepcopy(cur)
                old = prev["vals"]["rev"][0]["26AE"][month]
                new = old + 30_000
                bad["vals"]["rev"][0]["26AE"][month] = new
                bad["changes"].append(dict(sheet="rev", i=0, month=month, kind="gap", prev=old, new=new))

                with self.assertRaisesRegex(ValueError, "마감 실적"):
                    ms.check_declared([prev, bad])

    def test_한_칸은_한_번만_바뀐다(self):
        seen = set()
        for step in CHAIN:
            for c in step["changes"]:
                key = (c["sheet"], c["i"], c["month"])
                self.assertNotIn(key, seen)
                seen.add(key)

    def test_파일마다_갭_후보_6칸_증가_3_감소_3_대조군_2칸이다_SR_M16(self):
        for step in CHAIN[1:]:
            gaps = [c for c in step["changes"] if c["kind"] == "gap"]
            ctrls = [c for c in step["changes"] if c["kind"] == "control"]
            self.assertEqual((len(gaps), len(ctrls)), (6, 2), step["month"])
            self.assertEqual(sum(1 for c in gaps if c["frac"] > 0), 3)
            self.assertEqual(sum(1 for c in ctrls if c["frac"] > 0), 1)

    def test_갭_후보는_직전_파일_대비_갭이고_대조군은_계획과_직전_모두_갭이_아니다(self):
        for step in CHAIN[1:]:
            for c in step["changes"]:
                if c["kind"] == "gap":
                    self.assertTrue(ms.judge(c["prev"], c["new"], PROFILE)[2], c)
                elif c["kind"] == "control":
                    pl = plan_value(c["sheet"], c["i"], "26P", c["month"])
                    self.assertFalse(ms.judge(c["prev"], c["new"], PROFILE)[2], c)
                    self.assertFalse(ms.judge(pl, c["new"], PROFILE)[2], c)

    def test_임계_바로_위는_두_기준의_1_2에서_1_5배다(self):
        n = 0
        for step in CHAIN[1:]:
            for c in step["changes"]:
                if c["size"] == "임계 바로 위":
                    d, pct, _, _ = ms.judge(c["prev"], c["new"], PROFILE)
                    self.assertTrue(1.2 <= abs(d) / PROFILE["amount"] <= 1.5, c)
                    self.assertTrue(1.2 <= abs(pct) / PROFILE["pct"] <= 1.5, c)
                    n += 1
        self.assertEqual(n, 2 * 11)

    def test_새_실적_월_후보는_k월_칸이고_추정_후보는_k월_뒤_칸이다(self):
        for step in CHAIN[1:]:
            k = step["month"]
            act = [c for c in step["changes"] if c["kind"] in ("gap", "control") and c["month"] == k]
            self.assertGreaterEqual(len(act), 2, k)
            if k < 12:
                est = [c for c in step["changes"] if c["kind"] in ("gap", "control") and c["month"] > k]
                self.assertEqual(len(est), 6, k)

    def test_12월_파일은_추정_월이_없어_모든_후보가_12월_칸이다(self):
        month12 = CHAIN[11]
        self.assertTrue(all(c["month"] == 12 for c in month12["changes"]))

    def test_11월_파일의_추정_후보는_모두_12월_칸이다(self):
        est = [c for c in CHAIN[10]["changes"] if c["kind"] in ("gap", "control") and c["month"] > 11]
        self.assertTrue(est and all(c["month"] == 12 for c in est))

    def test_한_파일_안에서_같은_줄을_두_번_바꾸지_않는다(self):
        for step in CHAIN[1:]:
            lines = [(c["sheet"], c["i"]) for c in step["changes"] if c["kind"] != "agg"]
            self.assertEqual(len(lines), len(set(lines)), step["month"])


class AggregateTest(unittest.TestCase):
    def test_집계_시험은_2월부터_새_실적_월에_둔다(self):
        self.assertFalse([c for c in CHAIN[0]["changes"] if c["kind"] == "agg"])
        for step in CHAIN[1:]:
            agg = [c for c in step["changes"] if c["kind"] == "agg"]
            self.assertEqual(len(agg), 5, step["month"])
            self.assertTrue(all(c["month"] == step["month"] for c in agg))

    def test_집계_시험_줄은_줄_단위로_갭이_아니다(self):
        for step in CHAIN[1:]:
            for c in step["changes"]:
                if c["kind"] == "agg":
                    pl = plan_value("opex", c["i"], "26P", c["month"])
                    self.assertFalse(ms.judge(c["prev"], c["new"], PROFILE)[2])
                    self.assertFalse(ms.judge(pl, c["new"], PROFILE)[2])

    def test_집계_갭_줄_합은_갭이고_대조군_합은_갭이_아니다(self):
        for step in CHAIN[1:]:
            k = step["month"]
            vals = step["vals"]["opex"]
            gap_plan = sum(plan_value("opex", i, "26P", k) for i in (0, 1, 2))
            gap_act = sum(vals[i]["26AE"][k] for i in (0, 1, 2))
            ctl_plan = sum(plan_value("opex", i, "26P", k) for i in (3, 4))
            ctl_act = sum(vals[i]["26AE"][k] for i in (3, 4))
            self.assertTrue(ms.judge(gap_plan, gap_act, PROFILE)[2], k)
            self.assertFalse(ms.judge(ctl_plan, ctl_act, PROFILE)[2], k)


class GapTruthTest(unittest.TestCase):
    def truth(self, k):
        controls = {(c["sheet"], c["i"], c["month"]) for s in CHAIN[:k] for c in s["changes"] if c["kind"] == "control"}
        prev = CHAIN[k - 2] if k > 1 else None
        return ms.gap_truth(CHAIN[k - 1], prev, controls, LINES, plan_value, PROFILE)

    def test_1월_파일에는_줄_단위_갭_행이_없다(self):
        self.assertEqual(self.truth(1), [])

    def test_2월_파일은_네_유형이_모두_있다(self):
        types = {(r["gap_type"], r["compare"]) for r in self.truth(2) if r["gap"]}
        self.assertEqual(types, {("ACT_EST", ""), ("EST_EST", ""), ("PLAN", "ACT"), ("PLAN", "EST")})

    def test_12월_파일은_추정_월이_없어_추정_유형이_없다_SR_M16(self):
        types = {(r["gap_type"], r["compare"]) for r in self.truth(12) if r["gap"] and r["m"] == 12 and r["pair"] == "prev"}
        self.assertEqual(types, {("ACT_EST", "")})
        self.assertFalse([r for r in self.truth(12) if r["compare"] == "EST"])

    def test_이전_달의_계획_대비_갭은_값이_그대로면_이후_파일에도_행이_있다_GD_22(self):
        first = {(r["sheet"], r["i"], r["m"]) for r in self.truth(2) if r["gap"] and r["pair"] == "plan"}
        later = {(r["sheet"], r["i"], r["m"]) for r in self.truth(5) if r["gap"] and r["pair"] == "plan"}
        self.assertTrue(first and first <= later)

    def test_승인본_대비_행은_그_달에_바뀐_칸만_있다(self):
        step = CHAIN[3]
        declared = {(c["sheet"], c["i"], c["month"]) for c in step["changes"] if c["kind"] != "agg"}
        prev_rows = {(r["sheet"], r["i"], r["m"]) for r in self.truth(4) if r["pair"] == "prev"}
        self.assertEqual(prev_rows, declared)

    def test_승인본_대비는_새로_확정되는_월과_이후_추정_월을_구분한다(self):
        for k in range(2, 13):
            rows = [r for r in self.truth(k) if r["pair"] == "prev"]
            act = [r["m"] for r in rows if r["gap_type"] == "ACT_EST"]
            est = [r["m"] for r in rows if r["gap_type"] == "EST_EST"]
            self.assertEqual(set(act), {k})
            self.assertEqual(len(est), 6 if k < 12 else 0)
            self.assertTrue(all(month > k for month in est))

    def test_이미_마감된_실적은_계획_대비_행에만_나온다(self):
        prev, cur = CHAIN[7], deepcopy(CHAIN[8])
        cur["vals"]["rev"][0]["26AE"][8] += 100_000

        truth = ms.gap_truth(cur, prev, set(), LINES, plan_value, PROFILE)

        rows = [r for r in truth if (r["sheet"], r["i"], r["m"]) == ("rev", 0, 8)]
        self.assertEqual([(r["pair"], r["gap_type"], r["compare"]) for r in rows], [("plan", "PLAN", "ACT")])

    def test_대조군_행은_갭이_아니다(self):
        for k in (2, 7, 12):
            for r in self.truth(k):
                if r["control"]:
                    self.assertFalse(r["gap"], (k, r))


if __name__ == "__main__":
    unittest.main()
