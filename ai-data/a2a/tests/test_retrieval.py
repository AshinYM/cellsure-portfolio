"""소명 검색 기본기(12/4, RAG 2단계): 키워드 점수·코사인 순위·RRF 하이브리드. 모델·DB 없이 돈다."""

import unittest

from cellsure_ax import retrieval as rt

DOCS = [
    {"id": "D1", "text": "추석 상여금이 지급되어 인건비가 늘었습니다.", "gap": 60},
    {"id": "D2", "text": "신규 인력 3명이 입사했습니다.", "gap": 45},
    {"id": "D3", "text": "추석 프로모션 쿠폰 사용이 몰렸습니다.", "gap": 70},
]


class KeywordTest(unittest.TestCase):
    """분석 QnA의 지금 검색(tier2_tools._keyword_score + 증감액 큰 순)과 같아야 비교가 공정하다."""

    def test_공백으로_나눈_말이_본문에_있는_만큼_점수(self):
        self.assertEqual(rt.keyword_score("추석 상여금", DOCS[0]["text"]), 2)
        self.assertEqual(rt.keyword_score("추석에 상여금을", DOCS[0]["text"]), 0)   # 조사가 붙으면 못 찾는다

    def test_동점이면_증감액이_큰_소명이_먼저(self):
        ranked = rt.keyword_rank("추석", DOCS)
        self.assertEqual(ranked[:2], ["D3", "D1"])


class VectorTest(unittest.TestCase):

    def test_코사인_유사도가_큰_순(self):
        vectors = {"D1": [1.0, 0.0], "D2": [0.0, 1.0], "D3": [0.7, 0.7]}
        self.assertEqual(rt.vector_rank([0.9, 0.1], vectors), ["D1", "D3", "D2"])

    def test_길이가_0인_벡터는_맨_뒤(self):
        self.assertEqual(rt.vector_rank([1.0, 0.0], {"Z": [0.0, 0.0], "A": [1.0, 0.0]}), ["A", "Z"])


class HybridTest(unittest.TestCase):

    def test_RRF는_두_순위에서_모두_높은_문서를_올린다(self):
        fused = rt.rrf([["A", "B", "C"], ["B", "C", "A"]])
        self.assertEqual(fused[0], "B")

    def test_키워드_0점_문서는_하이브리드_키워드_순위에_넣지_않는다(self):
        # 평가 base: 0점 문서까지 증감액 순으로 순위를 받아 RRF에 잡음이 섞였다(하이브리드 R@5 0.807 < 벡터 0.953)
        self.assertEqual(rt.keyword_hits("추석", DOCS), ["D3", "D1"])
        self.assertEqual(rt.keyword_hits("김치찌개", DOCS), [])

    def test_한쪽에만_있는_문서도_남는다(self):
        self.assertEqual(set(rt.rrf([["A"], ["B"]])), {"A", "B"})


class MetricTest(unittest.TestCase):

    def test_recall_at_k와_MRR(self):
        ranked = ["X", "A", "Y", "B"]
        self.assertEqual(rt.recall_at(ranked, {"A", "B"}, 2), 0.5)
        self.assertEqual(rt.recall_at(ranked, {"A", "B"}, 4), 1.0)
        self.assertEqual(rt.reciprocal_rank(ranked, {"A", "B"}), 0.5)
        self.assertEqual(rt.reciprocal_rank(ranked, {"Z"}), 0.0)


if __name__ == "__main__":
    unittest.main()
