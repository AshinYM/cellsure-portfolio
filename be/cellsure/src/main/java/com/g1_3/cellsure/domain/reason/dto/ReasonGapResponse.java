package com.g1_3.cellsure.domain.reason.dto;

import com.g1_3.cellsure.domain.reason.entity.ReasonGap;

/** API 명세 공통 스키마 ReasonGap */
public record ReasonGapResponse(Long reasonGapId, Long reasonRevisionId, Long gapCellId) {

    public static ReasonGapResponse from(ReasonGap link) {
        return new ReasonGapResponse(link.getId(), link.getReasonRevisionId(), link.getGapCellId());
    }
}
