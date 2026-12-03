package com.g1_3.cellsure.domain.parse;

import static com.g1_3.cellsure.domain.parse.TestWorkbook.OPEX;
import static com.g1_3.cellsure.domain.parse.TestWorkbook.SALES;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.assertj.core.api.Assertions.tuple;

import java.io.ByteArrayInputStream;
import java.nio.charset.StandardCharsets;
import java.time.YearMonth;
import java.util.List;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.boot.test.system.OutputCaptureExtension;

import com.g1_3.cellsure.domain.parse.layout.TemplateLayout;
import com.g1_3.cellsure.domain.parse.model.ParseWarning;
import com.g1_3.cellsure.domain.parse.model.ParseWarningCode;
import com.g1_3.cellsure.domain.parse.model.ParsedCell;
import com.g1_3.cellsure.domain.parse.model.ParsedRow;
import com.g1_3.cellsure.domain.parse.model.ParsedWorkbook;
import com.g1_3.cellsure.domain.parse.model.RowAccount;
import com.g1_3.cellsure.domain.parse.model.RowOrganization;
import com.g1_3.cellsure.domain.parse.model.ValueType;
import com.g1_3.cellsure.domain.parse.service.FileBlockPolicy;
import com.g1_3.cellsure.domain.parse.service.WorkbookParser;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

@ExtendWith(OutputCaptureExtension.class)
class WorkbookParserTest {

    static final TemplateLayout ATTACHMENT_1 = TemplateLayout.fromClasspath("template-layouts/attachment1.json");
    static final YearMonth SEPTEMBER = YearMonth.of(2026, 9);

    final WorkbookParser parser = new WorkbookParser();

    @Test
    void 연도_블록은_열_위치가_아니라_머리글의_연도와_종류로_읽고_연간_칸_라벨은_쓰지_않는다() {
        // 실제 양식과 블록 순서를 바꾸고, 연간 칸에는 틀린 라벨을 둔다.
        byte[] file = TestWorkbook.withCodeSheets().answerBoundary(SEPTEMBER)
                .block(OPEX, 4, 5, "Q", "'26년 계획", "연간 실적")
                .block(OPEX, 4, 5, "AE", "'25년 실적", "연간 계획")
                .set(OPEX, "F6", "T01").set(OPEX, "J6", "B100")
                .set(OPEX, "Q6", 999).set(OPEX, "R6", 100).set(OPEX, "AF6", 200)
                .bytes();

        ParsedWorkbook result = parse(file, null);

        assertThat(cell(result, OPEX, "R6")).isEqualTo(new ParsedCell("R6", YearMonth.of(2026, 1), ValueType.PLAN, "100"));
        assertThat(cell(result, OPEX, "AF6"))
                .isEqualTo(new ParsedCell("AF6", YearMonth.of(2025, 1), ValueType.ACTUAL, "200"));
        assertThat(row(result, OPEX, 6).cells()).extracting(ParsedCell::cell).doesNotContain("Q6", "AE6");
    }

    @Test
    void 실적_블록은_답안지_머리글에서_읽은_경계_월_다음부터_추정으로_본다() {
        byte[] file = TestWorkbook.withCodeSheets().answerBoundary(SEPTEMBER)
                .block(OPEX, 4, 5, "AS", "'26년 실적", "연간 추정")
                .set(OPEX, "F6", "T01").set(OPEX, "J6", "B100")
                .set(OPEX, "BB6", 9).set(OPEX, "BC6", 10)
                .bytes();

        ParsedWorkbook result = parse(file, null);

        assertThat(result.boundary()).isEqualTo(SEPTEMBER);
        assertThat(cell(result, OPEX, "BB6").valueType()).isEqualTo(ValueType.ACTUAL);
        assertThat(cell(result, OPEX, "BC6").valueType()).isEqualTo(ValueType.ESTIMATE);
        assertThat(warningsAt(result, ParseWarningCode.BOUNDARY_MISMATCH)).isEmpty();
        assertThat(warningsAt(result, ParseWarningCode.BOUNDARY_UNKNOWN)).isEmpty();
    }

