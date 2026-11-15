package com.g1_3.cellsure.domain.version.dto;

import java.util.List;

/** API-SY-04 응답. events는 발생 순서다. */
public record ReviewHistoryResponse(List<ReviewEventResponse> events, List<ReviewReasonResponse> reasons) {
}
