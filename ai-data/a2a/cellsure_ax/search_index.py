"""RAG 3단계(12/4): 검색 문서 색인 작업. BE의 적재 대상 소명(승인된 버전의 최신 제출 원문)을 임베딩해 저장한다.

  GET /search-documents/pending → Gateway /v1/embeddings(dimensions=1536, 한 번에) → PUT /search-documents

- 실행 전용 서비스 키(AX_RUN_SERVICE_KEY)로 부른다. 사용자를 대신하지 않는다(BE ServiceDelegationFilter)
- run-worker 안에서 AX_SEARCH_INDEX=on일 때만 돈다(agent_runs.__main__). 새 배포 단위를 만들지 않는다
- 임베딩 버전 = 실제 모델@차원(예: text-embedding-3-large@1536). 모델을 바꾸면 BE가 전부 다시 내준다
- 묶음 저장이 409(그사이 본문이 바뀜·승인 철회)면 하나씩 다시 저장하고 그 건만 건너뛴다. 다음 주기에 다시 내준다
- 로그에는 건수·토큰만 남긴다(본문을 남기지 않는다, obs 규칙)
"""

import asyncio
import os
from urllib.error import URLError
from urllib.parse import urlencode

from . import llm, obs
from .cellsure_api import BASE_URL, ApiError, ServiceKeyApi

FLAG = "AX_SEARCH_INDEX"
DIMENSIONS = 1536
DEFAULT_EXTERNAL_MODEL = "text-embedding-3-large"   # Gateway DEFAULT_EMBEDDING_MODEL과 같다
GATEWAY_ALIAS = "ax-embedding"
BATCH = 50
INTERVAL_SECONDS = 60


def enabled(env=os.environ):
    return env.get(FLAG, "").strip().lower() in ("1", "on", "true")


def embedding_version(env=os.environ):
    return f"{env.get('AX_EMBEDDING_MODEL_EXTERNAL') or DEFAULT_EXTERNAL_MODEL}@{DIMENSIONS}"


def embedding_model(env=os.environ):
    """Gateway로 보낼 모델 이름. Gateway를 쓰면 별칭, 직접이면 실제 이름."""
    return env.get("AX_EMBEDDING_MODEL") or (GATEWAY_ALIAS if llm.base_url(env) else DEFAULT_EXTERNAL_MODEL)


class SearchIndexApi(ServiceKeyApi):
    def __init__(self, service_key, base_url=BASE_URL):
        if not service_key:
            raise SystemExit("AX_RUN_SERVICE_KEY가 필요합니다.")
        super().__init__(service_key, base_url)


class SearchIndexer:

    def __init__(self, api, client, model, version):
        self.api, self.client, self.model, self.version = api, client, model, version

    async def run_once(self, limit=BATCH):
        query = urlencode({"embedding_version": self.version, "limit": limit})
        items = await asyncio.to_thread(self.api._send, "GET", "/search-documents/pending?" + query)
        counts = {"pending": len(items), "saved": 0, "skipped": 0, "tokens": 0}
        if not items:
            return counts
        response = await self.client.embeddings.create(model=self.model, input=[i["content"] for i in items],
                                                       dimensions=DIMENSIONS)
        counts["tokens"] = getattr(response.usage, "prompt_tokens", 0)
        vectors = [d.embedding for d in sorted(response.data, key=lambda d: d.index)]
        documents = [{"reason_revision_id": i["reason_revision_id"], "embedding_version": self.version,
                      "content_sha256": i["content_sha256"], "embedding": v} for i, v in zip(items, vectors)]
        try:
            await asyncio.to_thread(self.api._send, "PUT", "/search-documents", {"documents": documents})
            counts["saved"] = len(documents)
        except ApiError as error:
            if error.status != 409:
                raise
            for document in documents:   # 한 건이 바뀌었다고 묶음 전체를 버리지 않는다
                try:
                    await asyncio.to_thread(self.api._send, "PUT", "/search-documents", {"documents": [document]})
                    counts["saved"] += 1
                except ApiError as one:
                    if one.status != 409:
                        raise
                    counts["skipped"] += 1
        return counts


def build_indexer(env=os.environ):
    api = SearchIndexApi(env.get("AX_RUN_SERVICE_KEY"), env.get("CELLSURE_API", BASE_URL))
    return SearchIndexer(api, llm.make_client(env), embedding_model(env), embedding_version(env))


async def loop(indexer, interval=INTERVAL_SECONDS):
    while True:
        try:
            counts = await indexer.run_once()
            if counts["pending"]:
                obs.log("run-worker", "search_index", **counts)
        except (ApiError, URLError, TimeoutError, OSError, ValueError) as error:
            obs.log("run-worker", "search_index_failed", level="warning", error=type(error).__name__,
                    status=getattr(error, "status", None))
        except Exception as error:   # 모델 오류 등. 색인이 멈춰도 실행 워커는 계속 돈다
            obs.log("run-worker", "search_index_failed", level="warning", error=type(error).__name__)
        await asyncio.sleep(interval)
