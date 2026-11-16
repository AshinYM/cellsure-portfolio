package com.g1_3.cellsure.domain.parse;

import static org.assertj.core.api.Assertions.assertThat;

import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.stream.Collectors;
import java.util.stream.Stream;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;

import com.g1_3.cellsure.domain.parse.layout.TemplateLayout;
import com.g1_3.cellsure.domain.parse.model.ParseWarningCode;
import com.g1_3.cellsure.domain.parse.model.ParsedCell;
import com.g1_3.cellsure.domain.parse.model.ParsedRow;
import com.g1_3.cellsure.domain.parse.model.ParsedWorkbook;
import com.g1_3.cellsure.domain.parse.service.WorkbookParser;

/**
 * CELL-64 완료 조건: 합성 샘플(AI/Data 제공)의 조직·계정·기간이 정답표와 일치.
 * CELLSURE_SAMPLE_DIR는 세트 폴더 하나(S01_시연7, S02_연간60)이고 파일 목록은 manifest.csv에서 읽는다.
 * 샘플에는 현업 코드가 있어 저장소에 없다. CELLSURE_SAMPLE_DIR(샘플 out 폴더)이 있을 때만 돈다.
 */
@EnabledIfEnvironmentVariable(named = "CELLSURE_SAMPLE_DIR", matches = ".+")
class Attachment1SampleTest {

    static final List<String> COMPARED_KINDS = List.of("입력", "빈 칸");

    final Path sampleDir = Path.of(System.getenv("CELLSURE_SAMPLE_DIR"));
    final TemplateLayout layout = TemplateLayout.fromClasspath("template-layouts/attachment1.json");
    final WorkbookParser parser = new WorkbookParser();

    @Test
    void 합성_샘플의_입력_칸_조직_계정_기간_값_유형이_정답표와_일치한다() throws IOException {
        List<Map<String, String>> truth = readTruth(sampleDir);
        Map<String, ParsedWorkbook> results = parseAll(truth);
        // 팀Code 칸에 실본부코드를 넣은 오류 줄(README 오류 ②). 정답표는 원래 의도한 팀을 적어 두었으므로
        // 이 줄은 필드 비교에서 빼고, 파서가 그 칸을 코드표에 없는 코드로 경고했는지 본다.
        List<Map<String, String>> plantedCodeErrors = truth.stream()
                .filter(t -> t.get("칸 종류").equals("코드") && t.get("기대 상태").startsWith("확인 필요"))
                .toList();
        Set<String> plantedRows = plantedCodeErrors.stream().map(Attachment1SampleTest::rowKey).collect(Collectors.toSet());

        List<String> mismatches = new ArrayList<>();
        Map<String, Map<String, String>> actualByFile = new HashMap<>();
        results.forEach((file, result) -> actualByFile.put(file, describeAll(result)));
        int compared = 0;
        for (Map<String, String> t : truth) {
            if (!COMPARED_KINDS.contains(t.get("칸 종류")) || plantedRows.contains(rowKey(t))) {
                continue;
            }
            compared++;
            boolean withTeam = !t.get("팀코드").isEmpty();
            String expected = String.join("|", t.get("사업부코드"), t.get("팀코드"), t.get("예산코드"), t.get("계정"),
                    t.get("기간"), t.get("값 유형"));
            String actual = actualByFile.get(t.get("파일")).getOrDefault(cellKey(t), "(없음)");
            String got = withTeam ? actual : actual.replaceFirst("^([^|]*)\\|[^|]*\\|", "$1||");
            if (!expected.equals(got)) {
                mismatches.add(t.get("파일") + " " + cellKey(t) + " 기대=" + expected + " 실제=" + got);
            }
        }

        // S01의 입력·빈 칸은 약 4,900개, S02는 약 9만 5천 개다. 비교가 통째로 빠지는 실수를 막는 하한이다.
        assertThat(compared).isGreaterThan(4000);
        assertThat(mismatches).as(mismatches.size() + "칸 불일치\n" + String.join("\n", mismatches.stream().limit(20).toList()))
                .isEmpty();
        assertThat(plantedCodeErrors).allSatisfy(t -> assertThat(results.get(t.get("파일")).warnings())
                .anySatisfy(w -> {
                    assertThat(w.code()).isEqualTo(ParseWarningCode.CODE_LEVEL_MISMATCH);
                    assertThat(w.sheet() + "!" + w.cell()).isEqualTo(cellKey(t));
                }));
    }

