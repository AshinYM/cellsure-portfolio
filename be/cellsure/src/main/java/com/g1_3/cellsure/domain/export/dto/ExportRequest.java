package com.g1_3.cellsure.domain.export.dto;

import java.util.List;

/** API-AG-08 요청. 식별자는 문자열로 와도 숫자로 읽는다. */
public record ExportRequest(List<Long> reviewEventIds) {
}
