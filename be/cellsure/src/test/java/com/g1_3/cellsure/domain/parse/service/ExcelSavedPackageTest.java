package com.g1_3.cellsure.domain.parse.service;

import static com.g1_3.cellsure.domain.parse.TestWorkbook.OPEX;
import static com.g1_3.cellsure.domain.parse.TestWorkbook.SALES;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.tuple;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.YearMonth;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.function.UnaryOperator;
import java.util.regex.MatchResult;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;
import java.util.zip.ZipOutputStream;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import com.g1_3.cellsure.domain.parse.TestWorkbook;
import com.g1_3.cellsure.domain.parse.layout.TemplateLayout;
import com.g1_3.cellsure.domain.parse.model.ParsedWorkbook;

/**
 * CELL-159: Windows Excel이 저장한 xlsx를 올렸을 때 파서가 실패하는지 본다. 업무 파일을 저장소에 두지 않으므로,
 * POI가 만든 합성 파일을 엑셀이 저장하는 방식(한글 발음 정보가 붙은 서식 문자열, inlineStr, 수식 계산값 문자열,
 * x14ac 속성, calcChain, 데이터 설명자가 있는 zip)으로 다시 써서 원본과 같은 결과가 나오는지 비교한다.
 *
 * <p>확인하지 않은 것: 실제 Windows Excel이 저장한 파일, Strict OOXML, NFC/NFD로 다르게 저장된 시트 이름.
 * 실제 파일로 확인하기 전까지 CELL-159는 닫지 않는다.
 */
class ExcelSavedPackageTest {

    private static final TemplateLayout ATTACHMENT_1 = TemplateLayout.fromClasspath("template-layouts/attachment1.json");
    private static final YearMonth SEPTEMBER = YearMonth.of(2026, 9);
    private static final Pattern SHARED_STRING = Pattern.compile("<si><t[^>]*>([^<]*)</t></si>");
    private static final Pattern STRING_CELL = Pattern.compile("<c ([^>]*?)t=\"s\"([^>]*)><v>(\\d+)</v></c>");
    private static final Pattern NUMBER_CELL = Pattern.compile("<c ([^>]*?)><v>([^<]+)</v></c>");

    @TempDir
    Path directory;

    @Test
    void 한글_발음_정보가_붙은_서식_문자열도_같은_결과로_읽는다() throws IOException {
        assertSameAsOriginal(ExcelSavedPackageTest::withRichSharedStrings);
    }

    @Test
    void inlineStr_칸도_같은_결과로_읽는다() throws IOException {
        assertSameAsOriginal(ExcelSavedPackageTest::withInlineStrings);
    }

    @Test
    void 수식_칸의_계산값이_문자열이든_숫자든_같은_결과로_읽는다() throws IOException {
        assertSameAsOriginal(ExcelSavedPackageTest::withFormulaCachedValues);
    }

    @Test
    void 엑셀이_더하는_확장_속성과_계산_순서_파트가_있어도_같은_결과로_읽는다() throws IOException {
        assertSameAsOriginal(ExcelSavedPackageTest::withExcelEnvelope);
    }

    @Test
    void 서식_문자열과_확장_속성을_함께_써도_같은_결과로_읽는다() throws IOException {
        assertSameAsOriginal(parts -> withExcelEnvelope(withRichSharedStrings(parts)));
    }

    private void assertSameAsOriginal(UnaryOperator<Map<String, String>> rewrite) throws IOException {
        byte[] original = sample();
        Path saved = directory.resolve("saved.xlsx");
        Map<String, String> originalParts = unzip(original);
        Map<String, String> rewrittenParts = rewrite.apply(originalParts);
        // 다시 쓰기가 아무것도 바꾸지 못했다면 아래 비교는 아무것도 확인하지 못한다.
        assertThat(rewrittenParts).isNotEqualTo(originalParts);
        Files.write(saved, zip(rewrittenParts));
        WorkbookParser parser = new WorkbookParser();

        ParsedWorkbook expected = parser.parse(ATTACHMENT_1, new ByteArrayInputStream(original), null);
        ParsedWorkbook actual = parser.parse(ATTACHMENT_1, () -> WorkbookParser.open(saved), null);

        assertThat(expected.rows()).isNotEmpty();
        assertThat(actual.rows()).isEqualTo(expected.rows());
        assertThat(actual.warnings()).isEqualTo(expected.warnings());
        assertThat(actual.boundary()).isEqualTo(expected.boundary());
        // 수식이 채운 칸은 autoFilled로 따로 표시하는 것이 원래 동작이라 그 목록은 비교하지 않는다.
        assertThat(actual.sheets()).extracting(ParsedWorkbook.ReadSheet::name, sheet -> sheet.display().labels(),
                sheet -> sheet.display().headerRows())
                .isEqualTo(expected.sheets().stream().map(sheet -> tuple(sheet.name(), sheet.display().labels(),
                        sheet.display().headerRows())).toList());
    }

    private static byte[] sample() {
        return TestWorkbook.withCodeSheets().answerBoundary(SEPTEMBER).opexLabels()
                .block(OPEX, 4, 5, "Q", "'25년 실적", "연간 계획")
                .block(OPEX, 4, 5, "AS", "'26년 실적", "연간 추정")
                .set(OPEX, "F6", "T01").set(OPEX, "J6", "B100").set(OPEX, "R6", 100).set(OPEX, "S6", 12.5).set(OPEX, "BB6", 9)
                .block(SALES, 3, 4, "H", "'25년 실적", "연간 계획")
                .set(SALES, "A16", "사업부나").set(SALES, "B16", "관리분류가").set(SALES, "I16", 500)
                .bytes();
    }

