package com.g1_3.cellsure.domain.parse.model;

/** sheet·cell은 경고 위치이며 파일 전체에 대한 경고면 null이다. */
public record ParseWarning(ParseWarningCode code, String sheet, String cell, String detail) {
}
