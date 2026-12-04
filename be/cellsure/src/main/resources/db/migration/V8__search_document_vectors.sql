-- 12/4 RAG 2단계(WBS 4.6.1, FR-M6-03): ERD search_documents가 가리키는 벡터를 Postgres에 둔다.
-- search_documents는 V1 그대로(어느 소명 개정·승인 사건에서 왔는지, 임베딩 버전, 색인 상태).
-- 이 표가 "Vector DB" 자리다. 열쇠는 search_documents.search_document_vector_document_key.
-- 벡터는 real[]로 둔다. pgvector(vector 타입)가 없는 DB(개발·CI의 postgres:17, 확장 전 RDS)에서도 이 마이그레이션이 돈다.
-- 검색할 때만 search_document_vector::vector로 바꿔 pgvector가 거리를 계산한다(확장이 없으면 BE가 503으로 알린다).
-- 색인(HNSW)은 확장이 보장된 뒤 별도 마이그레이션으로 건다(차원 1,536은 vector 색인 한도 2,000 안).
CREATE TABLE search_document_vectors (
    search_document_vector_document_key text        PRIMARY KEY
        REFERENCES search_documents (search_document_vector_document_key),
    search_document_vector              real[]      NOT NULL,
    search_document_vector_updated_at   timestamptz NOT NULL DEFAULT now(),
    CHECK (cardinality(search_document_vector) > 0)
);

-- 같은 소명 개정·임베딩 버전의 검색 문서를 찾는 길(적재 대상 고르기)
CREATE INDEX ON search_documents (reason_revision_id, search_document_embedding_version);
