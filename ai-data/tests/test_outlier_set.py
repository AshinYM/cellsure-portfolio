"""내용상 이상치(E4 단위 혼용·E17 자릿수 이상치) 판정 규칙 및 변형본 세트 E03 계산 시험.

엑셀·CSV 없이 순수 Python 계산으로만 검증한다.
"""
import sys
import unittest
from decimal import Decimal
from pathlib import Path

AI_DATA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AI_DATA))

import evaluate_parser as ev  # noqa: E402
import generate_monthly_set as gms  # noqa: E402
import generate_outlier_set as gos  # noqa: E402
import generate_synthetic_opex as gen  # noqa: E402
import monthly_set as ms  # noqa: E402
import outlier_set as os_mod  # noqa: E402

PLAN = {
    "bu_code": "SYN-BU-A",
    "lines": [
        {"team": f"T0{i}", "budget": f"1000{i}", "task": f"P000{i}", "acct": f"계정{i}", "row": 6 + i}
        for i in range(len(gen.OPEX_LINES))
    ],
    "rev": [
        {**spec, "row": gen.REV_ROWS[0] + j, "cat": f"매출분류{j}"}
        for j, spec in enumerate(ms.revenue_specs())
    ],
}
LINES = {"opex": [dict(role=r, base=b, size=s) for r, b, s in gen.OPEX_LINES], "rev": ms.revenue_specs()}


def plan_value(sheet, i, blk, m):
    return gen.plan_value(LINES[sheet][i], blk, m)


CHAIN = ms.build_chain(ms.base_values(LINES, plan_value, gen.SPECIAL), LINES, plan_value, gen.PROFILE)
BASE = CHAIN[os_mod.TARGET_MONTH - 1]["vals"]
PREV = CHAIN[os_mod.TARGET_MONTH - 2]["vals"]