    @Test
    void 제출할_때_지정한_경계가_읽은_값과_다르면_지정값을_쓰고_경고를_남긴다() {
        byte[] file = TestWorkbook.withCodeSheets().answerBoundary(SEPTEMBER)
                .block(OPEX, 4, 5, "AS", "'26년 실적", "연간 추정")
                .set(OPEX, "F6", "T01").set(OPEX, "J6", "B100").set(OPEX, "BB6", 9)
                .bytes();

        ParsedWorkbook result = parse(file, 8);

        assertThat(result.boundary()).isEqualTo(YearMonth.of(2026, 8));
        assertThat(cell(result, OPEX, "BB6").valueType()).isEqualTo(ValueType.ESTIMATE);
        assertThat(warningsAt(result, ParseWarningCode.BOUNDARY_MISMATCH)).containsExactly("답안지_IFRS15後");
    }

    @Test
    void 지정한_월의_연도는_파일에서_실적_블록이_있는_가장_늦은_연도다() {
        byte[] file = TestWorkbook.withCodeSheets()
                .block(OPEX, 4, 5, "I", "'25년 실적", "연간 실적")
                .block(OPEX, 4, 5, "AS", "'26년 실적", "연간 추정")
                .block(OPEX, 4, 5, "BG", "'27년 계획", "연간 계획")
                .set(OPEX, "F6", "T01").set(OPEX, "J6", "B100")
                .set(OPEX, "U6", 12).set(OPEX, "AW6", 4)
                .bytes();

        ParsedWorkbook result = parse(file, 3);

        assertThat(result.boundary()).isEqualTo(YearMonth.of(2026, 3));
        assertThat(cell(result, OPEX, "AW6").valueType()).isEqualTo(ValueType.ESTIMATE);
        assertThat(cell(result, OPEX, "U6").valueType()).isEqualTo(ValueType.ACTUAL);
    }

    @Test
    void 읽은_시트는_파일_안의_순서와_함께_남긴다() {
        byte[] file = TestWorkbook.withCodeSheets().answerBoundary(SEPTEMBER)
                .block(OPEX, 4, 5, "AS", "'26년 실적", "연간 추정")
                .set(OPEX, "F6", "T01").set(OPEX, "J6", "B100").set(OPEX, "BB6", 9)
                .bytes();

        ParsedWorkbook result = parse(file, null);

        // 매출 시트는 파일에 없으므로 남기지 않는다. 순서는 0부터 센 시트 위치다(코드표 2개, 답안지 다음).
        assertThat(result.sheets()).extracting(ParsedWorkbook.ReadSheet::name, ParsedWorkbook.ReadSheet::order)
                .containsExactly(tuple(OPEX, 3));
    }

    @Test
    void 연간_칸_숫자가_월_합계와_다르면_SUM_MISMATCH로_표시하고_파일은_막지_않는다() {
        byte[] file = TestWorkbook.withCodeSheets().answerBoundary(SEPTEMBER)
                .block(OPEX, 4, 5, "AS", "'26년 실적", "연간 추정")
                .set(OPEX, "F6", "T01").set(OPEX, "J6", "B100")
                .set(OPEX, "AT6", 100).set(OPEX, "BB6", 9).set(OPEX, "AS6", 999999)
                .bytes();

        ParsedWorkbook result = parse(file, null);

        assertThat(warningsAt(result, ParseWarningCode.SUM_MISMATCH)).containsExactly("AS6");
        assertThat(FileBlockPolicy.blocking(result.warnings())).extracting(ParseWarning::code)
                .doesNotContain(ParseWarningCode.SUM_MISMATCH);
    }

    @Test
    void 연간_칸이_월_합계와_같거나_비어_있으면_합계_경고가_없다() {
        byte[] file = TestWorkbook.withCodeSheets().answerBoundary(SEPTEMBER)
                .block(OPEX, 4, 5, "AS", "'26년 실적", "연간 추정")
                .set(OPEX, "F6", "T01").set(OPEX, "J6", "B100")
                .set(OPEX, "AT6", 100).set(OPEX, "BB6", 9).set(OPEX, "AS6", 109)
                .set(OPEX, "F7", "T01").set(OPEX, "J7", "B200").set(OPEX, "AT7", 5)
                .bytes();

        ParsedWorkbook result = parse(file, null);

        assertThat(warningsAt(result, ParseWarningCode.SUM_MISMATCH)).isEmpty();
    }

