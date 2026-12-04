"""RAG 3단계(12/4): 분석 QnA의 reason_searcher 자리에 BE 유사 소명 검색을 붙이는 검색 함수. BE는 가짜."""

import importlib
import math
import types
import unittest
from unittest import mock

from cellsure_ax import qna_bridge as qb, vector_search as vs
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


ORGS = ("1343", "1344")
VEC = [1.0] * 3072


def search(api, **kwargs):
    args = {"query_embedding": VEC, "org_ids": ORGS, "year_month_from": "2026-09", "year_month_to": "2026-10",
            "account_codes": None, "top_k": 5}
    return vs.make_searcher(api, VERSION)(**{**args, **kwargs})


class ShortenTest(unittest.TestCase):

    def test_앞_1536차원만_남기고_길이를_1로(self):
        out = vs.shorten([3.0, 4.0] + [0.0] * 3000, 2)
        self.assertEqual(len(out), 2)
        self.assertAlmostEqual(out[0], 0.6)
        self.assertAlmostEqual(math.sqrt(sum(x * x for x in out)), 1.0)

    def test_이미_짧으면_그대로_정규화만(self):
        self.assertEqual(vs.shorten([0.0, 2.0], 2), [0.0, 1.0])


class RequestTest(unittest.TestCase):

    def test_분석_인자를_BE_필드로_바꿔_한_번_부른다(self):
        api = FakeApi()
        search(api, account_codes=frozenset({"매출|제품", "OPEX|광고"}))

        path, body = api.posts[0]
        self.assertEqual(path, vs.SEARCH_PATH)
        self.assertEqual(body["organization_ids"], [1343, 1344])
        self.assertEqual(body["account_keys"], ["OPEX|광고", "매출|제품"])
        self.assertEqual((body["period_from"], body["period_to"]), ("2026-09", "2026-10"))
        self.assertEqual(body["embedding_version"], VERSION)
        self.assertEqual(len(body["embedding"]), vs.DIMENSIONS)
        self.assertAlmostEqual(math.sqrt(sum(x * x for x in body["embedding"])), 1.0)
        self.assertEqual(body["limit"], 5)

    def test_조직_ID는_중복을_빼고_숫자가_아닌_값은_버린다(self):
        api = FakeApi()
        search(api, org_ids=("1343", " 1343 ", "ORG_01", "1344"))
        self.assertEqual(api.posts[0][1]["organization_ids"], [1343, 1344])

    def test_BE가_거절할_조직_ID는_버린다(self):
        long_max = (1 << 63) - 1
        for bad in ("²", "٣", "-1", "0", str(long_max + 1)):   # 위첨자·아랍 숫자·음수·0·Long 초과
            api = FakeApi()
            self.assertEqual(search(api, org_ids=(bad,)), [], bad)
            self.assertEqual(api.posts, [], bad)
        api = FakeApi()
        search(api, org_ids=("²", str(long_max)))
        self.assertEqual(api.posts[0][1]["organization_ids"], [long_max])

    def test_계정_조건이_None이거나_비면_필드를_보내지_않는다(self):
        for accounts in (None, frozenset(), frozenset({"", "  "})):
            api = FakeApi()
            search(api, account_codes=accounts)
            self.assertNotIn("account_keys", api.posts[0][1], accounts)

    def test_조직_조건이_비면_필드를_보내지_않는다(self):
        api = FakeApi()
        search(api, org_ids=())
        self.assertNotIn("organization_ids", api.posts[0][1])

    def test_숫자_조직이_하나도_없으면_BE를_부르지_않고_빈_결과(self):
        api = FakeApi()
        self.assertEqual(search(api, org_ids=("ORG_01",)), [])
        self.assertEqual(api.posts, [])

    def test_영벡터면_BE를_부르지_않고_빈_결과(self):
        api = FakeApi()
        self.assertEqual(search(api, query_embedding=[0.0] * 3072), [])
        self.assertEqual(api.posts, [])

    def test_limit은_top_k를_20으로_제한한다(self):
        for top_k, expected in ((1, 1), (7, 7), (99, vs.MAX_RESULTS)):
            api = FakeApi()
            search(api, top_k=top_k)
            self.assertEqual(api.posts[0][1]["limit"], expected)


