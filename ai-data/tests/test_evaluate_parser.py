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


OPEX, REV, ANS = "OpEx_세부_IFRS15後", "매출_세부_IFRS15後", "답안지_IFRS15後"


def amount_row(file, sheet, cell, kind="입력", value="100", period="2026-01", vtype="계획"):
    """월별 금액 칸 한 줄(비교 줄 아님)."""
    return {"버전": "v1", "파일": file, "시트": sheet, "셀": cell, "gap_type": "", "칸 종류": kind, "값": value,
            "단위": "천원", "기간": period, "값 유형": vtype, "기대 상태": "", "사례 종류": ""}


def budget_row(file, row, value="62430"):
    """OpEx 예산Code(J) 칸. 이 값이 있는 행만 인식률 분모의 대상 행이다."""
    return amount_row(file, OPEX, f"J{row}", kind="코드", value=value, period="", vtype="")


class RecognitionScopeTest(unittest.TestCase):
    """인식률 분모(D-08, 2026-11-19 AI/Data 확정): 대상 행의 월별 직접 입력 칸. 빈칸·명시적 0 포함."""

    def cells(self, rows):
        return ev.build_truth(rows, PROF).recognition_cells

    def test_월별_입력_칸과_빈칸과_명시적_0을_분모에_넣는다(self):
        rows = [budget_row("A.xlsx", 6),
                amount_row("A.xlsx", OPEX, "N6", "입력", "100"),
                amount_row("A.xlsx", OPEX, "O6", "빈 칸", "0"),
                amount_row("A.xlsx", OPEX, "P6", "입력", "0")]
        self.assertEqual(self.cells(rows), {("A.xlsx", OPEX, c) for c in ("N6", "O6", "P6")})

    def test_수식_코드_텍스트_칸은_분모에_넣지_않는다(self):
        rows = [budget_row("A.xlsx", 6),
                amount_row("A.xlsx", OPEX, "AB6", "수식", "1.5", vtype="실적"),
                amount_row("A.xlsx", OPEX, "N6", "텍스트", "메모"),
                amount_row("A.xlsx", OPEX, "N7", "입력 칸이 아닌 곳", "x")]
        self.assertEqual(self.cells(rows), set())

    def test_답안지_시트_칸은_분모에_넣지_않는다(self):
        self.assertEqual(self.cells([amount_row("A.xlsx", ANS, "AL8", "입력", "5")]), set())

    def test_OpEx_2027년_추정_블록은_뺀다(self):
        rows = [budget_row("A.xlsx", 6),
                amount_row("A.xlsx", OPEX, "BF6", "입력", "10", period="2027-01", vtype="추정"),
                amount_row("A.xlsx", OPEX, "AZ6", "입력", "10", period="2027-01", vtype="계획")]
        self.assertEqual(self.cells(rows), {("A.xlsx", OPEX, "AZ6")})

    def test_매출은_예산코드_없이도_대상이고_2027년_계획도_남긴다(self):
        rows = [amount_row("A.xlsx", REV, "AZ5", "입력", "10", period="2027-01", vtype="계획")]
        self.assertEqual(self.cells(rows), {("A.xlsx", REV, "AZ5")})

    def test_예산코드_없는_OpEx_행의_칸은_분모에서_빼고_미결_칸으로_따로_센다(self):
        rows = [budget_row("A.xlsx", 6),
                amount_row("A.xlsx", OPEX, "N6", "입력", "100"),
                amount_row("A.xlsx", OPEX, "N7", "입력", "200"),                 # 7행은 J 코드가 없다
                budget_row("A.xlsx", 8, value=""),
                amount_row("A.xlsx", OPEX, "N8", "입력", "300")]                 # 8행은 J 코드가 비어 있다
        t = ev.build_truth(rows, PROF)
        self.assertEqual(t.recognition_cells, {("A.xlsx", OPEX, "N6")})
        self.assertEqual(t.recognition_pending_cells, {("A.xlsx", OPEX, "N7"), ("A.xlsx", OPEX, "N8")})

    def test_같은_칸이_비교_줄로_다시_나와도_한_번만_센다(self):
        rows = [budget_row("A.xlsx", 6),
                amount_row("A.xlsx", OPEX, "N6", "입력", "100"),
                cmp_row("A.xlsx", "N6", "30000", "0.1", 시트=OPEX)]
        self.assertEqual(self.cells(rows), {("A.xlsx", OPEX, "N6")})

    def test_같은_셀_주소라도_파일이_다르면_따로_센다(self):
        rows = [budget_row("A.xlsx", 6), budget_row("B.xlsx", 6),
                amount_row("A.xlsx", OPEX, "N6"), amount_row("B.xlsx", OPEX, "N6")]
        self.assertEqual(len(self.cells(rows)), 2)

    def test_대상_행_수를_파일_시트별로_센다(self):
        rows = [amount_row("A.xlsx", REV, f"AS{r}") for r in (5, 6, 7)] + \
               [amount_row("A.xlsx", REV, f"AT{r}") for r in (5, 6, 7)]
        self.assertEqual(ev.scope_row_counts(self.cells(rows)), {("A.xlsx", REV): 3})


