"""소명 원문과 사전 계산된 임베딩을 Chroma에 저장하고 조회한다.

4.6.2 (FR-M6-04 출처 각주 · FR-M6-08 열람 범위 · Q-T3 안 A):
- 메타데이터에 `approval_status`와 `yyyymm_int`를 함께 저장한다(기존 9키 보존).
- 기본 조회는 승인본(`APPROVED`) 전용이며, `include_unapproved=True`는 허용 사유
  (`VERSION_COMPARISON`·`EXPLANATION_VERIFICATION`)가 있을 때만 열고 `[미승인]`/`[반려]` 라벨을 붙인다.
- 모든 `where` 필터는 긍정 화이트리스트(`$in`·`$eq`·`$gte`·`$lte`)만 사용하며 `$ne`/`$nin`을 쓰지 않는다.
- 승인 상태가 없는 레코드·메타데이터는 미승인(`UNAPPROVED`)으로 본다(Fail-Closed).

호출 쪽(4.6.6 도구 래퍼)의 책임:
- `allowed_org_ids=None`은 조직 범위 제한 없음(전체)이다. 사용자 조회에는 항상 허용 조직을 넘긴다.
- `unapproved_reason`은 호출자가 선언하는 값이라 사용자 권한(`can_view_unapproved`) 검사는 호출 쪽에서 한다.
- 기존 영속 데이터(메타 9키)는 `approval_status`·`yyyymm_int`가 없어 어떤 조회에도 나오지 않는다.
  `upsert`로 다시 색인해야 보인다.
"""
from __future__ import annotations

import os
import re
from collections.abc import Collection, Mapping, Sequence
from pathlib import Path
from types import MappingProxyType
from typing import Any, Literal

from contracts import YEAR_MONTH_PATTERN, ApprovalStatus, ExplanationDoc, SheetType, TaggingResult

DEFAULT_PERSIST_DIR = Path(__file__).resolve().parent / ".chroma"
COLLECTION_NAME = "reason_explanations"
UnapprovedReason = Literal["NONE", "VERSION_COMPARISON", "EXPLANATION_VERIFICATION"]
VALID_UNAPPROVED_REASONS = frozenset({"VERSION_COMPARISON", "EXPLANATION_VERIFICATION"})
APPROVAL_LABELS: Mapping[ApprovalStatus, str] = MappingProxyType({
    ApprovalStatus.APPROVED: "",
    ApprovalStatus.UNAPPROVED: "[미승인]",
    ApprovalStatus.REJECTED: "[반려]",
})
MISSING_APPROVAL_STATUS = ApprovalStatus.UNAPPROVED  # 승인 상태가 없으면 미승인으로 본다(Fail-Closed)
_YEAR_MONTH_RE = re.compile(YEAR_MONTH_PATTERN)


def build_embed_text(doc: ExplanationDoc, tagging: TaggingResult) -> str:
    """안 C 평가 결과에 따라 시트·태그 프리픽스 없이 순수 원인구(cause_only)만 임베딩한다."""
    _ = doc
    return tagging.normalized_cause


def decode_raw_tags(raw_tags: str) -> list[str]:
    return raw_tags.split(",") if raw_tags else []


def to_yyyymm_int(year_month: str) -> int:
    """YYYY-MM 문자열을 정수 YYYYMM으로 변환한다(범위 필터용)."""
    if not isinstance(year_month, str) or not _YEAR_MONTH_RE.fullmatch(year_month):
        raise ValueError(f"유효한 연월(YYYY-MM) 형식이 아닙니다: {year_month!r}")
    return int(year_month[:4]) * 100 + int(year_month[5:])


def approval_status_label(status: ApprovalStatus | str) -> str:
    """승인 상태에 따른 표시 라벨을 반환한다(APPROVED='', UNAPPROVED='[미승인]', REJECTED='[반려]')."""
    return APPROVAL_LABELS[ApprovalStatus(status)]


