"""정답표 새 열 시험: 갭 종류 두 축(ERD 이름). 금액은 천원 기준이라 원 단위 열은 두지 않는다. 행(dict)만 쓴다."""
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
GAP_COLS = ["gap_comparison_comparison_kind", "baseline_value_type", "current_value_type"]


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
    def test_갭_행에는_두_축_열이_붙는다(self):
        out = akc.finish_row(row(gap_type="ACT_EST"))
        self.assertEqual([out[c] for c in GAP_COLS], ["PREVIOUS_VS_CURRENT", "ESTIMATE", "ACTUAL"])

    def test_갭_행이_아니면_새_열이_빈칸이다(self):
        out = akc.finish_row(row(값=1234, 단위="천원"))
        self.assertEqual([out[c] for c in GAP_COLS], ["", "", ""])

    def test_금액_열은_천원_그대로이고_원_단위_열을_만들지_않는다(self):
        out = akc.finish_row(row(값=1234, 단위="천원", **{"변동 금액": 100}))
        self.assertEqual((out["값"], out["변동 금액"]), (1234, 100))
        self.assertEqual(set(out) - set(OLD_CSV_COLS), set(GAP_COLS))

    def test_원래_행은_바꾸지_않는다(self):
        src = row(gap_type="EST_EST")
        akc.finish_row(src)
        self.assertNotIn("gap_comparison_comparison_kind", src)


class AggregateTest(unittest.TestCase):
    def test_집계_행은_계획_대비_실적이다(self):
        src = {c: "" for c in OLD_AGG_COLS}
        src.update({"값 유형": "실적", "계획 합계(천원)": 100, "해당 값 합계(천원)": 130, "변동 금액": 30})
        out = akc.finish_aggregate(src)
        self.assertEqual([out[c] for c in GAP_COLS], ["PLAN_VS_CURRENT", "PLAN", "ACTUAL"])
        self.assertEqual((out["계획 합계(천원)"], out["변동 금액"]), (100, 30))
        self.assertEqual(set(out) - set(OLD_AGG_COLS), set(GAP_COLS))


class ColumnsTest(unittest.TestCase):
    def test_새_열은_갭_종류_세_열뿐이다(self):
        self.assertEqual(akc.NEW_CSV_COLS, GAP_COLS)
        self.assertEqual(akc.NEW_AGG_COLS, GAP_COLS)

    def test_기존_열은_순서와_이름이_그대로고_새_열은_뒤에_붙는다(self):
        self.assertEqual(gen.CSV_COLS, OLD_CSV_COLS + GAP_COLS)
        self.assertEqual(gen.AGG_COLS, OLD_AGG_COLS + GAP_COLS)


if __name__ == "__main__":
    unittest.main()