class RecognitionRateTest(unittest.TestCase):
    """분자는 BE가 확정한 칸이다. 정답 값과 맞는지는 판독 정확도에서 따로 본다."""

    def setUp(self):
        self.rows = [budget_row("A.xlsx", 6)] + \
                    [amount_row("A.xlsx", OPEX, f"{c}6", "입력", str(i + 1)) for i, c in enumerate("NOPQ")]
        self.t = ev.build_truth(self.rows, PROF)
        self.cell = lambda c: ("A.xlsx", OPEX, f"{c}6")

    def test_완벽한_출력은_인식률_100퍼센트다(self):
        m = ev.evaluate(self.t, ev.perfect_output(self.t))
        self.assertEqual((m["인식률"], m["인식률 분자"], m["인식률 분모"]), (1.0, 4, 4))

    def test_BE가_확정하지_못한_칸만큼_인식률이_내려간다(self):
        s = ev.perfect_output(self.t)
        s.recognized_cells.discard(self.cell("Q"))
        self.assertEqual(ev.evaluate(self.t, s)["인식률"], 0.75)

    def test_분모_밖의_칸을_확정해도_분자에_넣지_않는다(self):
        s = ev.perfect_output(self.t)
        s.recognized_cells.add(("A.xlsx", OPEX, "BF6"))      # 예: OpEx 2027년 추정 칸
        m = ev.evaluate(self.t, s)
        self.assertEqual((m["인식률"], m["인식률 분자"]), (1.0, 4))

    def test_확정했지만_값이_틀리면_인식률은_그대로고_판독_정확도만_내려간다(self):
        s = ev.perfect_output(self.t)
        s.values[self.cell("N")] = "9999"
        m = ev.evaluate(self.t, s)
        self.assertEqual(m["인식률"], 1.0)
        self.assertLess(m["판독 정확도"], 1.0)       # 판독 분모에는 예산코드(J) 칸도 들어 있다

    def test_인식_판정이_없으면_인식률은_없음이다(self):
        s = ev.perfect_output(self.t)
        s.recognized_cells = None
        m = ev.evaluate(self.t, s)
        self.assertIsNone(m["인식률"])
        self.assertEqual(m["인식률 분모"], 4)

    def test_분모가_0이면_인식률은_없음이다(self):
        t = ev.build_truth([], PROF)
        self.assertIsNone(ev.evaluate(t, ev.perfect_output(t))["인식률"])

    def test_차단된_파일의_칸은_분모와_분자에서_뺀다(self):
        rows = self.rows + [budget_row("B.xlsx", 6), amount_row("B.xlsx", OPEX, "N6")]
        t = ev.build_truth(rows, PROF)
        s = ev.perfect_output(t)
        s.blocked_files = {"B.xlsx"}
        m = ev.evaluate(t, s)
        self.assertEqual((m["인식률 분자"], m["인식률 분모"]), (4, 4))

    def test_누락된_시트의_칸은_분모와_분자에서_뺀다(self):
        rows = self.rows + [amount_row("A.xlsx", REV, "AS5")]
        t = ev.build_truth(rows, PROF)
        s = ev.perfect_output(t)
        s.missing_sheets = {("A.xlsx", REV)}
        m = ev.evaluate(t, s)
        self.assertEqual((m["인식률 분자"], m["인식률 분모"]), (4, 4))

    def test_분모_미결_칸_수를_함께_보고한다(self):
        t = ev.build_truth(self.rows + [amount_row("A.xlsx", OPEX, "N9", "입력", "5")], PROF)
        self.assertEqual(ev.evaluate(t, ev.perfect_output(t))["분모 미결 칸"], 1)


