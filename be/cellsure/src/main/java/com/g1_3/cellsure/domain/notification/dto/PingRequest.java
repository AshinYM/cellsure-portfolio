package com.g1_3.cellsure.domain.notification.dto;

/** API-NT-01 요청. 수신자(책임 정·부)는 서버가 정한다. */
public record PingRequest(Long documentVersionId) {
}
