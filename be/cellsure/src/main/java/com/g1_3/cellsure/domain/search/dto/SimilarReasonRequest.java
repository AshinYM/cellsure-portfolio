package com.g1_3.cellsure.domain.search.dto;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/**
 * 유사 소명 검색. 질문 임베딩은 호출 쪽(AX)이 같은 embeddingVersion으로 만든다.
 * periodFrom·periodTo는 회차 수집월 YYYY-MM(둘 다 선택), limit은 1~20(없으면 5).
 * 조직·계정 필터는 모두 선택이고 SQL에서 순위·limit 전에 적용한다. organizationId(단건, 기존 호환)와
 * organizationIds(여러 건)는 합쳐 쓴다. accountKeys는 소명이 묶인 갭 셀의 계정 키다.
 * 필터 목록의 null 원소는 서비스에서 400으로 거절하므로 여기서는 그대로 복사한다(List.copyOf는 null에 NPE).
 */
public record SimilarReasonRequest(
        List<Float> embedding,
        String embeddingVersion,
        String periodFrom,
        String periodTo,
        Long organizationId,
        Integer limit,
        List<Long> organizationIds,
        List<String> accountKeys) {

    public SimilarReasonRequest {
        embedding = embedding == null ? null : List.copyOf(embedding);
        organizationIds = organizationIds == null ? null : Collections.unmodifiableList(new ArrayList<>(organizationIds));
        accountKeys = accountKeys == null ? null : Collections.unmodifiableList(new ArrayList<>(accountKeys));
    }
}
