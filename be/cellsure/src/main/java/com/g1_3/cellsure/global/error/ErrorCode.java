package com.g1_3.cellsure.global.error;

import org.springframework.http.HttpStatus;

/** API 명세 1.3 오류 계약 코드. 메시지에는 민감 원문을 넣지 않는다. */
public enum ErrorCode {

    INVALID_REQUEST(HttpStatus.BAD_REQUEST, "요청 형식이 올바르지 않습니다."),
    UNAUTHENTICATED(HttpStatus.UNAUTHORIZED, "로그인이 필요합니다."),
    FORBIDDEN(HttpStatus.FORBIDDEN, "접근 권한이 없습니다."),
    SELF_REVIEW_FORBIDDEN(HttpStatus.FORBIDDEN, "직접 올린 파일은 승인하거나 반려할 수 없습니다."),
    NOT_FOUND(HttpStatus.NOT_FOUND, "대상을 찾을 수 없습니다."),
    CONFLICT(HttpStatus.CONFLICT, "다른 변경과 충돌했습니다. 새로 불러온 뒤 다시 시도하세요."),
    UNREADABLE_FILE(HttpStatus.UNPROCESSABLE_CONTENT, "파일을 읽을 수 없습니다."),
    PROCESSING_FAILED(HttpStatus.UNPROCESSABLE_CONTENT, "처리하지 못했습니다."),
    /** 형식 오류로 제출 파일 전체를 받지 않았다(FN-UP-05). 위치·사유는 error.details에 있다. OpenAPI 반영은 PM 요청 중. */
    UPLOAD_BLOCKED(HttpStatus.UNPROCESSABLE_CONTENT, "파일 형식 오류로 받지 않았습니다. 표시된 위치를 고친 뒤 다시 올리세요."),
    DECISION_REQUIRED(HttpStatus.CONFLICT, "아직 정해지지 않은 업무 규칙이 필요합니다."),
    /** 검토 요청에 기준 초과 갭의 소명이 빠졌다(FR-M3-19). 누락 갭 ID는 error.details에 있다. */
    REASON_INCOMPLETE(HttpStatus.CONFLICT, "기준 초과 갭의 소명이 누락되었습니다."),
    /** 유사 소명 검색(RAG, 12/4)에 쓸 pgvector 확장이 DB에 없다. 호출 쪽(AX)은 키워드 검색으로 대신한다. */
    VECTOR_SEARCH_UNAVAILABLE(HttpStatus.SERVICE_UNAVAILABLE, "벡터 검색을 쓸 수 없습니다. 키워드 검색으로 대신하세요."),
    INTERNAL_ERROR(HttpStatus.INTERNAL_SERVER_ERROR, "내부 오류가 발생했습니다.");

    private final HttpStatus status;
    private final String defaultMessage;

    ErrorCode(HttpStatus status, String defaultMessage) {
        this.status = status;
        this.defaultMessage = defaultMessage;
    }

    public HttpStatus status() {
        return status;
    }

    public String defaultMessage() {
        return defaultMessage;
    }
}