class RecognitionMetricTest(unittest.TestCase):
    """결과 파일의 recognition_rate 항목. 분모 기준을 note에 적는다."""

    def test_측정한_인식률은_분자_분모_비율과_분모_기준을_적는다(self):
        m = {"인식률": 0.9, "인식률 분자": 9, "인식률 분모": 10}
        e = ev.recognition_metric("S02_연간60", m, "2026-11-19")
        self.assertEqual((e["metric_name"], e["status"], e["numerator"], e["denominator"], e["ratio"]),
                         ("recognition_rate", "measured", 9, 10, "0.900000"))
        self.assertIn("D-08", e["note"])
        self.assertIsNone(e["mlflow_run_id"])

    def test_인식_판정이_없으면_미측정이고_비율은_비운다(self):
        e = ev.recognition_metric("S02_연간60", {"인식률": None, "인식률 분자": 0, "인식률 분모": 10}, "2026-11-19")
        self.assertEqual((e["status"], e["numerator"], e["ratio"]), ("unmeasured", None, None))

    def test_분모_기준에_27_계획은_정답표에_있는_칸만_센다고_적는다(self):
        # '27 계획 빈 칸은 정의상 대상이지만 S02는 만들지 않았다(SR-M6). 정답표에 없는 칸은 분모에 못 들므로
        # BE 후보 칸 수와의 차이가 이 때문임을 결과 파일에서 알 수 있어야 한다(2026-11-20 결정)
        m = {"인식률": 1.0, "인식률 분자": 1, "인식률 분모": 1}
        e = ev.recognition_metric("S02", m, "2026-11-20")
        self.assertIn("'27 계획", e["note"])
        self.assertIn("정답표에", e["note"])
        self.assertIn("SR-M6", e["note"])

    def test_덧붙인_설명을_분모_기준_뒤에_붙인다(self):
        m = {"인식률": 1.0, "인식률 분자": 1, "인식률 분모": 1}
        e = ev.recognition_metric("S02", m, "2026-11-19", extra_note="BE 수정 반영 전 임시값")
        self.assertTrue(e["note"].endswith("BE 수정 반영 전 임시값"))

    def test_결과_항목에_기본_template_key_ATTACHMENT_1을_넣는다(self):
        m = {"인식률": 1.0, "인식률 분자": 1, "인식률 분모": 1}
        self.assertEqual(ev.recognition_metric("S02", m, "2026-11-20")["template_key"], "ATTACHMENT_1")
        self.assertEqual(ev.recognition_metric("S03", m, "2026-11-20", template_key="ATTACHMENT_2")["template_key"],
                         "ATTACHMENT_2")