    @Test
    void 경계를_읽지도_지정하지도_못하면_실적_블록을_실적으로_두고_경고를_남긴다() {
        byte[] file = TestWorkbook.withCodeSheets()
                .block(OPEX, 4, 5, "AS", "'26년 실적", "연간 추정")
                .set(OPEX, "F6", "T01").set(OPEX, "J6", "B100").set(OPEX, "BC6", 10)
                .bytes();

        ParsedWorkbook result = parse(file, null);

        assertThat(result.boundary()).isNull();
        assertThat(cell(result, OPEX, "BC6").valueType()).isEqualTo(ValueType.ACTUAL);
        assertThat(warningsAt(result, ParseWarningCode.BOUNDARY_UNKNOWN)).hasSize(1);
    }

    @Test
    void 회색_칸은_엑셀에_저장된_값이_아니라_입력_코드로_파일의_코드표를_조회해_채운다() {
        byte[] file = TestWorkbook.withCodeSheets().answerBoundary(SEPTEMBER)
                .block(OPEX, 4, 5, "Q", "'25년 실적", "연간 계획")
                .set(OPEX, "D6", "엉뚱한 사업부명").set(OPEX, "F6", "T01").set(OPEX, "J6", "B100")
                .set(OPEX, "R6", 1)
                .bytes();

        ParsedRow row = row(parse(file, null), OPEX, 6);

        assertThat(row.organization()).isEqualTo(new RowOrganization("D1", "사업부가", "H1", "본부가", "T01", "팀가"));
        assertThat(row.account()).isEqualTo(new RowAccount("B100", "계정가"));
    }

    @Test
    void 코드표에_없는_코드는_입력값만_남기고_경고를_남긴다() {
        byte[] file = TestWorkbook.withCodeSheets().answerBoundary(SEPTEMBER)
                .block(OPEX, 4, 5, "Q", "'25년 실적", "연간 계획")
                .set(OPEX, "F6", "T99").set(OPEX, "J6", "B999").set(OPEX, "R6", 1)
                .bytes();

        ParsedWorkbook result = parse(file, null);

        ParsedRow row = row(result, OPEX, 6);
        assertThat(row.organization()).isEqualTo(new RowOrganization(null, null, null, null, "T99", null));
        assertThat(row.account()).isEqualTo(new RowAccount("B999", null));
        assertThat(warningsAt(result, ParseWarningCode.CODE_NOT_FOUND)).containsExactly("F6", "J6");
    }

    @Test
    void 팀코드_칸에_상위_조직_코드가_있으면_코드표에_없는_코드가_아니라_계층_불일치로_경고한다() {
        byte[] file = TestWorkbook.withCodeSheets().answerBoundary(SEPTEMBER)
                .block(OPEX, 4, 5, "Q", "'25년 실적", "연간 계획")
                .set(OPEX, "F6", "H1").set(OPEX, "J6", "B100").set(OPEX, "R6", 1)
                .set(OPEX, "F7", "D2").set(OPEX, "J7", "B100").set(OPEX, "R7", 1)
                .bytes();

        ParsedWorkbook result = parse(file, null);

        assertThat(warningsAt(result, ParseWarningCode.CODE_LEVEL_MISMATCH)).containsExactly("F6", "F7");
        assertThat(warningsAt(result, ParseWarningCode.CODE_NOT_FOUND)).isEmpty();
        assertThat(result.warnings()).filteredOn(w -> w.code() == ParseWarningCode.CODE_LEVEL_MISMATCH)
                .extracting(ParseWarning::detail)
                .containsExactly("팀코드 칸에 실본부코드가 있습니다: H1", "팀코드 칸에 사업부코드가 있습니다: D2");
        assertThat(row(result, OPEX, 6).organization()).isEqualTo(new RowOrganization(null, null, null, null, "H1", null));
    }

