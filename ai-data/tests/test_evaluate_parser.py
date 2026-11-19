"""평가 코드(evaluate_parser) 시험. 엑셀·CSV 파일 없이 임시 JSON과 행 dict만 쓴다."""
import importlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

AI_DATA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AI_DATA))

import evaluate_parser as ev  # noqa: E402

PROF = {"id": "T", "amount": 20_000, "rate": 0.05, "operator": "OR"}


def cmp_row(file, cell, amount, pct, **kw):
    base = {"버전": "v2", "파일": file, "시트": "OpEx", "셀": cell, "gap_type": "PLAN", "변동 금액": amount,
            "변동률": pct, "칸 종류": "입력", "값": "1", "기대 상태": "", "사례 종류": ""}
    return {**base, **kw}


class UnitGuardTest(unittest.TestCase):
    def write(self, unit):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "p.json"
        path.write_text(json.dumps({"profile_id": "T", "amount_unit": unit, "gap_policy_amount_threshold": 20000,
                                    "gap_policy_rate_threshold": 0.05, "gap_policy_threshold_operator": "OR"}),
                        encoding="utf-8")
        return path

    def test_천원이_아닌_단위는_즉시_중단한다(self):
        with self.assertRaisesRegex(ValueError, "KRW"):
            ev.load_profile(self.write("KRW"))

    def test_천원_단위는_읽는다(self):
        self.assertEqual(ev.load_profile(self.write("KRW_THOUSAND"))["amount"], 20000)


class RowIsGapTest(unittest.TestCase):
    def test_임계와_같은_값은_갭이_아니다(self):
        self.assertFalse(ev.row_is_gap(cmp_row("a", "A1", "20000", "0.001"), PROF))
        self.assertFalse(ev.row_is_gap(cmp_row("a", "A1", "100", "0.05"), PROF))

    def test_임계를_초과하면_갭이다(self):
        self.assertTrue(ev.row_is_gap(cmp_row("a", "A1", "20001", "0.001"), PROF))
        self.assertTrue(ev.row_is_gap(cmp_row("a", "A1", "100", "0.0501"), PROF))

    def test_한_기준이_임계와_같아도_다른_기준을_초과하면_OR로_갭이다(self):
        self.assertTrue(ev.row_is_gap(cmp_row("a", "A1", "20000", "0.06"), PROF))

    def test_두_기준_모두_미만이면_갭이_아니다(self):
        self.assertFalse(ev.row_is_gap(cmp_row("a", "A1", "19999", "0.049"), PROF))

    def test_증감률이_없으면_금액만으로_판정한다(self):
        self.assertTrue(ev.row_is_gap(cmp_row("a", "A1", "25000", ""), PROF))
        self.assertFalse(ev.row_is_gap(cmp_row("a", "A1", "100", ""), PROF))

    def test_기준값이_0이면_증감액이_금액_임계를_초과할_때만_갭이다(self):
        self.assertFalse(ev.row_is_gap(cmp_row("a", "A1", "20000", ""), PROF))
        self.assertTrue(ev.row_is_gap(cmp_row("a", "A1", "20001", ""), PROF))
        self.assertTrue(ev.row_is_gap(cmp_row("a", "A1", "-20001", ""), PROF))

    def test_AND여도_증감률이_없으면_금액_기준만으로_판정한다(self):
        prof = {**PROF, "operator": "AND"}
        self.assertTrue(ev.row_is_gap(cmp_row("a", "A1", "30000", ""), prof))
        self.assertFalse(ev.row_is_gap(cmp_row("a", "A1", "100", ""), prof))

    def test_AND면_둘_다_초과해야_갭이다(self):
        prof = {**PROF, "operator": "AND"}
        self.assertFalse(ev.row_is_gap(cmp_row("a", "A1", "30000", "0.01"), prof))
        self.assertTrue(ev.row_is_gap(cmp_row("a", "A1", "30000", "0.06"), prof))

    def test_비교가_없는_줄은_None이다(self):
        self.assertIsNone(ev.row_is_gap(cmp_row("a", "A1", "30000", "0.1", gap_type=""), PROF))


class AggregateBoundaryTest(unittest.TestCase):
    def agg_row(self, acct, amount, pct):
        return {"버전": "v2", "판정 층": "ACCOUNT_ROLLUP", "사업부코드": "B1", "계정명": acct,
                "기간": "2026-08", "변동 금액": amount, "변동률": pct}

    def test_집계_층도_임계와_같은_값은_갭이_아니다(self):
        rows = [self.agg_row("동일", "20000", "0.001"), self.agg_row("초과", "20001", "0.001")]
        m = ev.evaluate_agg(rows, PROF)
        self.assertEqual((m["집계 갭 정답 수"], m["집계 대조군 수"]), (1, 1))

    def test_집계_층도_결합_방식을_따른다(self):
        m = ev.evaluate_agg([self.agg_row("한쪽", "30000", "0.01")], {**PROF, "operator": "AND"})
        self.assertEqual((m["집계 갭 정답 수"], m["집계 대조군 수"]), (0, 1))


