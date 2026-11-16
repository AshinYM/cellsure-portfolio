package com.g1_3.cellsure.domain.parse;

import static org.assertj.core.api.Assertions.assertThat;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Collectors;

import org.apache.poi.ss.usermodel.Cell;
import org.apache.poi.ss.usermodel.CellType;
import org.apache.poi.ss.util.CellReference;
import org.apache.poi.xssf.usermodel.XSSFWorkbook;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.export.repository.ExportQueryRepository;
import com.g1_3.cellsure.domain.export.service.ApprovedWorkbookWriter;
import com.g1_3.cellsure.domain.export.service.ApprovedWorkbookWriter.ApprovedCell;
import com.g1_3.cellsure.domain.gap.entity.ComparisonKind;
import com.g1_3.cellsure.domain.gap.service.ConfirmedValueCheck;
import com.g1_3.cellsure.domain.gap.service.ConfirmedValueCheck.Change;
import com.g1_3.cellsure.domain.gap.service.GapCellDraft;
import com.g1_3.cellsure.domain.gap.service.GapEngine;
import com.g1_3.cellsure.domain.gap.service.GapPolicy;
import com.g1_3.cellsure.domain.parse.repository.ParseResultRepository;
import com.g1_3.cellsure.domain.parse.repository.ParseResultRepository.ConfirmedValueChange;
import com.g1_3.cellsure.domain.parse.service.WorkbookLoadService;
import com.g1_3.cellsure.domain.parse.service.WorkbookLoadService.LoadResult;
import com.g1_3.cellsure.domain.version.repository.ParsedDataQueryRepository;
import com.g1_3.cellsure.domain.version.service.ComparableCell;

/**
 * CELL-65 완료 조건을 합성 샘플 세트(manifest.csv의 파일 전체)로 확인한다: 정답표의 입력·빈 칸이 모두 같은 시트·셀로 적재되고,
 * 정규값(천원)이 정답 값과 같으며(빈 칸은 0, 원본값 없음), 심은 코드 오류 줄만 확인 필요다.
 * 샘플에는 현업 코드가 있어 저장소에 없다. CELLSURE_SAMPLE_DIR이 있을 때만 돈다. 실제 DB에 넣고 롤백한다.
 */
@EnabledIfEnvironmentVariable(named = "CELLSURE_SAMPLE_DIR", matches = ".+")
@SpringBootTest
@Transactional
class Attachment1SampleLoadTest {


    final Path sampleDir = Path.of(System.getenv("CELLSURE_SAMPLE_DIR"));

    @Autowired
    JdbcTemplate jdbc;

    @Autowired
    WorkbookLoadService loadService;

    @Autowired
    ParsedDataQueryRepository parsedDataQueryRepository;

    @Autowired
    ParseResultRepository parseResultRepository;

    @Autowired
    ExportQueryRepository exportQueryRepository;

    @Test
    void 합성_샘플의_입력_칸이_정답_값으로_추적_가능하게_적재된다() throws IOException {
        List<Map<String, String>> truth = Attachment1SampleTest.readTruth(sampleDir);
        long revision = insertTemplateRevision();
        Map<String, Long> runByFile = loadAll(truth, revision);

        Set<String> plantedCodeRows = truth.stream()
                .filter(t -> t.get("칸 종류").equals("코드") && t.get("기대 상태").startsWith("확인 필요"))
                .map(Attachment1SampleTest::rowKey)
                .collect(Collectors.toSet());
        List<String> mismatches = new ArrayList<>();
        int compared = 0;
        Map<String, Map<String, Map<String, Object>>> loadedByFile = new HashMap<>();
        for (Map<String, String> t : truth) {
            String kind = t.get("칸 종류");
            if (!kind.equals("입력") && !kind.equals("빈 칸")) {
                continue;
            }
            compared++;
            Map<String, Object> loaded = loadedByFile
                    .computeIfAbsent(t.get("파일"), file -> loadedCells(runByFile.get(file)))
                    .get(Attachment1SampleTest.cellKey(t));
            String expected = describe(kind.equals("빈 칸") ? "0" : t.get("값"),
                    kind.equals("빈 칸") ? null : t.get("값"),
                    plantedCodeRows.contains(Attachment1SampleTest.rowKey(t)) ? "NEEDS_REVIEW" : "RECOGNIZED");
            String actual = loaded == null ? "(없음)" : describe(
                    ((BigDecimal) loaded.get("cell_value_normalized_value")).stripTrailingZeros().toPlainString(),
                    (String) loaded.get("cell_value_raw_value"), (String) loaded.get("cell_value_recognition_status"));
            if (!expected.equals(actual)) {
                mismatches.add(t.get("파일") + " " + Attachment1SampleTest.cellKey(t) + " 기대=" + expected + " 실제=" + actual);
            }
        }

        assertThat(compared).isGreaterThan(4000);
        assertThat(mismatches).as(mismatches.size() + "칸 불일치\n" + String.join("\n", mismatches.stream().limit(20).toList()))
                .isEmpty();
    }