def build_source_citation(
    record: Mapping[str, Any], *, evidence_quote: str | None = None,
) -> dict[str, str]:
    """출처 각주 표준 필드를 조립한다(doc_id·org_name·account_code·year_month·evidence_quote·approval_status)."""
    meta = record["metadata"]
    doc_id = str(record["id"])
    org_name = str(meta["org_name"])
    account_code = str(meta["account_code"])
    year_month = str(meta["year_month"])
    status = ApprovalStatus(meta.get("approval_status", MISSING_APPROVAL_STATUS.value))
    label = approval_status_label(status)
    quote =str(record.get("document", "")) if evidence_quote is None else evidence_quote
    prefix = f"{label} " if label else ""
    formatted = f"{prefix}[{doc_id} | {org_name} | {account_code} | {year_month}] {quote}".strip()
    return {
        "doc_id": doc_id,
        "org_name": org_name,
        "account_code": account_code,
        "year_month": year_month,
        "evidence_quote": quote,
        "approval_status": status.value,
        "status_label": label,
        "formatted": formatted,
    }


def format_source_citation(record: Mapping[str, Any], *, evidence_quote: str | None = None) -> str:
    """출처 각주를 단일 문자열로 포맷한다."""
    return build_source_citation(record, evidence_quote=evidence_quote)["formatted"]


def _allowed_approval_statuses(include_unapproved: bool, unapproved_reason: str) -> list[str]:
    if not include_unapproved:
        return [ApprovalStatus.APPROVED.value]
    if unapproved_reason not in VALID_UNAPPROVED_REASONS:
        raise ValueError(
            "미승인·반려본 조회는 허용된 사유(VERSION_COMPARISON 또는 EXPLANATION_VERIFICATION)가 필요합니다"
        )
    return [ApprovalStatus.APPROVED.value, ApprovalStatus.UNAPPROVED.value, ApprovalStatus.REJECTED.value]


def _normalize_allowed_orgs(allowed_org_ids: Collection[str] | None) -> frozenset[str] | None:
    """허용 조직 ID 집합을 만든다. None은 제한 없음, 빈 집합은 전부 차단이다. 문자열은 글자 단위로 쪼개지므로 거부한다."""
    if allowed_org_ids is None:
        return None
    if isinstance(allowed_org_ids, (str, bytes)):
        raise TypeError("allowed_org_ids는 문자열이 아니라 조직 ID의 컬렉션이어야 합니다")
    return frozenset(org for org in allowed_org_ids if org)


def _build_where(
    base_filters: Sequence[dict[str, Any]],
    *,
    include_unapproved: bool,
    unapproved_reason: str,
    allowed_org_ids: Collection[str] | None = None,
) -> dict[str, Any] | None:
    """긍정 화이트리스트($in·$eq·$gte·$lte) 전용 Chroma where 절을 생성한다. 허용 조직이 비면 None(Fail-Closed)."""
    statuses = _allowed_approval_statuses(include_unapproved, unapproved_reason)
    filters = list(base_filters)
    allowed = _normalize_allowed_orgs(allowed_org_ids)
    if allowed is not None:
        if not allowed:
            return None
        filters.append({"org_id": {"$in": sorted(allowed)}})
    filters.append({"approval_status": {"$in": statuses}})
    return {"$and": filters} if len(filters) > 1 else filters[0]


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
        "approval_status": meta.approval_status.value,
        "yyyymm_int": to_yyyymm_int(meta.year_month),
    }


def _decode_metadata(metadata: dict) -> dict:
    return {**metadata, "raw_tags": decode_raw_tags(metadata["raw_tags"])}


def _format_record(doc_id: str, document: str, metadata: dict, *, extra: Mapping[str, Any]) -> dict[str, Any]:
    decoded = _decode_metadata(metadata)
    status = decoded.get("approval_status", MISSING_APPROVAL_STATUS.value)
    record: dict[str, Any] = {
        "id": doc_id,
        **extra,
        "document": document,
        "metadata": decoded,
        "approval_label": approval_status_label(status),
    }
    return {**record, "citation": format_source_citation(record)}


def _org_permitted(org_id: str | None, allowed_org_ids: Collection[str] | None) -> bool:
    allowed = _normalize_allowed_orgs(allowed_org_ids)
    if allowed is None:
        return True
    return bool(allowed) and (org_id is None or org_id in allowed)


