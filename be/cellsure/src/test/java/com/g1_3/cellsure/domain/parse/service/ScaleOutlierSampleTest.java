package com.g1_3.cellsure.domain.parse.service;

import static org.assertj.core.api.Assertions.assertThat;

import com.g1_3.cellsure.domain.parse.model.ParseWarning;
import com.g1_3.cellsure.domain.parse.model.ParseWarningCode;
import com.g1_3.cellsure.domain.parse.layout.TemplateLayout;
import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.function.DoubleUnaryOperator;
import java.util.stream.Stream;
import org.apache.poi.ss.usermodel.Cell;
import org.apache.poi.ss.usermodel.Workbook;
import org.apache.poi.xssf.usermodel.XSSFWorkbook;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;

/**
 * CELL-226 실제 파일 확인. S02 연간 60개 정상본에서 오탐이 없고, AI/Data E03 생성기(ai-data/outlier_set.py mutation_spec)와
 * 같은 위치·배수로 심은 6가지 이상치를 그 칸에서 잡는지 본다. 세트는 저장소에 없어 CELLSURE_S02_DIR이 있을 때만 돈다.
 * 위치: OpEx SOLO 줄 11행·'26년 실적 9월(BB), 매출 첫 줄 5행·'26년 실적 9월(AS).
 */
@EnabledIfEnvironmentVariable(named = "CELLSURE_S02_DIR", matches = ".+")
class ScaleOutlierSampleTest {

    static final String OPEX = "OpEx_세부_IFRS15後";
    static final String REVENUE = "매출_세부_IFRS15後";
    static final String BASE_FILE = "합성_첨부1_조직A_2026-09.xlsx";

    final Path dir = Path.of(System.getenv("CELLSURE_S02_DIR"));
    final TemplateLayout layout = TemplateLayout.fromClasspath("template-layouts/attachment1.json");
    final WorkbookParser parser = new WorkbookParser();

    record Mutation(String code, String sheet, String cell, DoubleUnaryOperator change, String reasonWord) {
    }

    @Test
    void S02_정상본_60개에서_오탐이_없다() throws IOException {
        List<String> falsePositives = new ArrayList<>();
        try (Stream<Path> files = Files.list(dir)) {
            List<Path> xlsx = files.filter(p -> p.toString().endsWith(".xlsx")).sorted().toList();
            assertThat(xlsx).hasSize(60);
            for (Path file : xlsx) {
                outliers(open(file), 0).forEach(w -> falsePositives.add(file.getFileName() + " " + w));
            }
        }
        assertThat(falsePositives).isEmpty();
    }

    @Test
    void E03과_같은_6가지_이상치를_심은_칸에서_잡는다() {
        List<Mutation> mutations = List.of(
                new Mutation("E4", OPEX, "BB11", v -> v * 1000, "배로"),
                new Mutation("E17_HIGH", OPEX, "BB11", v -> v * 100, "배로"),
                new Mutation("E17_LOW", OPEX, "BB11", v -> Math.max(1, Math.floor(v / 100)), "1/50 미만"),
                new Mutation("E17_NEG", OPEX, "BB11", v -> -Math.abs(v) * 100, "배로"),
                new Mutation("E17_TRILLION", OPEX, "BB11", v -> 1_500_000_000d, "절대 규모 상한"),
                new Mutation("E4_REV", REVENUE, "AS5", v -> v * 1000, "배로"));
        assertThat(outliers(open(dir.resolve(BASE_FILE)), 9)).isEmpty();
        for (Mutation m : mutations) {
            Workbook workbook = open(dir.resolve(BASE_FILE));
            Cell cell = cell(workbook, m.sheet(), m.cell());
            cell.setCellValue(m.change().applyAsDouble(cell.getNumericCellValue()));
            List<ParseWarning> found = outliers(workbook, 9);
            assertThat(found).as(m.code()).hasSize(1);
            assertThat(found.getFirst().sheet()).as(m.code()).isEqualTo(m.sheet());
            assertThat(found.getFirst().cell()).as(m.code()).isEqualTo(m.cell());
            assertThat(found.getFirst().detail()).as(m.code()).contains(m.reasonWord());
        }
    }

    private List<ParseWarning> outliers(Workbook workbook, int throughMonth) {
        return parser.parse(layout, () -> workbook, throughMonth == 0 ? null : throughMonth).warnings().stream()
                .filter(w -> w.code() == ParseWarningCode.SCALE_OUTLIER)
                .toList();
    }

    private static Cell cell(Workbook workbook, String sheet, String ref) {
        var address = new org.apache.poi.ss.util.CellReference(ref);
        return workbook.getSheet(sheet).getRow(address.getRow()).getCell(address.getCol());
    }

    private static Workbook open(Path file) {
        try (InputStream in = Files.newInputStream(file)) {
            return new XSSFWorkbook(in);
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }
}
