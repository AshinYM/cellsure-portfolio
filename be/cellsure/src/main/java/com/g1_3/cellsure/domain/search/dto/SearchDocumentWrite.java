package com.g1_3.cellsure.domain.search.dto;

import java.util.List;

/**
 * 색인 작업이 만든 임베딩 한 건. contentSha256은 임베딩한 본문의 해시다(그사이 본문이 바뀌었으면 거절).
 * embeddingVersion은 모델과 차원(예: text-embedding-3-large@1536). 바뀌면 다시 적재한다.
 */
public record SearchDocumentWrite(
        Long reasonRevisionId,
        String embeddingVersion,
        String contentSha256,
        List<Float> embedding) {

    public SearchDocumentWrite {
        embedding = embedding == null ? null : List.copyOf(embedding);
    }
}
