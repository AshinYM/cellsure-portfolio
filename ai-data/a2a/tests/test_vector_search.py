"""RAG 3단계(12/4): 분석 QnA vector_store 자리에 BE 유사 소명 검색을 붙이는 어댑터. BE는 가짜."""

import math
import unittest

from cellsure_ax import vector_search as vs
from cellsure_ax.cellsure_api import ApiError

VERSION = "text-embedding-3-large@1536"


def reason_view(gap_reason_id, accounts, revisions):
    return {"reason": {"gap_reason_id": gap_reason_id, "document_version_id": "2190"},
            "revisions": revisions, "links": [],
            "account_amounts": [{"data_row_account_key": a, "amount": None} for a in accounts]}


def revision(no, content, kind="ORIGINAL", submitted=True):
    return {"reason_revision_revision_no": no, "reason_revision_reason_kind": kind,
            "reason_revision_content": content, "reason_revision_submitted_at": "2026-09-30T00:00:00Z" if submitted else None}


FOUND = [
    {"score": 0.91, "search_document_id": "1", "collection_cycle_id": "787", "collection_month": "2026-09",
     "organization_id": "1343", "organization_name": "조직B",
     "reason": reason_view("501", ["매출|제품", "OPEX|광고"], [revision(1, "옛 글"), revision(2, "추석 프로모션 정산"),
                                                             revision(3, "안 낸 글", submitted=False),
                                                             revision(4, "정리본", kind="PLANNING")])},
    {"score": 0.80, "search_document_id": "2", "collection_cycle_id": "788", "collection_month": "2026-10",
     "organization_id": "1344", "organization_name": "조직C",
     "reason": reason_view("502", ["OPEX|광고"], [revision(1, "신규 인력 입사")])},
]


class FakeApi:
    def __init__(self, found=FOUND, error=None):
        self.found, self.error, self.posts = found, error, []

    def post(self, path, body):
        self.posts.append((path, body))
        if self.error:
            raise self.error
        return self.found


WHERE = {"$and": [{"org_id": {"$in": ["1343", "1344"]}}, {"yyyymm_int": {"$gte": 202609}},
                  {"yyyymm_int": {"$lte": 202610}}]}


class ShortenTest(unittest.TestCase):

    def test_앞_1536차원만_남기고_길이를_1로(self):
        out = vs.shorten([3.0, 4.0] + [0.0] * 3000, 2)
        self.assertEqual(len(out), 2)
        self.assertAlmostEqual(out[0], 0.6)
        self.assertAlmostEqual(math.sqrt(sum(x * x for x in out)), 1.0)

    def test_이미_짧으면_그대로_정규화만(self):
        self.assertEqual(vs.shorten([0.0, 2.0], 2), [0.0, 1.0])


class QueryTest(unittest.TestCase):

    def test_Chroma_조건을_BE_기간으로_바꿔_한_번_부른다(self):
        api = FakeApi()
        vs.BeVectorStore(api, VERSION).query_similar([1.0] * 3072, top_k=5, where=WHERE, allowed_org_ids=["1343", "1344"])

        path, body = api.posts[0]
        self.assertEqual(path, vs.SEARCH_PATH)
        self.assertEqual((body["period_from"], body["period_to"]), ("2026-09", "2026-10"))
        self.assertEqual(body["embedding_version"], VERSION)
        self.assertEqual(len(body["embedding"]), vs.DIMENSIONS)
        self.assertEqual(body["limit"], vs.MAX_RESULTS)

    def test_계정마다_분석과_같은_문서로_펼친다(self):
        records = vs.BeVectorStore(FakeApi(), VERSION).query_similar([1.0] * 1536, top_k=10, where=WHERE)

        self.assertEqual([r["id"] for r in records], ["reason-501-매출|제품", "reason-501-OPEX|광고", "reason-502-OPEX|광고"])
        first = records[0]
        self.assertEqual(first["document"], "추석 프로모션 정산")   # 최신 제출 원문(안 낸 글·정리본 제외)
        self.assertEqual(first["metadata"], {"org_id": "1343", "org_name": "조직B", "account_code": "매출|제품",
                                             "year_month": "2026-09", "approval_status": "APPROVED"})
        self.assertAlmostEqual(first["similarity"], 0.91)

    def test_계정·조직_조건과_top_k를_지킨다(self):
        where = {"$and": WHERE["$and"] + [{"account_code": {"$in": ["OPEX|광고"]}}]}
        records = vs.BeVectorStore(FakeApi(), VERSION).query_similar(
            [1.0] * 1536, top_k=1, where=where, allowed_org_ids=["1344"])
        self.assertEqual([r["id"] for r in records], ["reason-502-OPEX|광고"])

    def test_미승인을_열어_달라면_BE_검색을_쓰지_않는다(self):
        api = FakeApi()
        out = vs.BeVectorStore(api, VERSION).query_similar([1.0] * 1536, where=WHERE, include_unapproved=True,
                                                           unapproved_reason="EXPLANATION_VERIFICATION")
        self.assertEqual((out, api.posts), ([], []))

    def test_다른_조회는_비워_둔다(self):
        store = vs.BeVectorStore(FakeApi(), VERSION)
        self.assertEqual(store.get_by_year_month("2026-09", org_id="1343"), [])
        self.assertEqual(store.get_by_month_range("2026-09", "2026-10"), [])
        self.assertGreater(store.count(), 0)


class ProbeTest(unittest.TestCase):

    def test_BE가_답하면_쓴다(self):
        api = FakeApi(found=[])
        self.assertTrue(vs.available(api, VERSION))
        self.assertEqual(api.posts[0][1]["limit"], 1)

    def test_503이나_다른_오류면_쓰지_않는다(self):
        self.assertFalse(vs.available(FakeApi(error=ApiError(503, "VECTOR_SEARCH_UNAVAILABLE", "")), VERSION))
        self.assertFalse(vs.available(FakeApi(error=ApiError(403, "FORBIDDEN", "")), VERSION))
        self.assertFalse(vs.available(FakeApi(error=TimeoutError()), VERSION))


if __name__ == "__main__":
    unittest.main()