class ScaleOutlierRuleTest(unittest.TestCase):
    def test_죽은_상수_RATIO_LOWER가_없고_RATIO_UPPER로_통일되어_있다(self):
        self.assertFalse(hasattr(os_mod, "RATIO_LOWER"))
        self.assertEqual(os_mod.RATIO_UPPER, Decimal("50"))

    def test_sheet_인자를_생략하면_TypeError를_낸다(self):
        row = {m: Decimal("10000") for m in range(1, 13)}
        with self.assertRaises(TypeError):
            os_mod.detect_scale_outliers(row)  # type: ignore[call-arg]

    def test_정상_월별_금액은_이상치를_내지_않는다(self):
        row = {m: Decimal("10000") + Decimal(m * 200) for m in range(1, 13)}
        self.assertEqual(os_mod.detect_scale_outliers(row, sheet=gen.SH_OPEX), [])

    def test_0원과_정상_규모_음수는_이상치로_오탐하지_않는다(self):
        row = {m: Decimal("10000") for m in range(1, 11)}
        row[11] = Decimal("0")
        row[12] = Decimal("-12000")
        self.assertEqual(os_mod.detect_scale_outliers(row, sheet=gen.SH_OPEX), [])

    def test_단위_혼용_1000배_오입력은_SCALE_OUTLIER로_잡는다(self):
        row = {m: Decimal("10000") for m in range(1, 13)}
        row[9] = Decimal("10000000")  # 천원 대신 원 단위 입력(1,000배)
        hits = os_mod.detect_scale_outliers(row, sheet=gen.SH_OPEX)
        self.assertEqual([(h.key, h.code, h.reason) for h in hits], [(9, os_mod.WARNING_CODE, "RATIO_HIGH")])

    def test_자릿수_과다_50배_초과만_잡고_50배_동일은_통과한다(self):
        row = {m: Decimal("5000") for m in range(1, 13)}
        row[8] = Decimal("250000")  # 정확히 50배 (초과 아님)
        row[9] = Decimal("250001")  # 50배 초과
        hits = os_mod.detect_scale_outliers(row, sheet=gen.SH_OPEX)
        self.assertEqual([(h.key, h.reason) for h in hits], [(9, "RATIO_HIGH")])

    def test_자릿수_누락_50분의1_미만_같은_부호만_잡는다(self):
        row = {m: Decimal("50000") for m in range(1, 13)}
        row[9] = Decimal("500")  # 1/100배 (1/50 미만, 같은 양수 부호)
        hits = os_mod.detect_scale_outliers(row, sheet=gen.SH_OPEX)
        self.assertEqual([(h.key, h.reason) for h in hits], [(9, "RATIO_LOW")])

    def test_음수_행의_자릿수_과다와_같은_부호_누락을_잡는다(self):
        row_high = {m: Decimal("-10000") for m in range(1, 13)}
        row_high[9] = Decimal("-1000000")
        self.assertEqual(
            [(h.key, h.reason) for h in os_mod.detect_scale_outliers(row_high, sheet=gen.SH_OPEX)],
            [(9, "RATIO_HIGH")],
        )

        row_low = {m: Decimal("-50000") for m in range(1, 13)}
        row_low[9] = Decimal("-500")
        self.assertEqual(
            [(h.key, h.reason) for h in os_mod.detect_scale_outliers(row_low, sheet=gen.SH_OPEX)],
            [(9, "RATIO_LOW")],
        )

    def test_OpEx_단일_월_1조원_이상은_비교_월이_적어도_절대_상한으로_잡는다(self):
        row = {9: Decimal("1500000000")}  # 1.5조 원(천원 단위)
        hits = os_mod.detect_scale_outliers(row, sheet=gen.SH_OPEX)
        self.assertEqual([(h.key, h.reason) for h in hits], [(9, "ABSOLUTE_CEILING")])

    def test_매출_시트_월_1조2천억원_정상_12칸은_절대_상한으로_잡지_않는다(self):
        row = {m: Decimal("1200000000") for m in range(1, 13)}  # 월 1.2조 원 매출
        self.assertEqual(os_mod.detect_scale_outliers(row, sheet=gen.SH_REV), [])

    def test_매출_시트에서도_상대_배수_1000배_오입력은_잡는다(self):
        row = {m: Decimal("100000") for m in range(1, 13)}
        row[9] = Decimal("100000000")
        hits = os_mod.detect_scale_outliers(row, sheet=gen.SH_REV)
        self.assertEqual([(h.key, h.reason) for h in hits], [(9, "RATIO_HIGH")])

    def test_매출_시트_극단값_1e40도_InvalidOperation_없이_RATIO_HIGH로_잡는다(self):
        row = {m: Decimal("1000") for m in range(1, 13)}
        row[9] = Decimal("1e40")
        hits = os_mod.detect_scale_outliers(row, sheet=gen.SH_REV)
        self.assertEqual([(h.key, h.reason) for h in hits], [(9, "RATIO_HIGH")])
        self.assertIn(",", hits[0].message)

    def test_제외한_나머지_0_아닌_월이_3개_미만이면_상대_배수_검사를_건너뛴다(self):
        row = {1: Decimal("1000"), 2: Decimal("1000"), 3: Decimal("200000")}  # 3칸 → leave-one-out 2칸
        self.assertEqual(os_mod.detect_scale_outliers(row, sheet=gen.SH_OPEX), [])

    def test_중앙값이_소액_기준_미만이면_상대_배수_오탐을_막는다(self):
        row = {m: Decimal("50") for m in range(1, 12)}
        row[12] = Decimal("10000")  # 중앙값 50천원(<100천원)
        self.assertEqual(os_mod.detect_scale_outliers(row, sheet=gen.SH_OPEX), [])

    def test_숫자가_아닌_입력은_예외_없이_건너뛴다(self):
        row = {
            1: Decimal("10000"),
            2: Decimal("10000"),
            3: Decimal("10000"),
            4: Decimal("10000"),
            5: "abc",
            6: "1,000",
            7: float("nan"),
            8: Decimal("NaN"),
            9: True,
            10: False,
            11: float("inf"),
            12: None,
        }
        self.assertEqual(os_mod.detect_scale_outliers(row, sheet=gen.SH_OPEX), [])

    def test_S02_정상_12개월_체인_전체에서_오탐이_0건이다(self):
        fp = 0
        for step in CHAIN:
            vals = step["vals"]
            for key_name, sh_name in (("opex", gen.SH_OPEX), ("rev", gen.SH_REV)):
                for line_vals in vals[key_name]:
                    for months in line_vals.values():
                        row = {m: Decimal(str(v)) for m, v in months.items() if v is not None}
                        fp += len(os_mod.detect_scale_outliers(row, sheet=sh_name))
        self.assertEqual(fp, 0)


