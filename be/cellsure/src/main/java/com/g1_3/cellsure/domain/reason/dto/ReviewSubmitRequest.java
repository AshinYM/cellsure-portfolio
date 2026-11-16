package com.g1_3.cellsure.domain.reason.dto;

import java.util.List;

/** API-RS-04 요청. 화면이 읽은 버전 row_version이 현재 값과 다르면 CONFLICT(409)다. */
public record ReviewSubmitRequest(List<Long> reasonRevisionIds, Integer documentVersionRowVersion) {
}