    /**
     * CELL-89 완료 조건: 심은 확정값 변동이 갭이 아니라 확인 필요 칸으로 표시된다. 비교 기준은 manifest의 비교 기준 파일
     * (직전 승인본)이다. S01은 v2마다 '25년 실적 1칸이고 오류를 고친 v2r은 0칸, S02는 확정값을 바꾸지 않아 0칸이다.
     */
    @Test
    void 심은_확정값_변동만_승인본_대비_확인_필요로_남고_갭이_아니다() throws IOException {
        List<Map<String, String>> truth = Attachment1SampleTest.readTruth(sampleDir);
        Map<String, Long> runByFile = loadAll(truth, insertTemplateRevision());
        List<String> planted = truth.stream()
                .filter(t -> t.get("사례 종류").startsWith("확정값 변동"))
                .map(t -> t.get("파일") + " " + Attachment1SampleTest.cellKey(t) + " " + t.get("비교 기준 값") + "→" + t.get("값"))
                .toList();
        GapPolicy syn01 = new GapPolicy(new BigDecimal("0.05"), new BigDecimal("20000"), "OR");

        List<String> flagged = new ArrayList<>();
        for (SampleManifest.Entry entry : SampleManifest.read(sampleDir).entries()) {
            if (entry.baselineFile() == null) {
                continue;
            }
            String file = entry.file();
            long current = runByFile.get(file);
            long baseline = runByFile.get(entry.baselineFile());
            List<ComparableCell> baselineCells = parsedDataQueryRepository.findCells(baseline, null, null);
            List<ComparableCell> currentCells = parsedDataQueryRepository.findCells(current, null, null);
            List<Change> changes = ConfirmedValueCheck.compare(baselineCells, currentCells);
            Set<Long> gapCells = GapEngine.compare(ComparisonKind.PREVIOUS_VS_CURRENT, baselineCells, currentCells, syn01)
                    .stream().map(GapCellDraft::currentCellValueId).collect(Collectors.toSet());
            assertThat(changes).allSatisfy(c -> assertThat(gapCells).doesNotContain(c.current().cellValueId()));

            parseResultRepository.insertConfirmedValueChanges(current, baseline, changes.stream()
                    .map(c -> new ConfirmedValueChange(c.current().dataRowId(), c.current().cellValueSourceCell(),
                            Map.of("message", "확정값 변동")))
                    .toList());
            Map<String, String> sheetByRange = new HashMap<>();
            jdbc.query("""
                    select i.parse_issue_source_range, s.version_sheet_sheet_name from parse_issues i
                    join version_sheets s on s.version_sheet_id = i.version_sheet_id
                    where i.current_parse_run_id = ? and i.baseline_parse_run_id = ?
                      and i.parse_issue_issue_type = 'CONFIRMED_VALUE_CHANGED'
                    """, rs -> {
                sheetByRange.put(rs.getString(1), rs.getString(2));
            }, current, baseline);
            changes.forEach(c -> flagged.add(file + " " + sheetByRange.get(c.current().cellValueSourceCell()) + "!"
                    + c.current().cellValueSourceCell() + " "
                    + c.baseline().cellValueNormalizedValue().stripTrailingZeros().toPlainString() + "→"
                    + c.current().cellValueNormalizedValue().stripTrailingZeros().toPlainString()));
        }

        assertThat(flagged).containsExactlyInAnyOrderElementsOf(planted);
    }