    /** CELL-90 완료 조건: 심은 오류 의심 사례가 확인 필요 칸으로 표시된다. 표시가 남는 칸은 심은 칸뿐이다. */
    @Test
    void 합성_샘플에_심은_오류_의심_사례만_확인_필요로_표시된다() throws IOException {
        List<Map<String, String>> truth = readTruth(sampleDir);
        Map<String, ParsedWorkbook> results = parseAll(truth);
        // 입력 칸의 확인 필요 후보(확정 실적 변동)는 승인본과 비교해야 드러나서 CELL-89가 본다.
        Map<String, ParseWarningCode> codeByKind = Map.of(
                "입력 칸이 아닌 곳", ParseWarningCode.OUTSIDE_INPUT_CELL,
                "코드", ParseWarningCode.CODE_LEVEL_MISMATCH);
        List<String> planted = truth.stream()
                .filter(t -> t.get("기대 상태").startsWith("확인 필요") && codeByKind.containsKey(t.get("칸 종류")))
                .map(t -> t.get("파일") + " " + cellKey(t) + " " + codeByKind.get(t.get("칸 종류")))
                .toList();
        Set<ParseWarningCode> suspects = Set.of(ParseWarningCode.OUTSIDE_INPUT_CELL, ParseWarningCode.CODE_LEVEL_MISMATCH,
                ParseWarningCode.CODE_TYPO, ParseWarningCode.CODE_NOT_FOUND, ParseWarningCode.VALUE_NOT_NUMERIC,
                ParseWarningCode.VALUE_UNDECIDED);
        List<String> flagged = new ArrayList<>();
        results.forEach((file, result) -> result.warnings().stream().filter(w -> suspects.contains(w.code()))
                .forEach(w -> flagged.add(file + " " + w.sheet() + "!" + w.cell() + " " + w.code())));

        // S01은 조직 3곳 v2 × (P열 입력, 팀Code 칸 실본부코드) 6칸, 오류가 없는 S02는 0칸이다. 정답표와 정확히 같아야 한다.
        assertThat(flagged).containsExactlyInAnyOrderElementsOf(planted);
    }

    private Map<String, ParsedWorkbook> parseAll(List<Map<String, String>> truth) throws IOException {
        SampleManifest manifest = SampleManifest.read(sampleDir);
        Map<String, ParsedWorkbook> results = new HashMap<>();
        for (SampleManifest.Entry entry : manifest.entries()) {
            try (InputStream in = Files.newInputStream(sampleDir.resolve(entry.file()))) {
                ParsedWorkbook result = parser.parse(layout, in, null);
                // 지정 월 없이 답안지 머리글에서 읽은 경계가 manifest의 기준월과 같아야 한다
                assertThat(result.boundary()).as(entry.file() + " 경계 월").isEqualTo(entry.baseMonth());
                results.put(entry.file(), result);
            }
        }
        assertThat(results).isNotEmpty().hasSize(manifest.entries().size());
        assertThat(results.keySet()).containsExactlyInAnyOrderElementsOf(
                truth.stream().map(t -> t.get("파일")).distinct().toList());
        return results;
    }

    /** 시트!칸 → "사업부|팀|예산코드|계정|기간|값 유형" */
    private static Map<String, String> describeAll(ParsedWorkbook result) {
        Map<String, String> byCell = new HashMap<>();
        for (ParsedRow row : result.rows()) {
            for (ParsedCell cell : row.cells()) {
                byCell.put(row.sheet() + "!" + cell.cell(), String.join("|",
                        orEmpty(row.organization().divisionCode()), orEmpty(row.organization().teamCode()),
                        orEmpty(row.account().budgetCode()), orEmpty(row.account().accountName()),
                        cell.period().toString(), cell.valueType().label()));
            }
        }
        return byCell;
    }

    /** 시험이 읽는 정답표 열. S02 정답표는 19만 행이라 나머지 열은 버리고 같은 값 문자열은 하나만 둔다. */
    static final Set<String> TRUTH_COLUMNS = Set.of("파일", "시트", "셀", "사업부코드", "팀코드", "예산코드", "계정", "기간",
            "값 유형", "칸 종류", "값", "기대 상태", "사례 종류", "비교 기준 값");

    static List<Map<String, String>> readTruth(Path sampleDir) throws IOException {
        List<String> header = new ArrayList<>();
        try (Stream<String> lines = Files.lines(sampleDir.resolve("정답표_첨부1.csv"), StandardCharsets.UTF_8)) {
            // shortcut: 따옴표 안 쉼표를 처리하지 않는다. 읽는 앞쪽 열에는 쉼표가 없다.
            return lines.map(line -> {
                String[] values = line.split(",", -1);
                if (header.isEmpty()) {
                    header.addAll(List.of(line.replace("\uFEFF", "").split(",", -1)));
                    return null;
                }
                Map<String, String> row = new HashMap<>();
                for (int i = 0; i < header.size() && i < values.length; i++) {
                    if (TRUTH_COLUMNS.contains(header.get(i))) {
                        row.put(header.get(i), values[i].intern());
                    }
                }
                return Map.copyOf(row);
            }).filter(Objects::nonNull).toList();
        }
    }

    static String cellKey(Map<String, String> t) {
        return t.get("시트") + "!" + t.get("셀");
    }

    static String rowKey(Map<String, String> t) {
        return t.get("파일") + " " + t.get("시트") + " " + t.get("셀").replaceAll("\\D", "");
    }

    private static String orEmpty(String value) {
        return value == null ? "" : value;
    }
}
