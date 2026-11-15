package com.g1_3.cellsure.domain.parse.model;

import java.time.YearMonth;

/**
 * 한 칸의 해석 결과. rawValue는 엑셀에 저장된 값 그대로(수식은 계산값, 빈 칸은 null)이고
 * 단위·음수 정규화는 적재(CELL-65)가 한다.
 */
public record ParsedCell(String cell, YearMonth period, ValueType valueType, String rawValue) {
}