class ErrorSetEvaluationTest(unittest.TestCase):
    """E01·E02·E03 오류 변형본 세트의 파일 단위 차단(UPLOAD_BLOCKED)과 위치 탐지 채점."""

    def setUp(self):
        self.manifest = [
            {"파일명": "e3.xlsx", "기대 처리": "차단"},
            {"파일명": "e20.xlsx", "기대 처리": "차단"},
            {"파일명": "e14.xlsx", "기대 처리": "확인 필요"},
            {"파일명": "e4.xlsx", "기대 처리": "알림"},
        ]
        self.truth = [
            {"파일": "e3.xlsx", "시트": OPEX, "셀": "BB11", "기대 상태": "확인 필요 후보", "비고": "기대 처리=차단"},
            {"파일": "e20.xlsx", "시트": REV, "셀": "-", "기대 상태": "확인 필요 후보", "비고": "기대 처리=차단"},
            {"파일": "e14.xlsx", "시트": OPEX, "셀": "AS11", "기대 상태": "확인 필요 후보", "비고": "기대 처리=확인 필요"},
            {"파일": "e4.xlsx", "시트": OPEX, "셀": "BB11", "기대 상태": "확인 필요 후보", "비고": "기대 처리=알림;warning=SCALE_OUTLIER"},
        ]

    def test_차단과_비차단_경고가_모두_맞으면_100퍼센트다(self):
        blocked_files = {"e3.xlsx", "e20.xlsx"}
        detected = {
            ("e3.xlsx", OPEX, "BB11"),
            ("e20.xlsx", REV, ""),     # 시트 누락은 cell이 비거나 "-"
            ("e14.xlsx", OPEX, "AS11"),
            ("e4.xlsx", OPEX, "BB11"),
        }
        m = ev.evaluate_error_set(self.manifest, self.truth, blocked_files, detected)
        self.assertEqual((m["오류 탐지 분자"], m["오류 탐지 분모"], m["오류 탐지율"]), (4, 4, 1.0))
        self.assertEqual((m["파일 차단 분자"], m["파일 차단 분모"], m["파일 차단 적용률"]), (2, 2, 1.0))
        self.assertEqual((m["비차단 오차단 수"], m["비차단 파일 수"]), (0, 2))
        self.assertEqual(m["추가 탐지 수"], 0)

    def test_경고_유형_4튜플과_비고_warning이_일치해야_탐지로_인정한다(self):
        blocked_files = {"e3.xlsx", "e20.xlsx"}
        # e4.xlsx에 다른 경고 코드가 오면 위치가 같아도 미탐
        detected_wrong = {
            ("e3.xlsx", OPEX, "BB11", "VALUE_NOT_NUMERIC"),
            ("e20.xlsx", REV, None, "SHEET_MISSING"),
            ("e14.xlsx", OPEX, "AS11", "SUM_MISMATCH"),
            ("e4.xlsx", OPEX, "BB11", "SUM_MISMATCH"),
        }
        m_wrong = ev.evaluate_error_set(self.manifest, self.truth, blocked_files, detected_wrong)
        self.assertEqual((m_wrong["오류 탐지 분자"], m_wrong["오류 탐지 분모"]), (3, 4))

        detected_right = {
            ("e3.xlsx", OPEX, "BB11", "VALUE_NOT_NUMERIC"),
            ("e20.xlsx", REV, None, "SHEET_MISSING"),
            ("e14.xlsx", OPEX, "AS11", "SUM_MISMATCH"),
            ("e4.xlsx", OPEX, "BB11", "SCALE_OUTLIER"),
        }
        expected_codes = {
            "e3.xlsx": "VALUE_NOT_NUMERIC",
            "e20.xlsx": "SHEET_MISSING",
            "e14.xlsx": "SUM_MISMATCH",
            "e4.xlsx": "SCALE_OUTLIER",
        }
        m_right = ev.evaluate_error_set(
            self.manifest, self.truth, blocked_files, detected_right, expected_codes=expected_codes
        )
        self.assertEqual((m_right["오류 탐지 분자"], m_right["오류 탐지 분모"], m_right["추가 탐지 수"]), (4, 4, 0))

    def test_정답표에_없는_추가_탐지와_셀_None과_매니페스트_단독_파일을_정확히_처리한다(self):
        manifest = self.manifest + [{"파일명": "manifest_only.xlsx", "기대 처리": "확인 필요"}]
        detected = {
            ("e3.xlsx", OPEX, "BB11"),
            ("e20.xlsx", REV, None),
            ("e14.xlsx", OPEX, "AS11"),
            ("e4.xlsx", OPEX, "BB11"),
            ("e14.xlsx", OPEX, "Z99"),  # 정답표에 없는 추가 탐지(오탐)
        }
        m = ev.evaluate_error_set(manifest, self.truth, {"e3.xlsx", "e20.xlsx"}, detected)
        self.assertEqual((m["오류 탐지 분자"], m["오류 탐지 분모"]), (4, 4))
        self.assertEqual(m["추가 탐지 수"], 1)
        self.assertEqual((m["비차단 오차단 수"], m["비차단 파일 수"]), (0, 3))

    def test_허용값_밖의_기대_처리는_ValueError를_낸다(self):
        bad_manifest = [{"파일명": "x.xlsx", "기대 처리": "무시"}]
        with self.assertRaises(ValueError):
            ev.evaluate_error_set(bad_manifest, [], set(), set())

    def test_명시_인자_expected_codes가_정답표_비고_warning보다_우선한다(self):
        manifest = [{"파일명": "e4.xlsx", "기대 처리": "알림"}]
        truth = [{"파일": "e4.xlsx", "시트": OPEX, "셀": "BB11", "기대 상태": "확인 필요 후보",
                  "비고": "기대 처리=알림;warning=SCALE_OUTLIER"}]
        m = ev.evaluate_error_set(
            manifest, truth, set(), {("e4.xlsx", OPEX, "BB11", "SUM_MISMATCH")},
            expected_codes={"e4.xlsx": "SUM_MISMATCH"},
        )
        self.assertEqual((m["오류 탐지 분자"], m["오류 탐지 분모"], m["유형 검증 수"]), (1, 1, 1))

    def test_유형_검증_수는_4튜플_비교_행만_세고_3튜플은_0이다(self):
        manifest = [{"파일명": "e4.xlsx", "기대 처리": "알림"}]
        truth = [{"파일": "e4.xlsx", "시트": OPEX, "셀": "BB11", "기대 상태": "확인 필요 후보",
                  "비고": "기대 처리=알림;warning=SCALE_OUTLIER"}]
        m4 = ev.evaluate_error_set(manifest, truth, set(), {("e4.xlsx", OPEX, "BB11", "SCALE_OUTLIER")})
        m3 = ev.evaluate_error_set(manifest, truth, set(), {("e4.xlsx", OPEX, "BB11")})
        self.assertEqual(m4["유형 검증 수"], 1)
        self.assertEqual(m3["유형 검증 수"], 0)

    def test_길이_3_미만_탐지_튜플은_ValueError를_낸다(self):
        with self.assertRaises(ValueError):
            ev.evaluate_error_set(self.manifest, self.truth, set(), {("e3.xlsx", OPEX)})

    def test_차단_대상인데_적재되면_파일_차단_적용률이_내려간다(self):
        m = ev.evaluate_error_set(self.manifest, self.truth, {"e3.xlsx"}, {("e3.xlsx", OPEX, "BB11")})
        self.assertEqual((m["파일 차단 분자"], m["파일 차단 분모"], m["파일 차단 적용률"]), (1, 2, 0.5))
        self.assertEqual((m["오류 탐지 분자"], m["오류 탐지 분모"]), (1, 4))

    def test_비차단_파일이_차단되면_오차단으로_센다(self):
        m = ev.evaluate_error_set(self.manifest, self.truth, {"e3.xlsx", "e20.xlsx", "e14.xlsx"}, set())
        self.assertEqual((m["비차단 오차단 수"], m["비차단 파일 수"]), (1, 2))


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
