"""G01·E01 생성기의 보조 함수 시험. 엑셀·템플릿 없이 dict만 쓴다(파일 쓰기는 verify로 확인)."""
import sys
import unittest
from pathlib import Path

AI_DATA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AI_DATA))

import error_set as es  # noqa: E402
import generate_boundary_set as gbs  # noqa: E402
import generate_error_set as ges  # noqa: E402
import generate_synthetic_opex as gen  # noqa: E402

BLANK = {c: "" for c in gen.CSV_COLS}


def row(**kw):
    return {**BLANK, **kw}


class ErrorSetGeneratorTest(unittest.TestCase):
    def test_사례_종류가_있는_행에만_기대_처리를_적는다(self):
        rows = [row(셀="P8", **{"사례 종류": "입력 오류"}), row(셀="A1")]
        out = ges.tag_expected(rows, "E24")
        self.assertEqual(out[0]["비고"], "기대 처리=차단")
        self.assertEqual(out[1]["비고"], "")

    def test_기존_비고_뒤에_기대_처리를_붙인다(self):
        out = ges.tag_expected([row(**{"사례 종류": "x", "비고": "메모"})], "F1")
        self.assertEqual(out[0]["비고"], "메모; 기대 처리=확인 필요")

    def test_P열_변경_선언(self):
        case = es.apply_case("E24", {"opex": [], "rev": []}, {"err_hq": "H"})
        c = ges.change_row("E24", case, {"lines": []})
        self.assertEqual((c["구분"], c["셀"], c["새 값(천원)"]), ("오류 심기 E24", f"P{6 + gen.ERR_P_LINE}", es.P_CELL_TEXT))

    def test_팀코드_변경_선언은_직전_값과_새_값을_적는다(self):
        plan = {"lines": [{"team": "T%d" % i} for i in range(8)], "err_hq": "HQ"}
        case = es.apply_case("E25", {"opex": [], "rev": []}, plan)
        c = ges.change_row("E25", case, plan)
        self.assertEqual((c["직전 값(천원)"], c["새 값(천원)"]), (f"T{gen.ERR_TEAM_LINE}", "HQ"))
        self.assertEqual(c["셀"], f"F{gen.OPEX_ROWS[0] + gen.ERR_TEAM_LINE}")


class BoundaryGeneratorTest(unittest.TestCase):
    def test_수기검수표는_대상_입력_행만_기대값과_함께_만든다(self):
        mark = gbs.REVIEW_MARK
        rows = [row(시트="매출", 셀="AS5", 계정="음성", 기간="2026-09", 값="315065", 비고="G01 경계 칸: 증감률 기준 미만(변동 14,717천원)",
                    **{"수기 검수": mark}),
                row(시트="매출", 셀="AS5", 기간="2026-09", gap_type="ACT_EST", 비고="x", 변동률="0.049",
                    **{"수기 검수": mark, "비교 기준 값": "300348", "변동 금액": "14717", "기대 상태": "정상(허용치 내)"}),
                row(시트="매출", 셀="B1")]
        out = gbs.review_rows(rows)
        self.assertEqual(len(out), 1)
        self.assertEqual((out[0]["기대 직전 값(천원)"], out[0]["기대 새 값(천원)"], out[0]["기대 변동 금액(천원)"]),
                         ("300348", "315065", "14717"))
        self.assertEqual(out[0]["사례"], "증감률 기준 미만(변동 14,717천원)")

    def test_추가_열은_기준월_세트_시나리오_비교_기준을_채운다(self):
        out = gbs.with_extra([row()], "합성_첨부1_조직A_2026-08.xlsx")
        self.assertEqual((out[0]["기준월"], out[0]["세트ID"], out[0]["시나리오ID"]), ("2026-09", "G01", "G01-BOUNDARY"))
        self.assertEqual(out[0]["비교 기준 파일"], "합성_첨부1_조직A_2026-08.xlsx")


if __name__ == "__main__":
    unittest.main()
