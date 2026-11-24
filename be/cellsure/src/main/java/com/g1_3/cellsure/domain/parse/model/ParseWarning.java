package com.g1_3.cellsure.domain.parse.model;

/**
 * sheet·cell은 경고 위치이며 파일 전체에 대한 경고면 null이다.
 * blankRow는 월 금액이 하나도 없는 줄(미정리 빈 줄)에서 나온 경고인지다. 빈 줄의 코드 경고는 보여 주되 파일을 막지 않는다
 * (AI/Data 11/23 요청, FileBlockPolicy).
 */
public record ParseWarning(ParseWarningCode code, String sheet, String cell, String detail, boolean blankRow) {

    public ParseWarning(ParseWarningCode code, String sheet, String cell, String detail) {
        this(code, sheet, cell, detail, false);
    }

    /** 같은 경고를 빈 줄에서 나온 것으로 표시한 새 값 */
    public ParseWarning onBlankRow() {
        return new ParseWarning(code, sheet, cell, detail, true);
    }
}
