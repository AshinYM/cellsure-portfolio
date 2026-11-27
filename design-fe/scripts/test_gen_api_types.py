"""gen_api_types.ts() 단위 테스트. 실행: python3 -m unittest discover -s design-fe/scripts (PyYAML 필요)"""
import unittest

from gen_api_types import ts


class TsEnumTest(unittest.TestCase):
    def test_문자열_enum은_따옴표_리터럴_합집합이다(self):
        self.assertEqual(ts({'enum': ['A', 'B']}), '"A" | "B"')

    def test_enum의_null_값은_null_타입이다(self):
        self.assertEqual(ts({'type': ['string', 'null'], 'enum': ['A', None]}), '"A" | null')


if __name__ == '__main__':
    unittest.main()
