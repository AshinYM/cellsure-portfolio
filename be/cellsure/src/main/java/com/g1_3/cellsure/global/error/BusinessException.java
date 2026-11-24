package com.g1_3.cellsure.global.error;

import java.util.List;

/** 업무 규칙 위반을 오류 계약 코드로 전달한다. */
public class BusinessException extends RuntimeException {

    private final ErrorCode errorCode;
    private final List<ErrorDetail> details;

    public BusinessException(ErrorCode errorCode) {
        this(errorCode, errorCode.defaultMessage());
    }

    /** message는 응답에 그대로 나가므로 민감 원문을 넣지 않는다. */
    public BusinessException(ErrorCode errorCode, String message) {
        this(errorCode, message, List.of());
    }

    /** details는 응답의 error.details로 나간다. 비어 있으면 그 필드를 내보내지 않는다. */
    public BusinessException(ErrorCode errorCode, String message, List<ErrorDetail> details) {
        super(message);
        this.errorCode = errorCode;
        this.details = List.copyOf(details);
    }

    public ErrorCode getErrorCode() {
        return errorCode;
    }

    public List<ErrorDetail> getDetails() {
        return details;
    }
}
