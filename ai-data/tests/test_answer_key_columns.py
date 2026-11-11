"""정답표 새 열 시험: 갭 종류 두 축(ERD 표기)과 원 단위 정규값. 엑셀·CSV 없이 행(dict)만 쓴다."""
import sys
import unittest
from pathlib import Path

AI_DATA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AI_DATA))

import answer_key_columns as akc  # noqa: E402
import generate_synthetic_opex as gen  # noqa: E402

OLD_CSV_COLS = ["버전", "파일", "시트", "셀", "사업부코드", "팀코드", "예산코드", "계정", "기간", "값 유형", "칸 종류",
                "값", "단위", "억원 환산", "기대 상태", "사례 종류", "비교 기준 값", "변동 금액", "변동률",
                "gap_type", "compare_value_type", "프로파일 ID", "대조군 구분", "수기 검수", "비고"]
OLD_AGG_COLS = ["버전", "시트", "판정 층", "사업부코드", "계정명", "기간", "값 유형", "계획 합계(천원)",
                "해당 값 합계(천원)", "변동 금액", "변동률", "구성 셀", "프로파일 ID", "역할", "갭 여부", "비고"]


def row(**kw):
    base = {c: "" for c in OLD_CSV_COLS}
    base.update(kw)
    return base


class GapAxesTest(unittest.TestCase):
    def test_네_조합이_비교_기준과_값_유형_두_축으로_바뀐다(self):
        cases = {
            ("PLAN", "EST"): ("PLAN_VS_CURRENT", "PLAN", "ESTIMATE"),
            ("PLAN", "ACT"): ("PLAN_VS_CURRENT", "PLAN", "ACTUAL"),
            ("ACT_EST", ""): ("PREVIOUS_VS_CURRENT", "ESTIMATE", "ACTUAL"),
            ("EST_EST", ""): ("PREVIOUS_VS_CURRENT", "ESTIMATE", "ESTIMATE"),
        }
        for (gtype, cvt), expected in cases.items():
            with self.subTest(gtype=gtype, cvt=cvt):
                self.assertEqual(akc.gap_axes(gtype, cvt), expected)

    def test_갭_행이_아니면_빈_값이다(self):
        self.assertEqual(akc.gap_axes("", ""), ("", "", ""))

    def test_모르는_조합이면_알린다(self):
        with self.assertRaises(ValueError):
            akc.gap_axes("PLAN", "")


class FinishRowTest(unittest.TestCase):
    def test_천원_값은_원으로_환산해_배수와_함께_적는다(self):
        out = akc.finish_row(row(값=1234, 단위="천원"))
        self.assertEqual((out["단위 배수"], out["정규값(원)"]), (1000, 1_234_000))

    def test_비교_기준_값과_변동_금액도_원으로_환산한다(self):
        out = akc.finish_row(row(값=1100, 단위="천원", **{"비교 기준 값": 1000, "변동 금액": 100}))
        self.assertEqual((out["비교 기준 정규값(원)"], out["변동 금액(원)"]), (1_000_000, 100_000))

    def test_음수_값도_환산한다(self):
        self.assertEqual(akc.finish_row(row(값=-5, 단위="천원"))["정규값(원)"], -5000)

    def test_빈_값은_빈칸으로_두고_단위_배수만_적는다(self):
        out = akc.finish_row(row(값="", 단위="천원"))
        self.assertEqual((out["단위 배수"], out["정규값(원)"], out["변동 금액(원)"]), (1000, "", ""))

    def test_단위가_없는_텍스트_코드_칸은_환산하지_않는다(self):
        out = akc.finish_row(row(값="BB11", 단위=""))
        self.assertEqual((out["단위 배수"], out["정규값(원)"]), ("", ""))

    def test_억원_칸은_이미_적힌_정확한_원_값을_보존한다(self):
        out = akc.finish_row(row(값=0.012346, 단위="억원", **{"정규값(원)": 1_234_567}))
        self.assertEqual((out["단위 배수"], out["정규값(원)"]), (100_000_000, 1_234_567))

    def test_억원_칸에_원_값이_없으면_값에서_계산한다(self):
        self.assertEqual(akc.finish_row(row(값=0.5, 단위="억원"))["정규값(원)"], 50_000_000)

    def test_갭_행에는_두_축_열이_붙는다(self):
        out = akc.finish_row(row(gap_type="ACT_EST"))
        self.assertEqual((out["comparison_kind"], out["baseline_value_type"], out["current_value_type"]),
                         ("PREVIOUS_VS_CURRENT", "ESTIMATE", "ACTUAL"))

    def test_원래_행은_바꾸지_않는다(self):
        src = row(값=1, 단위="천원")
        akc.finish_row(src)
        self.assertNotIn("정규값(원)", src)


class AggregateTest(unittest.TestCase):
    def test_집계_행은_계획_대비_실적이고_원으로_환산한다(self):
        src = {c: "" for c in OLD_AGG_COLS}
        src.update({"값 유형": "실적", "계획 합계(천원)": 100, "해당 값 합계(천원)": 130, "변동 금액": 30})
        out = akc.finish_aggregate(src)
        self.assertEqual((out["comparison_kind"], out["baseline_value_type"], out["current_value_type"]),
                         ("PLAN_VS_CURRENT", "PLAN", "ACTUAL"))
        self.assertEqual((out["계획 합계(원)"], out["해당 값 합계(원)"], out["변동 금액(원)"]),
                         (100_000, 130_000, 30_000))


class ColumnsTest(unittest.TestCase):
    def test_기존_열은_순서와_이름이_그대로고_새_열은_뒤에_붙는다(self):
        self.assertEqual(gen.CSV_COLS[:25], OLD_CSV_COLS)
        self.assertEqual(gen.CSV_COLS[25:], akc.NEW_CSV_COLS)
        self.assertEqual(gen.AGG_COLS[:16], OLD_AGG_COLS)
        self.assertEqual(gen.AGG_COLS[16:], akc.NEW_AGG_COLS)

    def test_열_이름이_겹치지_않는다(self):
        self.assertEqual(len(set(gen.CSV_COLS)), len(gen.CSV_COLS))
        self.assertEqual(len(set(gen.AGG_COLS)), len(gen.AGG_COLS))


if __name__ == "__main__":
    unittest.main()