    @Test
    void 공백_전각_대소문자만_다른_코드는_오타로_경고하고_고쳐_읽지_않는다() {
        byte[] file = TestWorkbook.withCodeSheets().answerBoundary(SEPTEMBER)
                .block(OPEX, 4, 5, "Q", "'25년 실적", "연간 계획")
                .set(OPEX, "F6", "t 01").set(OPEX, "J6", "Ｂ100").set(OPEX, "R6", 1)
                .bytes();

        ParsedWorkbook result = parse(file, null);

        assertThat(warningsAt(result, ParseWarningCode.CODE_TYPO)).containsExactly("F6", "J6");
        assertThat(warningsAt(result, ParseWarningCode.CODE_NOT_FOUND)).isEmpty();
        assertThat(result.warnings()).filteredOn(w -> w.code() == ParseWarningCode.CODE_TYPO && "F6".equals(w.cell()))
                .extracting(ParseWarning::detail).containsExactly("오타로 보입니다. 코드표의 T01과 공백·전각·대소문자만 다릅니다: t 01");
        ParsedRow row = row(result, OPEX, 6);
        assertThat(row.organization().teamCode()).isEqualTo("t 01");
        assertThat(row.organization().divisionCode()).isNull();
        assertThat(row.account()).isEqualTo(new RowAccount("Ｂ100", null));
    }

    @Test
    void 머리글이_없는_열에_값이_있으면_입력_칸이_아닌_곳의_입력으로_경고한다() {
        byte[] file = TestWorkbook.withCodeSheets().answerBoundary(SEPTEMBER)
                .block(OPEX, 4, 5, "Q", "'25년 실적", "연간 계획")
                .set(OPEX, "F5", "팀Code").set(OPEX, "J5", "예산Code").set(OPEX, "O5", "산출근거")
                .set(OPEX, "F6", "T01").set(OPEX, "J6", "B100").set(OPEX, "O6", "근거").set(OPEX, "R6", 1)
                .set(OPEX, "P6", "메모")
                // 월 값이 없는 줄도, 마지막 머리글보다 오른쪽 열도 본다
                .set(OPEX, "P9", 3).set(OPEX, "AZ7", "끝")
                .bytes();

        ParsedWorkbook result = parse(file, null);

        assertThat(warningsAt(result, ParseWarningCode.OUTSIDE_INPUT_CELL)).containsExactlyInAnyOrder("P6", "AZ7", "P9");
        assertThat(row(result, OPEX, 6).cells()).extracting(ParsedCell::cell).doesNotContain("P6");
    }

    @Test
    void 매출_줄은_조직명으로_사업부코드를_찾고_관리분류를_계정으로_쓴다() {
        byte[] file = TestWorkbook.withCodeSheets().answerBoundary(SEPTEMBER)
                .block(SALES, 3, 4, "H", "'25년 실적", "연간 계획")
                .set(SALES, "A16", "사업부나").set(SALES, "B16", "관리분류가").set(SALES, "I16", 500)
                .bytes();

        ParsedRow row = row(parse(file, null), SALES, 16);

        assertThat(row.organization()).isEqualTo(new RowOrganization("D2", "사업부나", null, null, null, null));
        assertThat(row.account()).isEqualTo(new RowAccount(null, "관리분류가"));
        assertThat(row.cells()).first().isEqualTo(new ParsedCell("I16", YearMonth.of(2025, 1), ValueType.ACTUAL, "500"));
    }

    @Test
    void 줄_키에_더할_칸은_A_B열처럼_앞뒤_공백만_빼고_읽고_빈_칸은_빈_글자로_둔다() {
        // GD-9(11/18 PM 결정): 매출은 중분류·소분류(C·D), OpEx는 실행과제Code(H)를 줄 키에 더한다.
        byte[] file = TestWorkbook.withCodeSheets().answerBoundary(SEPTEMBER)
                .block(SALES, 3, 4, "H", "'25년 실적", "연간 계획")
                .set(SALES, "A16", "사업부나").set(SALES, "B16", "관리분류가").set(SALES, "C16", " 중분류 ")
                .set(SALES, "I16", 500)
                .block(OPEX, 4, 5, "AS", "'26년 실적", "연간 추정")
                .set(OPEX, "F6", "T01").set(OPEX, "H6", "P-1").set(OPEX, "J6", "B100").set(OPEX, "AT6", 10)
                .bytes();

        ParsedWorkbook result = parse(file, null);

        assertThat(row(result, SALES, 16).keyTexts()).containsExactly("중분류", "");
        assertThat(row(result, OPEX, 6).keyTexts()).containsExactly("P-1");
    }

