"""소명 원문과 사전 계산된 임베딩을 Chroma에 저장하고 조회한다."""
from __future__ import annotations

import os
from collections.abc import Sequence
from pathlib import Path

import chromadb
from chromadb.config import Settings

from contracts import ExplanationDoc, SheetType, TaggingResult

DEFAULT_PERSIST_DIR = Path(__file__).resolve().parent / ".chroma"
COLLECTION_NAME = "reason_explanations"


def build_embed_text(doc: ExplanationDoc, tagging: TaggingResult) -> str:
    """안 C 평가 결과에 따라 시트·태그 프리픽스 없이 순수 원인구(cause_only)만 임베딩한다."""
    _ = doc
    return tagging.normalized_cause


def decode_raw_tags(raw_tags: str) -> list[str]:
    return raw_tags.split(",") if raw_tags else []


def _encode_metadata(doc: ExplanationDoc, tagging: TaggingResult) -> dict[str, str | int]:
    if doc.doc_id != tagging.doc_id:
        raise ValueError("문서와 태깅의 doc_id가 일치해야 합니다")
    meta = doc.metadata
    if any("," in tag for tag in meta.tags):
        raise ValueError("원본 태그에는 쉼표를 사용할 수 없습니다")
    return {
        "org_id": meta.org_id,
        "org_name": meta.org_name,
        "account_code": meta.account_code,
        "sheet_type": meta.sheet_type.value,
        "year_month": meta.year_month,
        "gap_amount": meta.gap_amount,
        "raw_tags": ",".join(meta.tags),
        "primary_tag": tagging.primary_tag.value,
        "impact_nature": tagging.impact_nature.value,
    }


def _decode_metadata(metadata: dict) -> dict:
    return {**metadata, "raw_tags": decode_raw_tags(metadata["raw_tags"])}


class ReasonVectorStore:
    def __init__(self, persist_dir: str | Path | None = None) -> None:
        if persist_dir is None:
            persist_dir = os.getenv("CHROMA_PERSIST_DIR") or DEFAULT_PERSIST_DIR
        client = chromadb.PersistentClient(
            path=str(persist_dir), settings=Settings(_env_file=None, anonymized_telemetry=False),
        )
        self._collection = client.get_or_create_collection(
            name=COLLECTION_NAME,
            configuration={"hnsw": {"space": "cosine"}},
            embedding_function=None,
        )
        if (self._collection.configuration_json.get("hnsw") or {}).get("space") != "cosine":
            raise ValueError("소명 컬렉션의 거리 기준은 cosine이어야 합니다")

    def upsert(
        self,
        docs: Sequence[ExplanationDoc],
        taggings: Sequence[TaggingResult],
        embeddings: Sequence[Sequence[float]],
    ) -> int:
        if len(docs) != len(taggings) or len(docs) != len(embeddings):
            raise ValueError("문서, 태깅, 임베딩의 길이가 일치해야 합니다")
        if len(docs) == 0:
            return 0

        self._collection.upsert(
            ids=[doc.doc_id for doc in docs],
            documents=[doc.text for doc in docs],
            metadatas=[_encode_metadata(doc, tagging) for doc, tagging in zip(docs, taggings)],
            embeddings=[list(embedding) for embedding in embeddings],
        )
        return len(docs)

    def get_by_year_month(
        self, year_month: str, *, org_id: str | None = None, sheet_type: SheetType | None = None,
    ) -> list[dict]:
        filters = [{"year_month": year_month}]
        if org_id is not None:
            filters.append({"org_id": org_id})
        if sheet_type is not None:
            filters.append({"sheet_type": sheet_type.value})
        result = self._collection.get(
            where={"$and": filters} if len(filters) > 1 else filters[0],
            include=["embeddings", "documents", "metadatas"],
        )
        return [
            {"id": doc_id, "embedding": embedding.tolist(), "document": document,
             "metadata": _decode_metadata(metadata)}
            for doc_id, embedding, document, metadata in zip(
                result["ids"], result["embeddings"], result["documents"], result["metadatas"],
            )
        ]

    def query_similar(
        self, query_embedding: Sequence[float], *, top_k: int = 5, where: dict | None = None,
    ) -> list[dict]:
        result = self._collection.query(
            query_embeddings=[list(query_embedding)], n_results=top_k, where=where,
            include=["distances", "documents", "metadatas"],
        )
        return [
            {"id": doc_id, "document": document, "metadata": _decode_metadata(metadata),
             "distance": distance, "similarity": 1.0 - distance}
            for doc_id, document, metadata, distance in zip(
                result["ids"][0], result["documents"][0], result["metadatas"][0], result["distances"][0],
            )
        ]

    def count(self) -> int:
        return self._collection.count()