class FalsePositiveRegressionTest(unittest.TestCase):
    """리뷰 M1·M3·Minor 1에서 확인된 오탐과 적대적 계절성·분기 정산 픽스처 회귀 시험."""

    def test_오탐1_월_1000_분기말_300000_패턴은_이상치로_잡지_않는다(self):
        row = {m: Decimal("300000") if m in (3, 6, 9, 12) else Decimal("1000") for m in range(1, 13)}
        self.assertEqual(os_mod.detect_scale_outliers(row, sheet=gen.SH_OPEX), [])

    def test_오탐2_상반기_1000_하반기_1000000_체제전환은_이상치로_잡지_않는다(self):
        row = {m: Decimal("1000") if m <= 6 else Decimal("1000000") for m in range(1, 13)}
        self.assertEqual(os_mod.detect_scale_outliers(row, sheet=gen.SH_OPEX), [])

    def test_오탐3_양수_10000_행의_소액_음수_환입_마이너스100은_RATIO_LOW로_잡지_않는다(self):
        row = {m: Decimal("10000") for m in range(1, 12)}
        row[12] = Decimal("-100")
        self.assertEqual(os_mod.detect_scale_outliers(row, sheet=gen.SH_OPEX), [])

    def test_오탐4_50000_행_끝의_잔액_1000은_RATIO_LOW로_잡지_않는다(self):
        row = {m: Decimal("50000") for m in range(1, 12)}
        row[12] = Decimal("1000")  # 정확히 1/50 (미만 아님)
        self.assertEqual(os_mod.detect_scale_outliers(row, sheet=gen.SH_OPEX), [])

    def test_오탐5_3개월_중_2개월이_오타여도_정상_1칸을_RATIO_LOW로_반전_오탐하지_않는다(self):
        row = {1: Decimal("10000"), 2: Decimal("1000000"), 3: Decimal("1000000")}
        self.assertEqual(os_mod.detect_scale_outliers(row, sheet=gen.SH_OPEX), [])

    def test_Minor1_2대2_행에서는_RATIO_HIGH만_잡고_정상_월_RATIO_LOW는_버린다(self):
        row = {1: Decimal("10000"), 2: Decimal("10000"), 3: Decimal("10000000"), 4: Decimal("10000000")}
        hits = os_mod.detect_scale_outliers(row, sheet=gen.SH_OPEX)
        self.assertEqual([(h.key, h.reason) for h in hits], [(3, "RATIO_HIGH"), (4, "RATIO_HIGH")])

    def test_적대적_계절성_하계_3개월_집중_집행은_오탐하지_않는다(self):
        row = {m: Decimal("500000") if m in (6, 7, 8) else Decimal("2000") for m in range(1, 13)}
        self.assertEqual(os_mod.detect_scale_outliers(row, sheet=gen.SH_OPEX), [])

    def test_적대적_분기별_소액_정산_환입이_섞인_정상_행은_오탐하지_않는다(self):
        row = {
            1: Decimal("25000"), 2: Decimal("26000"), 3: Decimal("-200"),
            4: Decimal("24000"), 5: Decimal("25500"), 6: Decimal("-150"),
            7: Decimal("27000"), 8: Decimal("26500"), 9: Decimal("25000"),
            10: Decimal("24500"), 11: Decimal("26000"), 12: Decimal("500"),
        }
        self.assertEqual(os_mod.detect_scale_outliers(row, sheet=gen.SH_OPEX), [])


