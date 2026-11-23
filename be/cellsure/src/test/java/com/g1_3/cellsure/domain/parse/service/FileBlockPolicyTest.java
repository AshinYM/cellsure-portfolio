package com.g1_3.cellsure.domain.parse.service;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.List;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.EnumSource;

import com.g1_3.cellsure.domain.parse.model.ParseWarning;
import com.g1_3.cellsure.domain.parse.model.ParseWarningCode;

/** FN-UP-05 파일 검증 처리 기준(11/18 PM 합의, 11/20 E14 비차단 구두 합의). */
class FileBlockPolicyTest {

    @ParameterizedTest
    @EnumSource(value = ParseWarningCode.class, names = {"SHEET_MISSING", "HEADER_UNREADABLE", "VALUE_NOT_NUMERIC",
            "VALUE_UNDECIDED", "CODE_NOT_FOUND", "CODE_TYPO", "CODE_LEVEL_MISMATCH", "OUTSIDE_INPUT_CELL",
            "LOOKUP_PARTIAL_NA"})
    void 형식_오류는_파일을_차단한다(ParseWarningCode code) {
        assertThat(FileBlockPolicy.blocks(new ParseWarning(code, "OpEx", "A1", "x"))).isTrue();
    }

    @ParameterizedTest
    @EnumSource(value = ParseWarningCode.class, names = {"SUM_MISMATCH", "DUPLICATE_ROW_KEY", "BOUNDARY_MISMATCH",
            "BOUNDARY_UNKNOWN", "CONFIRMED_VALUE_CHANGED", "ORGANIZATION_NOT_FOUND"})
    void 내용상_경고와_확인_필요는_차단하지_않는다(ParseWarningCode code) {
        assertThat(FileBlockPolicy.blocks(new ParseWarning(code, "OpEx", "A1", "x"))).isFalse();
    }

    @ParameterizedTest
    @EnumSource(value = ParseWarningCode.class, names = {"CODE_NOT_FOUND", "CODE_TYPO", "CODE_LEVEL_MISMATCH",
            "LOOKUP_PARTIAL_NA"})
    void 값이_없는_빈_줄의_코드_경고는_차단하지_않는다(ParseWarningCode code) {
        assertThat(FileBlockPolicy.blocks(new ParseWarning(code, "OpEx", "J7", "x").onBlankRow())).isFalse();
    }

    @Test
    void 차단_경고만_골라_낸다() {
        ParseWarning blocking = new ParseWarning(ParseWarningCode.CODE_NOT_FOUND, "OpEx", "J6", "x");
        ParseWarning warning = new ParseWarning(ParseWarningCode.SUM_MISMATCH, "OpEx", "Q6", "y");

        assertThat(FileBlockPolicy.blocking(List.of(warning, blocking))).containsExactly(blocking);
    }
}
