package com.g1_3.cellsure.global.error;

/**
 * 오류 응답 error.details 한 건. 오류 코드마다 모양이 다르다(OpenAPI ErrorBody).
 * 직렬화는 실제 record의 필드를 그대로 내보낸다.
 */
public sealed interface ErrorDetail permits ErrorDetail.UploadBlock, ErrorDetail.MissingReason, ErrorDetail.CycleClosed {

    /** 마감된 회차의 쓰기를 막은 이유(PingPong 계약 B, 11/27 PM). reason은 CYCLE_CLOSED다. */
    record CycleClosed(String reason) implements ErrorDetail {
    }

    /**
     * UPLOAD_BLOCKED의 형식 오류 위치(OpenAPI UploadBlockDetail). sheet·cell은 파일 전체에 대한 사유면 null이다.
     * message에는 사용자가 올린 파일의 값만 담고 다른 원문은 넣지 않는다.
     */
    record UploadBlock(String issueType, String sheet, String cell, String message) implements ErrorDetail {
    }

    /** REASON_INCOMPLETE에서 소명이 연결되지 않은 기준 초과 갭(OpenAPI MissingReasonDetail). */
    record MissingReason(Long gapCellId) implements ErrorDetail {
    }
}