    /** 엑셀은 한글 문자열에 서식 구간과 발음(rPh) 정보를 붙여 저장한다. */
    private static Map<String, String> withRichSharedStrings(Map<String, String> parts) {
        return replace(parts, "xl/sharedStrings.xml", xml -> SHARED_STRING.matcher(xml).replaceAll(match ->
                "<si><r><rPr><sz val=\"11\"/><rFont val=\"맑은 고딕\"/></rPr><t xml:space=\"preserve\">"
                        + Matcher.quoteReplacement(match.group(1)) + "</t></r><rPh sb=\"0\" eb=\"1\"><t>ㄱ</t></rPh>"
                        + "<phoneticPr fontId=\"1\" type=\"noConversion\"/></si>"));
    }

    private static Map<String, String> withInlineStrings(Map<String, String> parts) {
        List<String> strings = SHARED_STRING.matcher(parts.get("xl/sharedStrings.xml")).results()
                .map(match -> match.group(1)).toList();
        return replaceSheets(parts, xml -> STRING_CELL.matcher(xml).replaceAll(match -> "<c "
                + Matcher.quoteReplacement(match.group(1) + "t=\"inlineStr\"" + match.group(2)) + "><is><t>"
                + Matcher.quoteReplacement(strings.get(Integer.parseInt(match.group(3)))) + "</t></is></c>"));
    }

    /** 숫자 칸은 수식 칸(<f> + 저장된 계산값)으로, 문자열 칸은 계산값이 문자열인 수식 칸(t="str")으로 바꾼다. */
    private static Map<String, String> withFormulaCachedValues(Map<String, String> parts) {
        List<String> strings = SHARED_STRING.matcher(parts.get("xl/sharedStrings.xml")).results()
                .map(match -> match.group(1)).toList();
        return replaceSheets(parts, xml -> NUMBER_CELL.matcher(STRING_CELL.matcher(xml).replaceAll(match -> {
            String text = strings.get(Integer.parseInt(match.group(3)));
            return "<c " + Matcher.quoteReplacement(match.group(1) + "t=\"str\"" + match.group(2)) + "><f>\""
                    + Matcher.quoteReplacement(text) + "\"</f><v>" + Matcher.quoteReplacement(text) + "</v></c>";
        })).replaceAll((MatchResult match) -> "<c " + Matcher.quoteReplacement(match.group(1)) + "><f>"
                + Matcher.quoteReplacement(match.group(2)) + "</f><v>" + Matcher.quoteReplacement(match.group(2)) + "</v></c>"));
    }

    private static Map<String, String> withExcelEnvelope(Map<String, String> parts) {
        Map<String, String> result = replaceSheets(parts, xml -> xml
                .replace("<worksheet xmlns=\"http://schemas.openxmlformats.org/spreadsheetml/2006/main\"",
                        "<worksheet xmlns=\"http://schemas.openxmlformats.org/spreadsheetml/2006/main\""
                                + " xmlns:mc=\"http://schemas.openxmlformats.org/markup-compatibility/2006\""
                                + " xmlns:x14ac=\"http://schemas.microsoft.com/office/spreadsheetml/2009/9/ac\""
                                + " mc:Ignorable=\"x14ac\"")
                .replaceAll("<row r=\"(\\d+)\"", "<row r=\"$1\" x14ac:dyDescent=\"0.3\""));
        result.put("xl/calcChain.xml", "<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>"
                + "<calcChain xmlns=\"http://schemas.openxmlformats.org/spreadsheetml/2006/main\"><c r=\"R6\" i=\"1\"/></calcChain>");
        result.computeIfPresent("[Content_Types].xml", (name, xml) -> xml.replace("</Types>",
                "<Override PartName=\"/xl/calcChain.xml\" ContentType=\"application/vnd.openxmlformats-officedocument."
                        + "spreadsheetml.calcChain+xml\"/></Types>"));
        result.computeIfPresent("xl/_rels/workbook.xml.rels", (name, xml) -> xml.replace("</Relationships>",
                "<Relationship Id=\"rIdCalc\" Type=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
                        + "calcChain\" Target=\"calcChain.xml\"/></Relationships>"));
        return result;
    }

    private static Map<String, String> replaceSheets(Map<String, String> parts, UnaryOperator<String> rewrite) {
        Map<String, String> result = new LinkedHashMap<>(parts);
        parts.keySet().stream().filter(name -> name.startsWith("xl/worksheets/sheet"))
                .forEach(name -> result.put(name, rewrite.apply(parts.get(name))));
        return result;
    }

    private static Map<String, String> replace(Map<String, String> parts, String name, UnaryOperator<String> rewrite) {
        Map<String, String> result = new LinkedHashMap<>(parts);
        result.put(name, rewrite.apply(parts.get(name)));
        return result;
    }

    private static Map<String, String> unzip(byte[] file) throws IOException {
        Map<String, String> parts = new LinkedHashMap<>();
        try (ZipInputStream zip = new ZipInputStream(new ByteArrayInputStream(file))) {
            for (ZipEntry entry = zip.getNextEntry(); entry != null; entry = zip.getNextEntry()) {
                parts.put(entry.getName(), new String(zip.readAllBytes(), StandardCharsets.UTF_8));
            }
        }
        return parts;
    }

    /** 크기를 미리 적지 않으면 항목마다 데이터 설명자가 붙는다. 엑셀이 저장한 zip도 이 모양이다. */
    private static byte[] zip(Map<String, String> parts) {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        try (ZipOutputStream zip = new ZipOutputStream(out)) {
            List<String> names = new ArrayList<>(parts.keySet());
            for (String name : names) {
                zip.putNextEntry(new ZipEntry(name));
                zip.write(parts.get(name).getBytes(StandardCharsets.UTF_8));
                zip.closeEntry();
            }
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
        return out.toByteArray();
    }
}
