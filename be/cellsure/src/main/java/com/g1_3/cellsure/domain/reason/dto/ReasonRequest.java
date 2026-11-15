package com.g1_3.cellsure.domain.reason.dto;

import java.util.List;

/** API-RS-02·03 요청. 금액은 받지 않고 연결 셀에서 계산한다(FR-M3-08). */
public record ReasonRequest(String reasonRevisionContent, List<Long> gapCellIds) {
}