class ResultTest(unittest.TestCase):

    def test_계정마다_분석과_같은_문서로_펼친다(self):
        records = search(FakeApi(), top_k=10)

        self.assertEqual([r["id"] for r in records], ["reason-501-매출|제품", "reason-501-OPEX|광고", "reason-502-OPEX|광고"])
        first = records[0]
        self.assertEqual(first["document"], "추석 프로모션 정산")   # 최신 제출 원문(안 낸 글·정리본 제외)
        self.assertEqual(first["metadata"], {"org_id": "1343", "org_name": "조직B", "account_code": "매출|제품",
                                             "year_month": "2026-09", "approval_status": "APPROVED"})
        self.assertAlmostEqual(first["similarity"], 0.91)

    def test_여러_계정이_묶인_소명에서_조건_밖_계정_행은_뺀다(self):
        records = search(FakeApi(), account_codes=frozenset({"OPEX|광고"}), top_k=10)
        self.assertEqual([r["id"] for r in records], ["reason-501-OPEX|광고", "reason-502-OPEX|광고"])

    def test_조직_조건_밖_행은_뺀다(self):
        records = search(FakeApi(), org_ids=("1344",), top_k=10)
        self.assertEqual([r["id"] for r in records], ["reason-502-OPEX|광고"])

    def test_수집월이_없는_결과는_뺀다(self):
        found = [{**FOUND[0], "collection_month": m} for m in (None, "")] + [FOUND[1]]
        self.assertEqual([r["id"] for r in search(FakeApi(found=found), top_k=10)], ["reason-502-OPEX|광고"])

    def test_top_k가_0_이하면_BE를_부르지_않고_빈_결과(self):
        for top_k in (0, -1):
            api = FakeApi()
            self.assertEqual(search(api, top_k=top_k), [], top_k)
            self.assertEqual(api.posts, [], top_k)

    def test_top_k로_자른다(self):
        self.assertEqual(len(search(FakeApi(), top_k=1)), 1)


class ErrorTest(unittest.TestCase):

    def test_BE_오류는_삼키지_않고_올린다(self):
        # 폴백(인메모리 검색)은 분석 tier2_tools가 맡는다
        for error in (ApiError(503, "VECTOR_SEARCH_UNAVAILABLE", ""), ApiError(403, "FORBIDDEN", ""), TimeoutError(),
                      OSError("연결 끊김")):
            with mock.patch.object(vs.obs, "log"), self.assertRaises(type(error)):
                search(FakeApi(error=error))

    def test_올리기_전에_상태와_코드를_운영_로그로_남긴다(self):
        for error, status, code in ((ApiError(503, "VECTOR_SEARCH_UNAVAILABLE", ""), 503, "VECTOR_SEARCH_UNAVAILABLE"),
                                    (ApiError(403, "FORBIDDEN", ""), 403, "FORBIDDEN"),
                                    (TimeoutError(), None, None)):
            with mock.patch.object(vs.obs, "log") as log, self.assertRaises(type(error)):
                search(FakeApi(error=error))
            log.assert_called_once_with("run-worker", "vector_search_failed", level="warning", status=status,
                                        code=code, error=type(error).__name__)

    def test_성공하면_로그를_남기지_않는다(self):
        with mock.patch.object(vs.obs, "log") as log:
            search(FakeApi())
        log.assert_not_called()


class AnalysisIntegrationTest(unittest.TestCase):
    """실제 분석 build_qna_tools와 연결: BE 503이면 인메모리 단어 검색으로 폴백하고, BE 결과는 분석 사후 필터를 거쳐 쓰인다."""

    def setUp(self):
        try:
            _, self.service, self.llm_client = qb.load_analysis({})
            self.tools_module = importlib.import_module("qna.tools")
            self.contracts = importlib.import_module("contracts")
            self.schemas = importlib.import_module("qna.schemas")
        except ImportError as error:
            self.skipTest(f"분석 코드 의존성 없음: {error}")

    def build(self, api):
        c = self.contracts
        doc = c.ExplanationDoc(doc_id="DOC-MEM-1", text="신규 프로모션 집행으로 판촉비 증가", metadata=c.ExplanationMeta(
            org_id="1343", org_name="조직B", account_code="OPEX|광고", sheet_type=c.SheetType.OPEX,
            year_month="2026-09", gap_amount=3_000_000, tags=[], approval_status=c.ApprovalStatus.APPROVED))
        embedder = types.SimpleNamespace(embed_texts=lambda texts: [VEC for _ in texts])
        tools = self.tools_module.build_qna_tools(explanations=[doc], llm_client=embedder,
                                                  reason_searcher=vs.make_searcher(api, VERSION))
        ctx = self.schemas.QnARequestContext(
            user_query="광고비 원인", allowed_org_ids=frozenset({"1343"}), base_version_id="v1",
            requested_org_ids=("1343",), requested_year_months=("2026-09",), can_view_unapproved=False)
        args = {"query_text": "프로모션", "org_ids": ["1343"], "year_month_from": "2026-09",
                "year_month_to": "2026-09", "account_codes": ["OPEX|광고"]}
        return tools["search_explanations_and_issues"](args, ctx)

    def test_BE_503이면_인메모리_검색으로_폴백한다(self):
        api = FakeApi(error=ApiError(503, "VECTOR_SEARCH_UNAVAILABLE", ""))
        res = self.build(api)
        self.assertEqual([d.doc_id for d in res.evidence_docs], ["DOC-MEM-1"])
        self.assertEqual(len(api.posts), 1)

    def test_BE_결과는_분석_사후_필터를_거쳐_쓰인다(self):
        res = self.build(FakeApi())
        self.assertEqual([d.doc_id for d in res.evidence_docs], ["reason-501-OPEX|광고"])


if __name__ == "__main__":
    unittest.main()
