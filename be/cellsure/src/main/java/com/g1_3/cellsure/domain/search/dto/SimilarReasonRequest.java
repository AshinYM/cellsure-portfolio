package com.g1_3.cellsure.domain.search.dto;

import java.util.List;

/**
 * 유사 소명 검색. 질문 임베딩은 호출 쪽(AX)이 같은 embeddingVersion으로 만든다.
 * periodFrom·periodTo는 회차 수집월 YYYY-MM(둘 다 선택), organizationId는 선택, limit은 1~20(없으면 5).
 */
public record SimilarReasonRequest(
        List<Float> embedding,
        String embeddingVersion,
        String periodFrom,
        String periodTo,
        Long organizationId,
        Integer limit) {

    public SimilarReasonRequest {
        embedding = embedding == null ? null : List.copyOf(embedding);
    }
}
