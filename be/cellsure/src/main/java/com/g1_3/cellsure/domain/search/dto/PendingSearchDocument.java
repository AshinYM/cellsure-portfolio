package com.g1_3.cellsure.domain.search.dto;

/** 적재할 소명 개정(승인된 버전의 최신 제출 원문). 색인 작업(AX)이 임베딩을 만들어 SearchDocumentWrite로 돌려준다. */
public record PendingSearchDocument(
        Long reasonRevisionId,
        Long gapReasonId,
        Long approvalReviewEventId,
        String content,
        String contentSha256) {
}