    @Test
    void 값이_하나도_없는_줄은_건너뛰되_줄_키가_있으면_빈_칸까지_남긴다() {
        // D-08(AI/Data 11/19): OpEx는 예산코드(J), 매출은 조직명·관리분류(A·B)가 있는 줄을 값이 비어도 인식률 후보로 본다.
        byte[] file = TestWorkbook.withCodeSheets().answerBoundary(SEPTEMBER)
                .block(OPEX, 4, 5, "Q", "'25년 실적", "연간 계획")
                .set(OPEX, "F6", "T01").set(OPEX, "J6", "B100").set(OPEX, "R6", 1)
                .set(OPEX, "F7", "T02").set(OPEX, "J7", "B200")
                .set(OPEX, "F8", "T01")
                .block(SALES, 3, 4, "H", "'25년 실적", "연간 계획")
                .set(SALES, "A16", "사업부나").set(SALES, "B16", "관리분류가")
                .set(SALES, "A17", "사업부나")
                .bytes();

        ParsedWorkbook result = parse(file, null);

        assertThat(result.rows()).extracting(ParsedRow::sheet, ParsedRow::sourceRow)
                .containsExactly(tuple(OPEX, 6), tuple(OPEX, 7), tuple(SALES, 16));
        assertThat(cell(result, OPEX, "S6").rawValue()).isNull();
        assertThat(row(result, OPEX, 6).cells()).hasSize(12);
        assertThat(row(result, OPEX, 7).cells()).hasSize(12).allMatch(c -> c.rawValue() == null && c.candidate());
        assertThat(row(result, SALES, 16).cells()).hasSize(12).allMatch(c -> c.rawValue() == null);
    }

    @Test
    void 값이_없는_줄의_코드표에_없는_조직명도_경고하되_빈_줄로_표시한다() {
        // 양식에 조직명·관리분류만 미리 적힌 빈 줄도 후보로 세고, 미정리 빈 줄이라 경고는 하되 파일을 막지 않는다(AI/Data 11/23).
        // 11/19(PR #180)에는 빈 줄 경고를 남기지 않았으나 운영에서 미정리 빈 줄을 알려야 해 되돌렸다.
        byte[] file = TestWorkbook.withCodeSheets().answerBoundary(SEPTEMBER)
                .block(SALES, 3, 4, "H", "'25년 실적", "연간 계획")
                .set(SALES, "A16", "없는사업부").set(SALES, "B16", "관리분류가")
                .set(SALES, "A17", "없는사업부").set(SALES, "B17", "관리분류가").set(SALES, "I17", 5)
                .bytes();

        ParsedWorkbook result = parse(file, null);

        assertThat(result.rows()).extracting(ParsedRow::sourceRow).containsExactly(16, 17);
        assertThat(result.warnings()).filteredOn(w -> w.code() == ParseWarningCode.CODE_NOT_FOUND)
                .extracting(ParseWarning::cell, ParseWarning::blankRow)
                .containsExactly(tuple("A16", true), tuple("A17", false));
    }

    @Test
    void 추정_머리글_블록의_칸은_읽되_인식률_후보에서_뺀다() {
        // D-08: OpEx '27년 추정 블록은 쓰지 않는 칸이라 후보가 아니다. '26년 실적 블록의 경계 뒤 추정 칸은 후보다.
        byte[] file = TestWorkbook.withCodeSheets().answerBoundary(SEPTEMBER)
                .block(OPEX, 4, 5, "AS", "'26년 실적", "연간 추정")
                .block(OPEX, 4, 5, "BU", "'27년 추정", "연간 추정")
                .set(OPEX, "F6", "T01").set(OPEX, "J6", "B100").set(OPEX, "BC6", 10).set(OPEX, "BV6", 20)
                .bytes();

        ParsedWorkbook result = parse(file, null);

        assertThat(cell(result, OPEX, "BC6"))
                .isEqualTo(new ParsedCell("BC6", YearMonth.of(2026, 10), ValueType.ESTIMATE, "10"));
        assertThat(cell(result, OPEX, "BV6"))
                .isEqualTo(new ParsedCell("BV6", YearMonth.of(2027, 1), ValueType.ESTIMATE, "20", false));
        assertThat(row(result, OPEX, 6).cells()).hasSize(24).filteredOn(ParsedCell::candidate).hasSize(12);
    }