    /** CELL-95 완료 조건: 내려받은 파일의 값이 정답표와 같고, 원본의 수식은 모두 그대로다. */
    @Test
    void 승인_숫자를_원본_사본에_다시_쓰면_값은_정답과_같고_수식은_그대로다() throws IOException {
        List<Map<String, String>> truth = Attachment1SampleTest.readTruth(sampleDir);
        Map<String, Long> runByFile = loadAll(truth, insertTemplateRevision());
        String file = SampleManifest.read(sampleDir).firstWithBaseline().orElseThrow().file();
        byte[] original = Files.readAllBytes(sampleDir.resolve(file));
        List<ApprovedCell> cells = exportQueryRepository.findCells(runByFile.get(file)).stream()
                .map(c -> new ApprovedCell(c.sheet(), c.cell(), c.normalizedValue().divide(c.unitMultiplier())))
                .toList();

        byte[] exported = ApprovedWorkbookWriter.write(original, cells);

        try (XSSFWorkbook before = new XSSFWorkbook(new ByteArrayInputStream(original));
                XSSFWorkbook after = new XSSFWorkbook(new ByteArrayInputStream(exported))) {
            List<String> mismatches = new ArrayList<>();
            int compared = 0;
            for (Map<String, String> t : truth) {
                if (!t.get("파일").equals(file) || !t.get("칸 종류").equals("입력")) {
                    continue;
                }
                compared++;
                CellReference ref = new CellReference(t.get("셀"));
                Cell cell = after.getSheet(t.get("시트")).getRow(ref.getRow()).getCell(ref.getCol());
                if (new BigDecimal(t.get("값")).compareTo(BigDecimal.valueOf(cell.getNumericCellValue())) != 0) {
                    mismatches.add(t.get("셀") + " 기대=" + t.get("값") + " 실제=" + cell.getNumericCellValue());
                }
            }
            assertThat(compared).isGreaterThan(500);
            assertThat(mismatches).isEmpty();
            assertThat(formulas(after)).isNotEmpty().isEqualTo(formulas(before));
        }
    }

    /** 시트!칸 → 수식 */
    private static Map<String, String> formulas(XSSFWorkbook workbook) {
        Map<String, String> byCell = new HashMap<>();
        workbook.forEach(sheet -> sheet.forEach(row -> row.forEach(cell -> {
            if (cell.getCellType() == CellType.FORMULA) {
                byCell.put(sheet.getSheetName() + "!" + cell.getAddress(), cell.getCellFormula());
            }
        })));
        return byCell;
    }

    private Map<String, Long> loadAll(List<Map<String, String>> truth, long revision) throws IOException {
        Map<String, String> divisionByFile = new HashMap<>();
        truth.forEach(t -> divisionByFile.putIfAbsent(t.get("파일"), t.get("사업부코드")));
        long user = jdbc.queryForObject("""
                insert into app_users (app_user_oauth_subject, app_user_email, app_user_display_name, app_user_role)
                values ('sub-sample', 'sample@example.com', 'sample', 'ORG_MEMBER') returning app_user_id
                """, Long.class);
        Map<String, Long> runByFile = new HashMap<>();
        SampleManifest manifest = SampleManifest.read(sampleDir);
        for (SampleManifest.Entry entry : manifest.inUploadOrder()) {
            long version = insertVersion(entry.file(), divisionByFile.get(entry.file()),
                    entry.baseMonth().getMonthValue(), revision, user);
            try (InputStream in = Files.newInputStream(sampleDir.resolve(entry.file()))) {
                LoadResult result = loadService.load(version, revision, in);
                runByFile.put(entry.file(), result.parseRunId());
            }
        }
        assertThat(runByFile).isNotEmpty().hasSize(manifest.entries().size());
        return runByFile;
    }

