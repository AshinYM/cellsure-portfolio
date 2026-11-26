package com.g1_3.cellsure.global.response;

import java.util.HashMap;
import java.util.List;
import java.util.Map;

import com.fasterxml.jackson.annotation.JsonInclude;

import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.error.ErrorDetail;

/**
 * 모든 JSON 응답의 공통 envelope(API 명세 1.2).
 * 성공: success=true, error=null / 실패: success=false, data=null, meta={}.
 */
public record ApiResponse<T>(boolean success, T data, ErrorBody error, Map<String, Object> meta) {

    public static <T> ApiResponse<T> ok(T data) {
        return new ApiResponse<>(true, data, null, Map.of());
    }

    /** 커서 목록 응답. 마지막 페이지면 nextCursor는 null로 내려간다. */
    public static <T> ApiResponse<List<T>> page(List<T> data, String nextCursor) {
        Map<String, Object> meta = new HashMap<>();
        meta.put("next_cursor", nextCursor);
        return new ApiResponse<>(true, data, null, meta);
    }

    /** 한 객체를 잘라 내려보내는 응답(격자 등). 마지막 쪽이면 nextCursor는 null이다. */
    public static <T> ApiResponse<T> withCursor(T data, String nextCursor) {
        Map<String, Object> meta = new HashMap<>();
        meta.put("next_cursor", nextCursor);
        return new ApiResponse<>(true, data, null, meta);
    }

    public static ApiResponse<Void> fail(ErrorCode errorCode, String message) {
        return fail(errorCode, message, List.of());
    }

    public static ApiResponse<Void> fail(ErrorCode errorCode, String message, List<ErrorDetail> details) {
        return new ApiResponse<>(false, null,
                new ErrorBody(errorCode.name(), message, details.isEmpty() ? null : List.copyOf(details)), Map.of());
    }

    /** details는 위치·누락 항목이 있는 오류(UPLOAD_BLOCKED·REASON_INCOMPLETE)에만 나간다. 다른 오류 응답 모양은 그대로다. */
    public record ErrorBody(String code, String message,
            @JsonInclude(JsonInclude.Include.NON_NULL) List<ErrorDetail> details) {
    }
}