    @Test
    void 수식_칸은_저장된_계산값을_원본값으로_쓰고_오류값도_그대로_남긴다() {
        byte[] file = TestWorkbook.withCodeSheets().answerBoundary(SEPTEMBER)
                .block(OPEX, 4, 5, "Q", "'25년 실적", "연간 계획")
                .set(OPEX, "F6", "T01").set(OPEX, "J6", "B100")
                .formula(OPEX, "R6", "1.5*2").formula(OPEX, "S6", "NA()")
                .evaluateFormulas()
                .bytes();

        ParsedWorkbook result = parse(file, null);

        assertThat(cell(result, OPEX, "R6").rawValue()).isEqualTo("3");
        assertThat(cell(result, OPEX, "S6").rawValue()).isEqualTo("#N/A");
    }

    @Test
    void 데이터_시트가_없으면_경고하고_나머지_시트는_읽는다() {
        byte[] file = TestWorkbook.withCodeSheets().answerBoundary(SEPTEMBER)
                .block(SALES, 3, 4, "H", "'25년 실적", "연간 계획")
                .set(SALES, "A16", "사업부가").set(SALES, "B16", "관리분류가").set(SALES, "I16", 1)
                .bytes();

        ParsedWorkbook result = parse(file, null);

        assertThat(result.rows()).extracting(ParsedRow::sheet).containsExactly(SALES);
        assertThat(warningsAt(result, ParseWarningCode.SHEET_MISSING)).containsExactly(OPEX);
    }

    @Test
    void 월이_12개가_아닌_블록은_읽지_않고_경고한다() {
        byte[] file = TestWorkbook.withCodeSheets().answerBoundary(SEPTEMBER)
                .block(OPEX, 4, 5, "Q", "'25년 실적", "연간 계획")
                .set(OPEX, "AC5", "")
                .set(OPEX, "F6", "T01").set(OPEX, "J6", "B100").set(OPEX, "R6", 1)
                .bytes();

        ParsedWorkbook result = parse(file, null);

        assertThat(result.rows()).isEmpty();
        assertThat(warningsAt(result, ParseWarningCode.HEADER_UNREADABLE)).containsExactly("Q4");
    }

