package com.g1_3.cellsure.domain.search.dto;

import com.g1_3.cellsure.domain.reason.dto.ReasonView;

/** 비슷한 소명 한 건. score는 코사인 유사도(1에 가까울수록 비슷). reason은 소명 모아 보기(API-GP-06)와 같은 모양이다. */
public record SimilarReasonResponse(
        double score,
        Long searchDocumentId,
        Long collectionCycleId,
        String collectionMonth,
        Long organizationId,
        String organizationName,
        ReasonView reason) {
}
