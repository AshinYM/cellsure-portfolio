package com.g1_3.cellsure.domain.aggregate.dto;

import java.util.List;

/** API 명세 Adjustment. 개정 하나와 그 월별 항목 */
public record AdjustmentResponse(AdjustmentSetResponse set, List<AdjustmentItemResponse> items) {

    public AdjustmentResponse {
        items = List.copyOf(items);
    }
}