    @Test
    void 엑셀이_아닌_파일은_UNREADABLE_FILE() {
        byte[] notExcel = "이건 엑셀이 아니다".getBytes(StandardCharsets.UTF_8);

        assertThatThrownBy(() -> parse(notExcel, null))
                .isInstanceOfSatisfying(BusinessException.class,
                        e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.UNREADABLE_FILE));
    }

    @Test
    void 열지_못한_파일은_원인을_찾을_수_있게_예외_메시지를_로그에_남긴다(CapturedOutput output) {
        byte[] notExcel = "이건 엑셀이 아니다".getBytes(StandardCharsets.UTF_8);

        assertThatThrownBy(() -> parse(notExcel, null)).isInstanceOf(BusinessException.class);

        assertThat(output).contains("NotOfficeXmlFileException").contains("not a valid OOXML");
    }

    @Test
    void 값이_없는_줄의_코드표에_없는_코드도_경고하되_빈_줄에서_나온_것으로_표시한다() {
        byte[] file = TestWorkbook.withCodeSheets().answerBoundary(SEPTEMBER)
                .block(OPEX, 4, 5, "AS", "'26년 실적", "연간 추정")
                .set(OPEX, "F6", "T01").set(OPEX, "J6", "B100").set(OPEX, "BB6", 9)
                .set(OPEX, "F7", "T01").set(OPEX, "J7", "B999")
                .bytes();

        ParsedWorkbook result = parse(file, null);

        assertThat(result.warnings()).filteredOn(w -> w.code() == ParseWarningCode.CODE_NOT_FOUND)
                .extracting(ParseWarning::cell, ParseWarning::blankRow)
                .containsExactly(tuple("J7", true));
    }

    @Test
    void 값이_있는_줄의_코드_경고는_빈_줄_표시가_없다() {
        byte[] file = TestWorkbook.withCodeSheets().answerBoundary(SEPTEMBER)
                .block(OPEX, 4, 5, "AS", "'26년 실적", "연간 추정")
                .set(OPEX, "F6", "T01").set(OPEX, "J6", "B999").set(OPEX, "BB6", 9)
                .bytes();

        ParsedWorkbook result = parse(file, null);

        assertThat(result.warnings()).filteredOn(w -> w.code() == ParseWarningCode.CODE_NOT_FOUND)
                .extracting(ParseWarning::cell, ParseWarning::blankRow)
                .containsExactly(tuple("J6", false));
    }

    @Test
    void 답안지_합계_범위_밖의_줄은_읽지도_오류로_보지도_않는다() {
        // E5: OpEx는 6~375행만 답안지가 합산한다. 376행은 값·코드 오류·이름 없는 열 입력이 있어도 제외한다.
        byte[] file = TestWorkbook.withCodeSheets().answerBoundary(SEPTEMBER)
                .block(OPEX, 4, 5, "AS", "'26년 실적", "연간 추정").opexLabels()
                .set(OPEX, "F375", "T01").set(OPEX, "J375", "B100").set(OPEX, "BB375", 9)
                .set(OPEX, "F376", "T01").set(OPEX, "J376", "B999").set(OPEX, "BB376", 9).set(OPEX, "P376", "메모")
                .bytes();

        ParsedWorkbook result = parse(file, null);

        assertThat(result.rows()).filteredOn(r -> r.sheet().equals(OPEX)).extracting(ParsedRow::sourceRow)
                .containsExactly(375);
        assertThat(warningsAt(result, ParseWarningCode.CODE_NOT_FOUND)).isEmpty();
        assertThat(warningsAt(result, ParseWarningCode.OUTSIDE_INPUT_CELL)).isEmpty();
    }

    @Test
    void 코드_조회_결과가_일부_줄에서만_NA이면_그_줄의_코드_칸을_경고한다() {
        // 실행과제Code(H)를 한 줄만 비우면 그 줄의 실행과제명(I)만 #N/A다. 누락으로 본다(11/18 PM 합의).
        byte[] file = TestWorkbook.withCodeSheets().answerBoundary(SEPTEMBER)
                .block(OPEX, 4, 5, "AS", "'26년 실적", "연간 추정")
                .set(OPEX, "F6", "T01").set(OPEX, "H6", "P1").set(OPEX, "I6", "과제가").set(OPEX, "J6", "B100").set(OPEX, "BB6", 9)
                .set(OPEX, "F7", "T01").notAvailable(OPEX, "I7").set(OPEX, "J7", "B200").set(OPEX, "BB7", 3)
                .bytes();

        ParsedWorkbook result = parse(file, null);

        assertThat(warningsAt(result, ParseWarningCode.LOOKUP_PARTIAL_NA)).containsExactly("H7");
    }

    @Test
    void 코드_조회_결과가_모든_줄에서_NA이면_정상으로_통과한다() {
        byte[] file = TestWorkbook.withCodeSheets().answerBoundary(SEPTEMBER)
                .block(OPEX, 4, 5, "AS", "'26년 실적", "연간 추정")
                .set(OPEX, "F6", "T01").notAvailable(OPEX, "I6").set(OPEX, "J6", "B100").set(OPEX, "BB6", 9)
                .set(OPEX, "F7", "T01").notAvailable(OPEX, "I7").set(OPEX, "J7", "B200").set(OPEX, "BB7", 3)
                .bytes();

        ParsedWorkbook result = parse(file, null);

        assertThat(warningsAt(result, ParseWarningCode.LOOKUP_PARTIAL_NA)).isEmpty();
    }

    @Test
    void 코드_오류로_이미_경고한_줄의_조회_NA는_따로_세지_않는다() {
        // 한 원인(팀코드 오류)을 여러 오류로 세지 않는다(오류정의서 2장).
        byte[] file = TestWorkbook.withCodeSheets().answerBoundary(SEPTEMBER)
                .block(OPEX, 4, 5, "AS", "'26년 실적", "연간 추정")
                .set(OPEX, "F6", "T01").set(OPEX, "D6", "사업부가").set(OPEX, "J6", "B100").set(OPEX, "BB6", 9)
                .set(OPEX, "F7", "T99").notAvailable(OPEX, "D7").set(OPEX, "J7", "B100").set(OPEX, "BB7", 3)
                .bytes();

        ParsedWorkbook result = parse(file, null);

        assertThat(warningsAt(result, ParseWarningCode.CODE_NOT_FOUND)).containsExactly("F7");
        assertThat(warningsAt(result, ParseWarningCode.LOOKUP_PARTIAL_NA)).isEmpty();
    }

    // ---- 파일 원장 연도: 같은 해에 계획과 실적 블록이 함께 있는 해 ----

    @Test
    void 실제_양식_머리글에서_계획과_실적이_함께_있는_해를_파일_원장_연도로_본다() {
        byte[] file = TestWorkbook.withCodeSheets().answerBoundary(SEPTEMBER)
                .block(OPEX, 4, 5, "Q", "'25년 실적", "연간 실적")
                .block(OPEX, 4, 5, "AE", "'26년 계획", "연간 계획")
                .block(OPEX, 4, 5, "AS", "'26년 실적", "연간 추정")
                .block(OPEX, 4, 5, "BG", "'27년 계획", "연간 계획")
                .block(OPEX, 4, 5, "BU", "'27년 추정", "연간 추정")
                .set(OPEX, "F6", "T01").set(OPEX, "J6", "B100").set(OPEX, "AT6", 1)
                .bytes();

        assertThat(parse(file, null).fileYear()).isEqualTo(2026);
    }

    @Test
    void 계획과_실적이_함께_있는_해가_없으면_가장_늦은_실적_블록의_해를_쓴다() {
        byte[] file = TestWorkbook.withCodeSheets().answerBoundary(SEPTEMBER)
                .block(OPEX, 4, 5, "Q", "'25년 실적", "연간 실적")
                .block(OPEX, 4, 5, "AS", "'26년 실적", "연간 추정")
                .set(OPEX, "F6", "T01").set(OPEX, "J6", "B100").set(OPEX, "AT6", 1)
                .bytes();

        assertThat(parse(file, null).fileYear()).isEqualTo(2026);
    }

    @Test
    void 계획과_실적이_함께_있는_해가_둘이면_파일_원장_연도를_정하지_않는다() {
        byte[] file = TestWorkbook.withCodeSheets().answerBoundary(SEPTEMBER)
                .block(OPEX, 4, 5, "Q", "'26년 계획", "연간 계획")
                .block(OPEX, 4, 5, "AE", "'26년 실적", "연간 추정")
                .block(OPEX, 4, 5, "AS", "'27년 계획", "연간 계획")
                .block(OPEX, 4, 5, "BG", "'27년 실적", "연간 추정")
                .set(OPEX, "F6", "T01").set(OPEX, "J6", "B100").set(OPEX, "AF6", 1)
                .bytes();

        assertThat(parse(file, null).fileYear()).isNull();
    }

    @Test
    void 실적_블록이_없으면_파일_원장_연도를_정하지_않는다() {
        byte[] file = TestWorkbook.withCodeSheets().answerBoundary(SEPTEMBER)
                .block(OPEX, 4, 5, "Q", "'27년 계획", "연간 계획")
                .set(OPEX, "F6", "T01").set(OPEX, "J6", "B100").set(OPEX, "R6", 1)
                .bytes();

        assertThat(parse(file, null).fileYear()).isNull();
    }

    private ParsedWorkbook parse(byte[] file, Integer submittedThroughMonth) {
        return parser.parse(ATTACHMENT_1, new ByteArrayInputStream(file), submittedThroughMonth);
    }

    /** 해당 코드 경고의 위치(칸이 있으면 칸, 없으면 시트). 시험하지 않는 시트의 누락 경고와 섞이지 않게 코드로 거른다. */
    private static List<String> warningsAt(ParsedWorkbook result, ParseWarningCode code) {
        return result.warnings().stream().filter(w -> w.code() == code)
                .map(w -> w.cell() != null ? w.cell() : w.sheet()).toList();
    }

    private static ParsedRow row(ParsedWorkbook result, String sheet, int sourceRow) {
        return result.rows().stream()
                .filter(r -> r.sheet().equals(sheet) && r.sourceRow() == sourceRow)
                .findFirst().orElseThrow();
    }

    private static ParsedCell cell(ParsedWorkbook result, String sheet, String ref) {
        int sourceRow = Integer.parseInt(ref.replaceAll("\\D", ""));
        List<ParsedCell> cells = row(result, sheet, sourceRow).cells();
        return cells.stream().filter(c -> c.cell().equals(ref)).findFirst().orElseThrow();
    }
}