    private long insertTemplateRevision() throws IOException {
        long template = jdbc.queryForObject("""
                insert into templates (template_key, template_name, template_subject_kind, template_workflow_scope)
                values ('IT-SAMPLE-ATTACHMENT-1', '첨부1', 'TEAM', 'FULL_REVIEW') returning template_id
                """, Long.class);
        long user = jdbc.queryForObject("""
                insert into app_users (app_user_oauth_subject, app_user_email, app_user_display_name, app_user_role)
                values ('sub-template', 'template@example.com', 'template', 'PLANNER') returning app_user_id
                """, Long.class);
        String rules;
        try (InputStream in = getClass().getClassLoader().getResourceAsStream("template-layouts/attachment1.json")) {
            rules = new String(in.readAllBytes(), StandardCharsets.UTF_8);
        }
        return jdbc.queryForObject("""
                insert into template_revisions (template_id, template_revision_revision_no, template_revision_mapping_rules,
                    template_revision_status, template_revision_gap_error_rules, created_by_app_user_id)
                values (?, 1, cast(? as jsonb), 'DRAFT', '{}'::jsonb, ?) returning template_revision_id
                """, Long.class, template, rules, user);
    }

    /** 사업부코드마다 조직·원장을 하나씩 두고, 파일마다 버전을 하나 만든다. */
    private long insertVersion(String file, String divisionCode, int throughMonth, long revision, long user) {
        long template = jdbc.queryForObject(
                "select template_id from template_revisions where template_revision_id = ?", Long.class, revision);
        List<Long> existing = jdbc.queryForList(
                "select organization_id from organizations where organization_key = ?", Long.class, divisionCode);
        long organization = existing.isEmpty() ? jdbc.queryForObject("""
                insert into organizations (organization_key, organization_kind, organization_name)
                values (?, 'TEAM', ?) returning organization_id
                """, Long.class, divisionCode, divisionCode) : existing.getFirst();
        List<Long> ledgers = jdbc.queryForList(
                "select ledger_id from ledgers where organization_id = ? and template_id = ?", Long.class, organization, template);
        long ledger = ledgers.isEmpty() ? jdbc.queryForObject("""
                insert into ledgers (organization_id, template_id, ledger_planning_year, ledger_name)
                values (?, ?, 2026, ?) returning ledger_id
                """, Long.class, organization, template, divisionCode) : ledgers.getFirst();
        long fileAsset = jdbc.queryForObject("""
                insert into file_assets (file_asset_storage_key, file_asset_original_name, file_asset_file_format,
                    file_asset_sha256, file_asset_size_bytes, file_asset_data_origin, app_user_id)
                values (?, ?, 'XLSX', 'sha', 1, 'SYNTHETIC', ?) returning file_asset_id
                """, Long.class, "it/" + file, file, user);
        int versionNo = jdbc.queryForObject(
                "select count(*) + 1 from document_versions where ledger_id = ?", Integer.class, ledger);
        return jdbc.queryForObject("""
                insert into document_versions (ledger_id, file_asset_id, document_version_version_no,
                    document_version_upload_comment, document_version_actual_through_month, app_user_id)
                values (?, ?, ?, '', ?, ?) returning document_version_id
                """, Long.class, ledger, fileAsset, versionNo, throughMonth, user);
    }

    /** 한 실행의 적재 칸 전체(시트!칸 → 정규값·원본값·인식 상태). S02는 칸이 많아 칸마다 조회하지 않고 실행마다 한 번 읽는다. */
    private Map<String, Map<String, Object>> loadedCells(long parseRunId) {
        Map<String, Map<String, Object>> byCell = new HashMap<>();
        jdbc.queryForList("""
                select s.version_sheet_sheet_name || '!' || c.cell_value_source_cell as cell_key,
                       c.cell_value_normalized_value, c.cell_value_raw_value, c.cell_value_recognition_status
                from cell_values c join data_rows r on r.data_row_id = c.data_row_id
                join version_sheets s on s.version_sheet_id = r.version_sheet_id
                where c.parse_run_id = ?
                """, parseRunId).forEach(row -> byCell.put((String) row.get("cell_key"), row));
        return byCell;
    }

    /** 정규값|원본값|인식 상태. 정규값은 끝의 0을 뗀 십진수 문자열로 비교한다. */
    private static String describe(String normalized, String raw, String status) {
        return new BigDecimal(normalized).stripTrailingZeros().toPlainString() + "|" + raw + "|" + status;
    }
}
