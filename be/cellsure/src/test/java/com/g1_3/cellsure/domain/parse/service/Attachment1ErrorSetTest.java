package com.g1_3.cellsure.domain.parse.service;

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
import java.util.function.Function;
import java.util.stream.Collectors;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;

import com.g1_3.cellsure.domain.parse.layout.TemplateLayout;
import com.g1_3.cellsure.domain.parse.model.ParseWarning;
import com.g1_3.cellsure.domain.parse.model.ParseWarningCode;
import com.g1_3.cellsure.domain.parse.model.ParsedWorkbook;

/**
 * 오류 변형 세트(AI/Data E02_차단7)로 파일 단위 차단(FN-UP-05, CELL-155)을 확인한다. 업로드와 같은 순서(파싱 → 정규화 →
 * FileBlockPolicy)로 판정하고, manifest의 기대 처리(차단·확인 필요)와 정답표의 오류 위치가 맞는지 본다.
 * 세트에는 현업 코드 형식 값이 있어 저장소에 없다. CELLSURE_ERROR_SET_DIR이 있을 때만 돈다.
 */
@EnabledIfEnvironmentVariable(named = "CELLSURE_ERROR_SET_DIR", matches = ".+")
class Attachment1ErrorSetTest {

    static final String BLOCK = "차단";
    static final String REVIEW = "확인 필요";
    /** 정답표 셀이 "-"면 시트 전체에 대한 오류다(시트 누락). */
    static final String WHOLE_SHEET = "-";
    /** 시나리오 ID 끝부분 → 기대 경고. 오류 정의서의 E 번호와 BE 경고 이름의 대응이다. */
    static final Map<String, ParseWarningCode> CODE_BY_SCENARIO = Map.of(
            "E3", ParseWarningCode.VALUE_NOT_NUMERIC,
            "E6", ParseWarningCode.CODE_NOT_FOUND,
            "E11", ParseWarningCode.DUPLICATE_ROW_KEY,
            "E14", ParseWarningCode.SUM_MISMATCH,
            "E20", ParseWarningCode.SHEET_MISSING,
            "VALUE_UNDECIDED", ParseWarningCode.VALUE_UNDECIDED,
            "CODE_NA", ParseWarningCode.LOOKUP_PARTIAL_NA);

    final Path setDir = Path.of(System.getenv("CELLSURE_ERROR_SET_DIR"));
    final TemplateLayout layout = TemplateLayout.fromClasspath("template-layouts/attachment1.json");
    final WorkbookParser parser = new WorkbookParser();

    @Test
    void 오류_세트의_파일마다_기대_처리대로_차단되거나_확인_필요로_남는다() throws IOException {
        Map<String, Map<String, String>> truthByFile = readCsv("정답표_첨부1.csv").stream()
                .collect(Collectors.toMap(t -> t.get("파일"), Function.identity()));
        List<Map<String, String>> manifest = readCsv("manifest.csv");
        List<String> mismatches = new ArrayList<>();

        for (Map<String, String> entry : manifest) {
            String file = entry.get("파일명");
            String scenario = entry.get("시나리오 ID").substring(entry.get("시나리오 ID").indexOf('-') + 1);
            ParseWarningCode expected = CODE_BY_SCENARIO.get(scenario);
            Map<String, String> truth = truthByFile.get(file);
            List<ParseWarning> warnings = judge(file);
            List<ParseWarning> blocking = FileBlockPolicy.blocking(warnings);

            boolean blocked = !blocking.isEmpty();
            if (blocked != BLOCK.equals(entry.get("기대 처리"))) {
                mismatches.add(file + " 기대=" + entry.get("기대 처리") + " 실제=" + (blocked ? BLOCK : REVIEW)
                        + " 차단 경고=" + describe(blocking));
            }
            boolean found = warnings.stream().anyMatch(w -> w.code() == expected
                    && truth.get("시트").equals(w.sheet())
                    && (WHOLE_SHEET.equals(truth.get("셀")) || truth.get("셀").equals(w.cell())));
            if (!found) {
                mismatches.add(file + " " + expected + "@" + truth.get("시트") + "!" + truth.get("셀")
                        + " 경고 없음. 실제 경고=" + describe(warnings));
            }
        }

        assertThat(manifest).hasSize(CODE_BY_SCENARIO.size());
        assertThat(mismatches).as(String.join("\n", mismatches)).isEmpty();
    }

    /** 업로드(WorkbookLoadService.loadAttachment1)와 같은 순서로 경고를 모은다. 조직 대조는 모든 사업부를 등록된 것으로 본다. */
    private List<ParseWarning> judge(String file) throws IOException {
        try (InputStream in = Files.newInputStream(setDir.resolve(file))) {
            ParsedWorkbook parsed = parser.parse(layout, in, null);
            List<ParseWarning> warnings = new ArrayList<>(parsed.warnings());
            Map<String, Long> organizations = new HashMap<>();
            NormalizedRows.divisionCodes(parsed.rows()).forEach(code -> organizations.put(code, 1L));
            NormalizedRows.of(layout, parsed.rows(), organizations, warnings);
            return warnings;
        }
    }

    private static String describe(List<ParseWarning> warnings) {
        return warnings.stream().map(w -> w.code() + "@" + w.sheet() + "!" + w.cell()).limit(10).toList().toString();
    }

    /** shortcut: 따옴표 안 쉼표를 처리하지 않는다. 이 세트의 manifest·정답표 값에는 쉼표가 없다. */
    private List<Map<String, String>> readCsv(String name) throws IOException {
        List<String> lines = Files.readAllLines(setDir.resolve(name), StandardCharsets.UTF_8);
        String[] header = lines.getFirst().replace("﻿", "").split(",", -1);
        return lines.stream().skip(1).filter(line -> !line.isBlank()).map(line -> {
            String[] values = line.split(",", -1);
            Map<String, String> row = new HashMap<>();
            for (int i = 0; i < header.length; i++) {
                row.put(header[i], i < values.length ? values[i] : "");
            }
            return row;
        }).toList();
    }
}
