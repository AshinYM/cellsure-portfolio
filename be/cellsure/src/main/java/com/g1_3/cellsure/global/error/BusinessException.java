package com.g1_3.cellsure.global.error;

/** 업무 규칙 위반을 오류 계약 코드로 전달한다. */
public class BusinessException extends RuntimeException {

    private final ErrorCode errorCode;

    public BusinessException(ErrorCode errorCode) {
        this(errorCode, errorCode.defaultMessage());
    }

    /** message는 응답에 그대로 나가므로 민감 원문을 넣지 않는다. */
    public BusinessException(ErrorCode errorCode, String message) {
        super(message);
        this.errorCode = errorCode;
    }

    public ErrorCode getErrorCode() {
        return errorCode;
    }
}
