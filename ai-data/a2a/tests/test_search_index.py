"""RAG 3단계(12/4): 색인 작업. 승인된 소명을 받아 Gateway로 임베딩하고 BE에 저장한다. BE·모델은 가짜."""

import asyncio
import types
import unittest

from cellsure_ax import search_index as si
from cellsure_ax.cellsure_api import ApiError

VERSION = "text-embedding-3-large@1536"


def pending(n):
    return [{"reason_revision_id": str(i), "gap_reason_id": str(100 + i), "approval_review_event_id": "9",
             "content": f"소명 {i}", "content_sha256": f"{i:064d}"} for i in range(1, n + 1)]


class FakeApi:
    def __init__(self, items, conflict_ids=()):
        self.items, self.conflict_ids, self.gets, self.puts = items, set(conflict_ids), [], []

    def _send(self, method, path, body=None):
        if method == "GET":
            self.gets.append(path)
            return self.items
        self.puts.append(body)
        ids = {d["reason_revision_id"] for d in body["documents"]}
        if ids & self.conflict_ids:
            raise ApiError(409, "CONFLICT", "본문이 바뀌었습니다")
        return {"saved": len(ids)}


class FakeEmbeddings:
    def __init__(self):
        self.calls = []

    async def create(self, **kw):
        self.calls.append(kw)
        data = [types.SimpleNamespace(index=i, embedding=[0.1] * kw["dimensions"]) for i in range(len(kw["input"]))]
        return types.SimpleNamespace(data=data, usage=types.SimpleNamespace(prompt_tokens=12))


def run_once(api, embeddings=None):
    embeddings = embeddings or FakeEmbeddings()
    client = types.SimpleNamespace(embeddings=embeddings)
    indexer = si.SearchIndexer(si.SearchIndexApi.__new__(si.SearchIndexApi), client, "ax-embedding", VERSION)
    indexer.api = api
    return asyncio.run(indexer.run_once(limit=50)), embeddings


class IndexTest(unittest.TestCase):

    def test_적재할_소명을_한_번에_임베딩해_저장한다(self):
        api = FakeApi(pending(3))
        counts, embeddings = run_once(api)

        self.assertEqual(counts, {"pending": 3, "saved": 3, "skipped": 0, "tokens": 12})
        call = embeddings.calls[0]
        self.assertEqual((call["model"], call["dimensions"]), ("ax-embedding", si.DIMENSIONS))
        self.assertEqual(call["input"], ["소명 1", "소명 2", "소명 3"])
        self.assertIn("embedding_version=text-embedding-3-large%401536", api.gets[0])
        saved = api.puts[0]["documents"]
        self.assertEqual(saved[0]["embedding_version"], VERSION)
        self.assertEqual(saved[0]["content_sha256"], f"{1:064d}")
        self.assertEqual(len(saved[0]["embedding"]), si.DIMENSIONS)

    def test_적재할_것이_없으면_모델을_부르지_않는다(self):
        counts, embeddings = run_once(FakeApi([]))
        self.assertEqual(counts["pending"], 0)
        self.assertEqual(embeddings.calls, [])

    def test_본문이_바뀐_건만_빼고_하나씩_다시_저장한다(self):
        api = FakeApi(pending(3), conflict_ids={"2"})
        counts, _ = run_once(api)

        self.assertEqual((counts["saved"], counts["skipped"]), (2, 1))
        self.assertEqual(len(api.puts), 1 + 3)   # 묶음 1번 실패 → 하나씩 3번


class FlagTest(unittest.TestCase):

    def test_플래그가_켜져야_돈다(self):
        self.assertFalse(si.enabled({}))
        self.assertTrue(si.enabled({si.FLAG: "on"}))

    def test_임베딩_버전은_실제_모델과_차원(self):
        self.assertEqual(si.embedding_version({}), "text-embedding-3-large@1536")
        self.assertEqual(si.embedding_version({"AX_EMBEDDING_MODEL_EXTERNAL": "m"}), "m@1536")


if __name__ == "__main__":
    unittest.main()
