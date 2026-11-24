package com.g1_3.cellsure.global.error;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.TypeMismatchException;
import org.springframework.dao.OptimisticLockingFailureException;
import org.springframework.http.ResponseEntity;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.web.HttpMediaTypeNotSupportedException;
import org.springframework.web.HttpRequestMethodNotSupportedException;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.bind.ServletRequestBindingException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.method.annotation.HandlerMethodValidationException;
import org.springframework.web.multipart.MaxUploadSizeExceededException;
import org.springframework.web.multipart.MultipartException;
import org.springframework.web.multipart.support.MissingServletRequestPartException;
import org.springframework.web.servlet.resource.NoResourceFoundException;

import com.g1_3.cellsure.global.response.ApiResponse;

import jakarta.servlet.http.HttpServletRequest;

/**
 * 모든 실패를 ApiResponse envelope로 바꾼다. 예외 원문은 응답에 싣지 않는다.
 * 4xx는 경로·코드·예외 종류만 WARN으로 남긴다. 쿼리 문자열·예외 원문에는 입력값이 섞일 수 있어 남기지 않는다.
 */
@RestControllerAdvice
public class GlobalExceptionHandler {

    private static final Logger log = LoggerFactory.getLogger(GlobalExceptionHandler.class);
    private static final String UPLOAD_TOO_LARGE_MESSAGE = "업로드 파일이 허용 크기를 넘었습니다.";

    @ExceptionHandler(BusinessException.class)
    public ResponseEntity<ApiResponse<Void>> handleBusiness(BusinessException e, HttpServletRequest request) {
        // 업무 예외 메시지는 우리가 정한 안내문이라 로그에 남겨도 입력값이 섞이지 않는다.
        logClientError(request, e.getErrorCode(), e.getMessage());
        // details(차단 위치·사유)는 사용자 파일의 값이 섞일 수 있어 로그에 남기지 않고 응답으로만 보낸다.
        return ResponseEntity.status(e.getErrorCode().status())
                .body(ApiResponse.fail(e.getErrorCode(), e.getMessage(), e.getDetails()));
    }

    @ExceptionHandler({
            MethodArgumentNotValidException.class,
            HandlerMethodValidationException.class,
            HttpMessageNotReadableException.class,
            TypeMismatchException.class,
            ServletRequestBindingException.class,
            MissingServletRequestPartException.class,
            HttpRequestMethodNotSupportedException.class,
            HttpMediaTypeNotSupportedException.class
    })
    public ResponseEntity<ApiResponse<Void>> handleInvalidRequest(Exception e, HttpServletRequest request) {
        return clientError(request, ErrorCode.INVALID_REQUEST, e);
    }

    @ExceptionHandler(MaxUploadSizeExceededException.class)
    public ResponseEntity<ApiResponse<Void>> handleUploadTooLarge(MaxUploadSizeExceededException e,
            HttpServletRequest request) {
        logClientError(request, ErrorCode.INVALID_REQUEST, e.getClass().getSimpleName());
        return respond(ErrorCode.INVALID_REQUEST, UPLOAD_TOO_LARGE_MESSAGE);
    }

    /** multipart가 아닌 요청이 업로드 경로로 오는 등 multipart 해석 자체가 실패한 경우. */
    @ExceptionHandler(MultipartException.class)
    public ResponseEntity<ApiResponse<Void>> handleMultipart(MultipartException e, HttpServletRequest request) {
        return clientError(request, ErrorCode.INVALID_REQUEST, e);
    }

    @ExceptionHandler(NoResourceFoundException.class)
    public ResponseEntity<ApiResponse<Void>> handleNoResource(NoResourceFoundException e, HttpServletRequest request) {
        return clientError(request, ErrorCode.NOT_FOUND, e);
    }

    @ExceptionHandler(OptimisticLockingFailureException.class)
    public ResponseEntity<ApiResponse<Void>> handleOptimisticLock(OptimisticLockingFailureException e,
            HttpServletRequest request) {
        return clientError(request, ErrorCode.CONFLICT, e);
    }

    @ExceptionHandler(Exception.class)
    public ResponseEntity<ApiResponse<Void>> handleUnexpected(Exception e, HttpServletRequest request) {
        log.error("처리하지 못한 예외: {} {}", request.getMethod(), request.getRequestURI(), e);
        return respond(ErrorCode.INTERNAL_ERROR);
    }

    private ResponseEntity<ApiResponse<Void>> clientError(HttpServletRequest request, ErrorCode errorCode, Exception e) {
        logClientError(request, errorCode, e.getClass().getSimpleName());
        return respond(errorCode);
    }

    private static void logClientError(HttpServletRequest request, ErrorCode errorCode, String detail) {
        log.warn("요청 실패: {} {} -> {} {} ({})", request.getMethod(), request.getRequestURI(),
                errorCode.status().value(), errorCode.name(), detail);
    }

    private ResponseEntity<ApiResponse<Void>> respond(ErrorCode errorCode) {
        return respond(errorCode, errorCode.defaultMessage());
    }

    private ResponseEntity<ApiResponse<Void>> respond(ErrorCode errorCode, String message) {
        return ResponseEntity.status(errorCode.status()).body(ApiResponse.fail(errorCode, message));
    }
}
