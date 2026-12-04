package com.g1_3.cellsure.domain.search.repository;

import java.time.LocalDate;
import java.util.List;
import java.util.Optional;

import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

import com.g1_3.cellsure.domain.search.dto.PendingSearchDocument;

/**
 * 검색 문서 적재·유사 검색(ERD search_documents + V8 search_document_vectors). SQL은
 * resources/mapper/search/SearchDocumentRepository.xml에 있다. 벡터는 '{…}' 글로 넘겨 real[]·vector로 바꾼다.
 */
@Mapper
public interface SearchDocumentRepository {

    /** DB에 pgvector 확장이 켜져 있는가 */
    boolean vectorAvailable();

    List<PendingSearchDocument> findPending(@Param("version") String embeddingVersion, @Param("limit") int limit);

    /** 지금도 적재 대상인 소명 개정 하나(승인된 버전의 최신 제출 원문). 아니면 비어 있다 */
    Optional<PendingSearchDocument> findIndexable(@Param("reasonRevisionId") long reasonRevisionId);

    void upsertDocument(@Param("reasonRevisionId") long reasonRevisionId,
            @Param("approvalReviewEventId") long approvalReviewEventId, @Param("key") String key,
            @Param("version") String embeddingVersion);

    void upsertVector(@Param("key") String key, @Param("vector") String vectorLiteral);

    List<SimilarRow> findSimilar(@Param("vector") String vectorLiteral, @Param("version") String embeddingVersion,
            @Param("from") LocalDate fromMonth, @Param("to") LocalDate toMonth,
            @Param("organizationIds") List<Long> organizationIds, @Param("accountKeys") List<String> accountKeys,
            @Param("limit") int limit);

    record SimilarRow(Long searchDocumentId, Long gapReasonId, Long collectionCycleId, String collectionMonth,
            Long organizationId, String organizationName, Double score) {
    }
}
