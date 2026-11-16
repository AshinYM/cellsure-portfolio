package com.g1_3.cellsure.domain.parse.model;

/**
 * 줄 단위 조직(FN-UP-04). 코드표에서 찾은 값으로 채우고, 못 찾으면 입력값만 남기고 나머지는 null이다.
 */
public record RowOrganization(
        String divisionCode,
        String divisionName,
        String headquartersCode,
        String headquartersName,
        String teamCode,
        String teamName) {
}
