"""산출근거 문장 시험 (CELL-73). 엑셀·CSV 없이 돈다. 문장의 합이 연간 계획과 정확히 맞는지가 핵심이다."""
import re
import sys
import unittest
from pathlib import Path

AI_DATA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AI_DATA))

import basis_text as bt  # noqa: E402
import generate_synthetic_opex as gen  # noqa: E402

NUM = re.compile(r"월 ([\d,]+)\S* × .*? ([\d,]+)원 × 12개월 = ([\d,]+)천원")


def parse(s):
    m = NUM.search(s)
    assert m, f"문장 형식이 다릅니다: {s}"
    return [int(x.replace(",", "")) for x in m.groups()]


class 산술(unittest.TestCase):
    def test_수량_단가_12개월_조정의_합이_연간계획과_같다(self):
        for name in list(bt.UNIT_BY_NAME) + list(bt.UNIT_BY_CAT):
            for annual in (2_607_960, 3_390_348, 3_911_940, 5_867_910, 6_519_900):
                s = bt.make_basis(name, None, annual)
                qty, price, calc = parse(s)
                self.assertEqual(qty * price * 12 // 1000, calc, f"{name}: 수량×단가×12 ≠ 표기 합계")
                adj = annual - calc
                if adj > 0:
                    self.assertIn(f"정산차액 +{adj:,}천원", s)
                elif adj < 0:
                    self.assertIn(f"단수조정 △{-adj:,}천원", s)
                self.assertTrue(s.endswith(f"→ 연간 {annual:,}천원"), s)

    def test_수량은_1_이상이다(self):
        for name in list(bt.UNIT_BY_NAME) + list(bt.UNIT_BY_CAT):
            qty, _, _ = parse(bt.make_basis(name, None, 10_000))
            self.assertGreaterEqual(qty, 1, name)


class 결정성(unittest.TestCase):
    def test_같은_입력이면_같은_문장(self):
        a = bt.make_basis("고객유지수수료", "사업비성", 3_390_348)
        b = bt.make_basis("고객유지수수료", "사업비성", 3_390_348)
        self.assertEqual(a, b)

    def test_계정이_다르면_문장이_다르다(self):
        amt = 3_911_940
        made = {bt.make_basis(n, None, amt) for n in list(bt.UNIT_BY_NAME) + list(bt.UNIT_BY_CAT)}
        self.assertEqual(len(made), len(bt.UNIT_BY_NAME) + len(bt.UNIT_BY_CAT))

    def test_실적집계기준이_같아도_예산명칭이_다르면_문장이_다르다(self):
        # 조직A 6·7·8행은 실적집계기준이 모두 '고객유지수수료'다
        같은집계 = ["고객유지수수료", "고객유지수수료_단말기 A/S", "고객유지수수료(SAS)"]
        made = {bt.make_basis(n, "사업비성", 3_390_348) for n in 같은집계}
        self.assertEqual(len(made), 3)


class 기본값(unittest.TestCase):
    def test_표에_없는_계정은_구분_기본값을_쓴다(self):
        for g in bt.UNIT_BY_GUBUN:
            s = bt.make_basis("표에없는계정", g, 2_607_960)
            self.assertIn(bt.UNIT_BY_GUBUN[g][0], s)

    def test_구분도_없으면_마지막_기본값을_쓴다(self):
        self.assertIn(bt.FALLBACK_UNIT[0], bt.make_basis("표에없는계정", None, 2_607_960))

    def test_단가는_모두_양수고_라벨이_비지_않는다(self):
        for tbl in (bt.UNIT_BY_NAME, bt.UNIT_BY_CAT, bt.UNIT_BY_GUBUN):
            for k, (label, unit, per, price) in tbl.items():
                self.assertTrue(label and unit and per, k)
                self.assertGreater(price, 0, k)


class 예외(unittest.TestCase):
    def test_계정명이_없으면_막는다(self):
        self.assertRaises(ValueError, bt.make_basis, "", "사업비성", 1_000)

    def test_연간금액이_0_이하면_막는다(self):
        self.assertRaises(ValueError, bt.make_basis, "고객유지수수료", "사업비성", 0)


class 생성기연결(unittest.TestCase):
    OPEX = dict(role="SOLO", base=360_000, size=0.0213, name="고객유지수수료", gubun="사업비성",
                acct="고객유지수수료")
    REV = dict(role="SOLO", base=500_000, size=0.0231, cat="Biz Data")

    def test_basis_of는_계획블록_12개월_합을_쓴다(self):
        expected = sum(gen.plan_value(self.OPEX, "26P", m) for m in range(1, 13))
        self.assertTrue(gen.basis_of(self.OPEX).endswith(f"→ 연간 {expected:,}천원"))

    def test_매출줄은_cat을_계정명으로_쓴다(self):
        self.assertTrue(gen.basis_of(self.REV).startswith("Biz Data —"))

    def test_예산명칭이_실적집계기준보다_우선한다(self):
        ln = dict(self.OPEX, name="고객유지수수료(SAS)")
        self.assertTrue(gen.basis_of(ln).startswith("고객유지수수료(SAS) —"))

    def test_실적_추정_블록은_문장에_영향을_주지_않는다(self):
        # size(편차)가 달라도 계획 블록이 같으면 문장이 같다 → v1·v2·1~12월 동일 (SR-P10, SR-T3)
        a = gen.basis_of(self.OPEX)
        b = gen.basis_of(dict(self.OPEX, size=0.25))
        self.assertEqual(a, b)


if __name__ == "__main__":
    unittest.main()