class KnownLimitationTest(unittest.TestCase):
    """M-A · Minor 4: 반복 패턴 제외 규칙의 알려진 미탐 한계와 반기·연 1회 정산의 의도된 한계 고정."""

    def test_대조_같은_12개월_행에서_1개월과_2개월_1000배_오타는_정상_탐지한다(self):
        row_1m = {m: Decimal("10000") for m in range(1, 13)}
        row_1m[9] = Decimal("10000000")
        self.assertEqual(
            [(h.key, h.reason) for h in os_mod.detect_scale_outliers(row_1m, sheet=gen.SH_OPEX)],
            [(9, "RATIO_HIGH")],
        )

        row_2m = {m: Decimal("10000") for m in range(1, 13)}
        row_2m[8] = Decimal("10000000")
        row_2m[9] = Decimal("10000000")
        self.assertEqual(
            [(h.key, h.reason) for h in os_mod.detect_scale_outliers(row_2m, sheet=gen.SH_OPEX)],
            [(8, "RATIO_HIGH"), (9, "RATIO_HIGH")],
        )

    def test_알려진_한계_7_9월_3개월_연속_1000배_오타는_반복_패턴_제외로_미탐된다(self):
        row = {m: Decimal("10000000") if m in (7, 8, 9) else Decimal("10000") for m in range(1, 13)}
        self.assertEqual(os_mod.detect_scale_outliers(row, sheet=gen.SH_OPEX), [])

    def test_알려진_한계_1_6월_6개월_1000배_오타는_반복_패턴_제외로_미탐된다(self):
        row = {m: Decimal("10000000") if m <= 6 else Decimal("10000") for m in range(1, 13)}
        self.assertEqual(os_mod.detect_scale_outliers(row, sheet=gen.SH_OPEX), [])

    def test_알려진_한계_8배_스파이크_2개월이_있는_행의_60배_오타는_10배_대역_중첩으로_미탐된다(self):
        row = {m: Decimal("1000") for m in range(1, 13)}
        row[3] = Decimal("8000")
        row[6] = Decimal("8000")
        row[9] = Decimal("60000")  # 8,000의 10배 대역(<=80,000) 안
        self.assertEqual(os_mod.detect_scale_outliers(row, sheet=gen.SH_OPEX), [])

    def test_의도된_한계_반기_2개월_정산_줄은_매_업로드_RATIO_HIGH_알림이_난다(self):
        row = {m: Decimal("300000") if m in (6, 12) else Decimal("1000") for m in range(1, 13)}
        hits = os_mod.detect_scale_outliers(row, sheet=gen.SH_OPEX)
        self.assertEqual([(h.key, h.reason) for h in hits], [(6, "RATIO_HIGH"), (12, "RATIO_HIGH")])

    def test_의도된_한계_연_1회_보너스_줄은_매_업로드_RATIO_HIGH_알림이_난다(self):
        row = {m: Decimal("300000") if m == 12 else Decimal("1000") for m in range(1, 13)}
        hits = os_mod.detect_scale_outliers(row, sheet=gen.SH_OPEX)
        self.assertEqual([(h.key, h.reason) for h in hits], [(12, "RATIO_HIGH")])