class MultiOrgTruthTest(unittest.TestCase):
    """정답표에 조직이 여럿이면 같은 (버전, 시트, 셀)이 파일마다 나온다. 파일별로 따로 세야 한다."""

    def test_같은_셀이라도_파일이_다르면_따로_센다(self):
        rows = [cmp_row("조직A_v2.xlsx", "BB11", "30000", "0.1"),
                cmp_row("조직B_v2.xlsx", "BB11", "100", "0.001"),
                cmp_row("조직C_v2.xlsx", "BB11", "30000", "0.1")]
        t = ev.build_truth(rows, PROF)
        self.assertEqual(len(t.gap_cells), 2)
        self.assertEqual(len(t.control_cells), 1)

    def test_칸_값도_파일마다_따로_보관한다(self):
        rows = [cmp_row("조직A_v2.xlsx", "J6", "", "", gap_type="", 값="111"),
                cmp_row("조직B_v2.xlsx", "J6", "", "", gap_type="", 값="222")]
        t = ev.build_truth(rows, PROF)
        self.assertEqual(sorted(t.values.values()), ["111", "222"])


def cell_row(file, cell, kind, value, unit="천원"):
    return {"버전": "v1", "파일": file, "시트": "OpEx", "셀": cell, "gap_type": "", "칸 종류": kind, "값": value,
            "단위": unit, "기대 상태": "", "사례 종류": ""}


class ConversionMetricTest(unittest.TestCase):
    """변환 정확도: 음수 부호 유지, 빈칸→0(원본값 없음), 단위 변환. 판독과 따로 센다."""

    def setUp(self):
        self.rows = [cell_row("A.xlsx", "J6", "입력", "100"),
                     cell_row("A.xlsx", "J7", "입력", "-50"),
                     cell_row("A.xlsx", "J8", "입력", "-70"),
                     cell_row("A.xlsx", "J9", "빈 칸", "0")]
        self.t = ev.build_truth(self.rows, PROF)

    def perfect(self):
        return ev.perfect_output(self.t)

    def test_정답표에서_음수_빈칸_단위_칸을_따로_모은다(self):
        rows = self.rows + [cell_row("A.xlsx", "J10", "입력", "3", unit="억원")]
        t = ev.build_truth(rows, PROF)
        self.assertEqual(set(t.negative_cells), {("A.xlsx", "OpEx", "J7"), ("A.xlsx", "OpEx", "J8")})
        self.assertEqual(t.blank_cells, {("A.xlsx", "OpEx", "J9")})
        self.assertEqual(set(t.unit_cells), {("A.xlsx", "OpEx", "J10")})

    def test_완벽한_출력은_변환_지표가_모두_100퍼센트다(self):
        m = ev.evaluate(self.t, self.perfect())
        self.assertEqual((m["음수 변환 정확도"], m["음수 분모"]), (1.0, 2))
        self.assertEqual((m["빈칸→0 정확도"], m["빈칸 분모"]), (1.0, 1))

    def test_단위_변환_사례가_없으면_정확도는_없음이다(self):
        m = ev.evaluate(self.t, self.perfect())
        self.assertIsNone(m["단위 변환 정확도"])
        self.assertEqual(m["단위 변환 분모"], 0)

    def test_부호가_바뀐_음수는_틀린_것으로_센다(self):
        s = self.perfect()
        s.values[("A.xlsx", "OpEx", "J7")] = "50"
        m = ev.evaluate(self.t, s)
        self.assertEqual(m["음수 변환 정확도"], 0.5)

    def test_빈칸이_원래_입력된_0과_구별되지_않으면_틀린_것이다(self):
        s = self.perfect()
        s.raw_values[("A.xlsx", "OpEx", "J9")] = "0"
        m = ev.evaluate(self.t, s)
        self.assertEqual(m["빈칸→0 정확도"], 0.0)

    def test_숫자_표기가_달라도_값이_같으면_맞다(self):
        s = self.perfect()
        s.values[("A.xlsx", "OpEx", "J7")] = "-50.0"
        self.assertEqual(ev.evaluate(self.t, s)["음수 변환 정확도"], 1.0)


class PathTest(unittest.TestCase):
    def tearDown(self):
        importlib.reload(ev)

    def test_임계_파일은_스크립트_옆에서_읽고_정답표_폴더만_환경변수를_따른다(self):
        with mock.patch.dict(os.environ, {"CELLSURE_DATA_DIR": "/tmp/somewhere"}):
            importlib.reload(ev)
            self.assertEqual(ev.PROFILE_PATH, AI_DATA / "threshold_profile.json")
            self.assertEqual(ev.OUT_DIR, Path("/tmp/somewhere") / "out")

    def test_저장소의_임계_파일을_읽는다(self):
        prof = ev.load_profile(AI_DATA / "threshold_profile.json")
        self.assertEqual((prof["id"], prof["amount"], prof["rate"], prof["operator"]), ("SYN-01", 20000, 0.05, "OR"))


if __name__ == "__main__":
    unittest.main()
