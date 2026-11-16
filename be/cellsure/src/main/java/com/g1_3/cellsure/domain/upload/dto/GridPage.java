package com.g1_3.cellsure.domain.upload.dto;

/** 격자 한 페이지와 다음 커서(마지막 data_row_id). 마지막 페이지면 nextCursor는 null이다. */
public record GridPage(GridResponse grid, Long nextCursor) {
}
