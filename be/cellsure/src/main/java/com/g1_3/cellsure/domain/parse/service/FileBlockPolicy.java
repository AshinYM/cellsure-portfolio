package com.g1_3.cellsure.domain.parse.service;

import java.util.EnumSet;
import java.util.List;
import java.util.Set;

import com.g1_3.cellsure.domain.parse.model.ParseWarning;
import com.g1_3.cellsure.domain.parse.model.ParseWarningCode;

/**
 * 파일 검증 처리 기준(FN-UP-05, 11/18 PM 합의). 정상 해석이 불가능한 형식 오류는 제출 파일 전체를 막고,
 * 내용상 경고·확인 필요는 적재한 뒤 표시한다. E23(파일 판독 불가)은 이보다 앞서 UNREADABLE_FILE로 막는다.
 * - E14 연간 합계(SUM_MISMATCH)는 막지 않는다(11/20 구두 합의, 기능명세 수정은 PM 요청 중).
 * - ORGANIZATION_NOT_FOUND는 기준상 "확인 후 적재"지만 보류 흐름이 아직 없어 경고 후 적재한다.
 * - 월 금액이 하나도 없는 미정리 빈 줄의 코드 경고는 보여 주되 막지 않는다(AI/Data 11/23 요청).
 */
public final class FileBlockPolicy {

    private static final Set<ParseWarningCode> BLOCKING = EnumSet.of(
            ParseWarningCode.SHEET_MISSING,
            ParseWarningCode.HEADER_UNREADABLE,
            ParseWarningCode.VALUE_NOT_NUMERIC,
            ParseWarningCode.VALUE_UNDECIDED,
            ParseWarningCode.CODE_NOT_FOUND,
            ParseWarningCode.CODE_TYPO,
            ParseWarningCode.CODE_LEVEL_MISMATCH,
            ParseWarningCode.OUTSIDE_INPUT_CELL,
            ParseWarningCode.LOOKUP_PARTIAL_NA);

    private FileBlockPolicy() {
    }

    public static boolean blocks(ParseWarning warning) {
        return BLOCKING.contains(warning.code()) && !warning.blankRow();
    }

    /** 경고 가운데 파일을 막는 것만, 받은 순서대로 */
    public static List<ParseWarning> blocking(List<ParseWarning> warnings) {
        return warnings.stream().filter(FileBlockPolicy::blocks).toList();
    }
}
