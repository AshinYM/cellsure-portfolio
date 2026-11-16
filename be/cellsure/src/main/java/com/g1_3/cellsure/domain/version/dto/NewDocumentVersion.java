package com.g1_3.cellsure.domain.version.dto;

/**
 * 새 버전 생성 입력. 업로드(API-UP-03)가 원본 파일을 저장한 뒤 넘긴다.
 * 버전 번호·계보·시각은 서버가 정한다. uploaderId는 요청 본문이 아니라 인증 사용자에서 채운다(API 명세 1.1).
 */
public record NewDocumentVersion(
        Long ledgerId,
        Long templateId,
        Long fileAssetId,
        Long cycleTargetId,
        String uploadComment,
        Integer actualThroughMonth,
        Long uploaderId) {
}
