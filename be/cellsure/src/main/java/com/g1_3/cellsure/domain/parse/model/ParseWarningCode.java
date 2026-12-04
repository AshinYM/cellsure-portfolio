package com.g1_3.cellsure.domain.parse.model;

/**
 * 해석은 계속하되 사람이 확인해야 하는 사항(오류 의심군, FR-M1-10·11). 이름은 parse_issue_issue_type에 그대로 저장된다.
 * 후보 번호(E·F)는 오류 정의서 v0.1의 검토용 식별자다. 확정 enum은 미결(D-04).
 */
public enum ParseWarningCode {
    /** 설정에 있는 시트가 파일에 없다. */
    SHEET_MISSING,
    /** 연도 블록 머리글을 해석하지 못해 그 블록을 읽지 않았다. */
    HEADER_UNREADABLE,
    /** 입력 코드가 파일의 코드표에 없다(E6). */
    CODE_NOT_FOUND,
    /** 팀코드 칸에 사업부·실본부 같은 다른 계층의 코드가 있다(E25). 코드표에는 있지만 그 칸에서는 유효하지 않다. */
    CODE_LEVEL_MISMATCH,
    /** 코드표의 코드와 공백·전각·대소문자만 다르다(오타, FR-M1-11). 추정해 고쳐 읽지 않는다. */
    CODE_TYPO,
    /**
     * 경계 월이 맞지 않는다. 제출 때 지정한 월이 답안지 머리글과 다르거나(지정값을 씀, D-18),
     * 갭 계산 때 새 파일의 마감 실적 마지막 월이 현재 반영 승인본보다 앞선다(시트·칸 없이 파일 단위, 12/3 QA).
     */
    BOUNDARY_MISMATCH,
    /** 경계 월을 읽지도 지정받지도 못해 실적 블록을 모두 실적으로 두었다. */
    BOUNDARY_UNKNOWN,
    /** 줄의 사업부코드가 앱의 조직(organizations.organization_key)에 없다. 적재는 하되 조직은 비운다. */
    ORGANIZATION_NOT_FOUND,
    /** 같은 시트에 같은 줄 키가 또 있다. 겹친 줄마다 남기고, 그 키는 비교에서 짝짓지 않는다(D-02, 11/16). */
    DUPLICATE_ROW_KEY,
    /** 금액 칸에 숫자가 아닌 값이 있다(글자로 적은 숫자, 수식 오류 등, E3). 정규값을 비웠다. */
    VALUE_NOT_NUMERIC,
    /** 금액 칸에 숫자 대신 "미정"·"TBD" 같은 미확정 표시가 있다. 정규값을 비웠다. */
    VALUE_UNDECIDED,
    /** 머리글이 없는 열(입력 칸이 아닌 곳)에 값이 있다(E24). 그 값은 읽지 않는다. */
    OUTSIDE_INPUT_CELL,
    /** 연간·합계 칸이 그 줄 월 칸의 합과 다르거나, 월 값이 있는데 비어 있다(합계 수식 누락, 첨부2·3 파싱 가이드). */
    SUM_MISMATCH,
    /**
     * OpEx 입력 코드(팀Code·실행과제Code·예산Code)로 조회한 수식 칸이 일부 줄에서만 #N/A다. 누락·오입력으로 본다.
     * 모든 줄이 #N/A이면 양식의 기본 동작이라 경고하지 않는다(11/18 PM 합의, 오류정의서 E9 종결).
     */
    LOOKUP_PARTIAL_NA,
    /** 확정 계획·마감 실적이 업로드 때 고정한 승인본과 다르다(F1~F3, FR-M2-18). 갭 계산 때 남기며 갭으로 보지 않는다. */
    CONFIRMED_VALUE_CHANGED,
    /**
     * 같은 줄·같은 연도 블록의 다른 달보다 규모가 크게 벗어난다(E4 단위 혼용·E17 자릿수 오타, 오류 정의서 §4·§9, CELL-226).
     * 막지 않고 값도 고치지 않는다. 갭 탐지는 계속한다. 판정은 {@code ScaleOutlierCheck}.
     */
    SCALE_OUTLIER
}