class E03VariantSpecTest(unittest.TestCase):
    def test_파일_이름과_시나리오_ID(self):
        self.assertEqual(os_mod.file_name("E4"), "합성_첨부1_조직A_2026-09_E4.xlsx")
        self.assertEqual(os_mod.file_name("E17_LOW"), "합성_첨부1_조직A_2026-09_E17_LOW.xlsx")
        self.assertEqual(os_mod.scenario_id("E4_REV"), "E03-E4_REV")
        self.assertEqual(os_mod.prev_file_name(), "합성_첨부1_조직A_2026-08.xlsx")

    def test_사례_6종_모두_기대_처리가_비차단_알림이다(self):
        self.assertEqual(os_mod.CASES, ("E4", "E17_HIGH", "E17_LOW", "E17_NEG", "E17_TRILLION", "E4_REV"))
        for code in os_mod.CASES:
            self.assertEqual(os_mod.EXPECTED[code], "알림", code)

    def test_변형_적용_결과가_규칙상_정확히_해당_월_1건만_이상치로_잡힌다(self):
        for code in os_mod.CASES:
            spec = os_mod.mutation_spec(code, BASE)
            self.assertEqual(spec["warning_code"], os_mod.WARNING_CODE)
            self.assertTrue(spec["continues_gap"])
            orig = BASE[spec["sheet_key"]][spec["line_idx"]][os_mod.TARGET_BLK]
            mutated = {m: Decimal(str(v)) for m, v in orig.items() if v is not None}
            mutated[os_mod.TARGET_MONTH] = Decimal(str(spec["new_value"]))
            hits = os_mod.detect_scale_outliers(mutated, sheet=spec["sheet"])
            self.assertEqual([h.key for h in hits], [os_mod.TARGET_MONTH], code)
            self.assertEqual(hits[0].reason, spec["expected_reason"], code)

    def test_정답표에_이슈_행과_직전추정_승인계획_갭_행이_함께_생성되고_build_truth에_공존한다(self):
        for code in os_mod.CASES:
            fname = os_mod.file_name(code)
            spec = os_mod.mutation_spec(code, BASE)
            rows = os_mod.build_answer_rows(fname, code, spec, PREV, plan_value, PLAN, gen.PROFILE)
            self.assertEqual(len(rows), 3, code)
            self.assertEqual(set(rows[0].keys()), set(gms.CSV_COLS))

            issue_rows = [r for r in rows if not r["gap_type"]]
            gap_rows = [r for r in rows if r["gap_type"]]
            self.assertEqual(len(issue_rows), 1, code)
            self.assertEqual({r["gap_type"] for r in gap_rows}, {"ACT_EST", "PLAN"}, code)
            self.assertEqual(
                {r["gap_comparison_comparison_kind"] for r in gap_rows},
                {"PREVIOUS_VS_CURRENT", "PLAN_VS_CURRENT"},
                code,
            )

            t = ev.build_truth(rows, ev.load_profile())
            cell_key = (fname, spec["sheet"], spec["cell"])
            self.assertIn(cell_key, t.issue_cells, code)
            self.assertIn(cell_key, t.gap_cells, code)

    def test_verify용_정답표_요약_함수가_이슈행과_갭행_개수를_파일별로_집계하고_누락_파일은_None이다(self):
        fname = os_mod.file_name("E4")
        spec = os_mod.mutation_spec("E4", BASE)
        rows = os_mod.build_answer_rows(fname, "E4", spec, PREV, plan_value, PLAN, gen.PROFILE)
        issue_by_file, gap_count_by_file = gos.summarize_truth_rows(rows)
        self.assertIn(fname, issue_by_file)
        self.assertEqual(gap_count_by_file.get(fname, 0), 2)
        self.assertIsNone(issue_by_file.get("없는파일.xlsx"))

    def test_verify용_reason_추출과_셀_이상치_대조가_일치와_불일치를_가른다(self):
        import openpyxl

        fname = os_mod.file_name("E4")
        spec = os_mod.mutation_spec("E4", BASE)
        rows = os_mod.build_answer_rows(fname, "E4", spec, PREV, plan_value, PLAN, gen.PROFILE)
        issue_row = [r for r in rows if not r["gap_type"]][0]
        self.assertEqual(gos.extract_expected_reason(issue_row), "RATIO_HIGH")
        self.assertIsNone(gos.extract_expected_reason({"비고": "기대 처리=알림"}))

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = spec["sheet"]
        row_num = int("".join(ch for ch in spec["cell"] if ch.isdigit()))
        for m in range(1, 13):
            col = gen.col_of(spec["sheet_key"], os_mod.TARGET_BLK, m)
            ws.cell(row_num, col, 10000)
        ws[spec["cell"]] = 10_000_000

        ok, got = gos.verify_cell_reason(wb, spec["sheet"], spec["cell"], "RATIO_HIGH")
        self.assertTrue(ok)
        self.assertEqual(got, "RATIO_HIGH")

        ok_wrong, got_wrong = gos.verify_cell_reason(wb, spec["sheet"], spec["cell"], "RATIO_LOW")
        self.assertFalse(ok_wrong)
        self.assertEqual(got_wrong, "RATIO_HIGH")

        ws[spec["cell"]] = 10000
        ok_none, got_none = gos.verify_cell_reason(wb, spec["sheet"], spec["cell"], "RATIO_HIGH")
        self.assertFalse(ok_none)
        self.assertIsNone(got_none)

    def test_알_수_없는_코드는_예외를_낸다(self):
        with self.assertRaises(ValueError):
            os_mod.mutation_spec("E99", BASE)


if __name__ == "__main__":
    unittest.main()
