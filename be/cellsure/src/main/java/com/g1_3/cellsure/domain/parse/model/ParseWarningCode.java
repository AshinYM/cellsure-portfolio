package com.g1_3.cellsure.domain.parse.model;

/** 해석은 계속하되 사람이 확인해야 하는 사항. 확인 필요 칸 판정(CELL-90)이 이어서 쓴다. */
public enum ParseWarningCode {
    /** 설정에 있는 시트가 파일에 없다. */
    SHEET_MISSING,
    /** 연도 블록 머리글을 해석하지 못해 그 블록을 읽지 않았다. */
    HEADER_UNREADABLE,
    /** 입력 코드가 파일의 코드표에 없다. */
    CODE_NOT_FOUND,
    /** 제출 때 지정한 경계 월이 답안지 머리글과 다르다. 지정값을 썼다(D-18). */
    BOUNDARY_MISMATCH,
    /** 경계 월을 읽지도 지정받지도 못해 실적 블록을 모두 실적으로 두었다. */
    BOUNDARY_UNKNOWN,
    /** 줄의 사업부코드가 앱의 조직(organizations.organization_key)에 없다. 적재는 하되 조직은 비운다. */
    ORGANIZATION_NOT_FOUND,
    /** 같은 시트에 같은 줄 키가 또 있다. 뒤 줄 키에 행 번호를 붙였다(D-02). */
    DUPLICATE_ROW_KEY,
    /** 금액 칸에 숫자가 아닌 값이 있다(글자로 적은 숫자, 수식 오류 등). 정규값을 비웠다. */
    VALUE_NOT_NUMERIC
}