class ReasonVectorStore:
    def __init__(self, persist_dir: str | Path | None = None) -> None:
        if persist_dir is None:
            persist_dir = os.getenv("CHROMA_PERSIST_DIR") or DEFAULT_PERSIST_DIR
        # chromadb가 없는 실행 이미지(AX)에서도 이 모듈의 상수·함수는 쓰이므로 저장소를 만들 때만 불러온다.
        import chromadb
        from chromadb.config import Settings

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

    def _get_with_where(self, where: dict[str, Any] | None) -> list[dict]:
        if where is None:
            return []
        result = self._collection.get(where=where, include=["embeddings", "documents", "metadatas"])
        return [
            _format_record(doc_id, document, metadata, extra={"embedding": embedding.tolist()})
            for doc_id, embedding, document, metadata in zip(
                result["ids"], result["embeddings"], result["documents"], result["metadatas"],
            )
        ]

    def get_by_year_month(
        self,
        year_month: str,
        *,
        org_id: str | None = None,
        sheet_type: SheetType | None = None,
        allowed_org_ids: Collection[str] | None = None,
        include_unapproved: bool = False,
        unapproved_reason: UnapprovedReason = "NONE",
    ) -> list[dict]:
        to_yyyymm_int(year_month)
        # 열람 사유 검증은 조직 범위 판단보다 먼저 한다(권한 밖 조회여도 잘못된 사유는 같은 오류로 알린다)
        _allowed_approval_statuses(include_unapproved, unapproved_reason)
        if not _org_permitted(org_id, allowed_org_ids):
            return []
        filters: list[dict[str, Any]] = [{"year_month": year_month}]
        if org_id is not None:
            filters.append({"org_id": org_id})
        if sheet_type is not None:
            filters.append({"sheet_type": sheet_type.value})
        where = _build_where(
            filters,
            include_unapproved=include_unapproved,
            unapproved_reason=unapproved_reason,
            allowed_org_ids=allowed_org_ids if org_id is None else None,
        )
        return self._get_with_where(where)

    def get_by_month_range(
        self,
        year_month_from: str,
        year_month_to: str,
        *,
        org_id: str | None = None,
        account_code: str | None = None,
        sheet_type: SheetType | None = None,
        allowed_org_ids: Collection[str] | None = None,
        include_unapproved: bool = False,
        unapproved_reason: UnapprovedReason = "NONE",
    ) -> list[dict]:
        start_ym, end_ym = to_yyyymm_int(year_month_from), to_yyyymm_int(year_month_to)
        if start_ym > end_ym:
            raise ValueError(f"시작 연월({year_month_from})이 종료 연월({year_month_to})보다 클 수 없습니다")
        _allowed_approval_statuses(include_unapproved, unapproved_reason)
        if not _org_permitted(org_id, allowed_org_ids):
            return []
        filters: list[dict[str, Any]] = [{"yyyymm_int": {"$gte": start_ym}}, {"yyyymm_int": {"$lte": end_ym}}]
        if org_id is not None:
            filters.append({"org_id": org_id})
        if account_code is not None:
            filters.append({"account_code": account_code})
        if sheet_type is not None:
            filters.append({"sheet_type": sheet_type.value})
        where = _build_where(
            filters,
            include_unapproved=include_unapproved,
            unapproved_reason=unapproved_reason,
            allowed_org_ids=allowed_org_ids if org_id is None else None,
        )
        return self._get_with_where(where)

    def query_similar(
        self,
        query_embedding: Sequence[float],
        *,
        top_k: int = 5,
        where: dict | None = None,
        allowed_org_ids: Collection[str] | None = None,
        include_unapproved: bool = False,
        unapproved_reason: UnapprovedReason = "NONE",
    ) -> list[dict]:
        effective_where = _build_where(
            [where] if where is not None else [],
            include_unapproved=include_unapproved,
            unapproved_reason=unapproved_reason,
            allowed_org_ids=allowed_org_ids,
        )
        if effective_where is None:
            return []
        result = self._collection.query(
            query_embeddings=[list(query_embedding)],
            n_results=top_k,
            where=effective_where,
            include=["distances", "documents", "metadatas"],
        )
        return [
            _format_record(
                doc_id,
                document,
                metadata,
                extra={"distance": distance, "similarity": 1.0 - distance},
            )
            for doc_id, document, metadata, distance in zip(
                result["ids"][0], result["documents"][0], result["metadatas"][0], result["distances"][0],
            )
        ]

    def count(self) -> int:
        return self._collection.count()
