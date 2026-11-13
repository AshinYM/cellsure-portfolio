package com.g1_3.cellsure.domain.version.service;

import com.g1_3.cellsure.domain.version.dto.CellResponse;

/** 비교용 셀. 행의 의미 키(data_row_business_key)를 함께 들고 다닌다. */
public record ComparableCell(String businessKey, CellResponse cell) {
}
