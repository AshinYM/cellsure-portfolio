package com.g1_3.cellsure.domain.parse;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.tuple;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Map;

import org.apache.poi.ss.usermodel.Sheet;
import org.apache.poi.ss.util.CellReference;
import org.apache.poi.xssf.usermodel.XSSFWorkbook;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.parse.model.ParseWarningCode;
import com.g1_3.cellsure.domain.parse.service.WorkbookLoadService;
import com.g1_3.cellsure.domain.parse.service.WorkbookLoadService.LoadResult;

/**
 * CELL-91 첨부3 적재(FR-E1-04)를 작은 가짜 첨부3으로 확인한다. 실제 양식처럼 시트 맨 위에 "▣ 작성 Guide" 블록이 있고,
 * 총괄표 시트 이름 끝에 공백이 있으며, 고정자산 한 줄은 합계 수식이 빠져 있다. 실제 DB에 넣고 롤백한다.
 */
@SpringBootTest
@Transactional
class Attachment3LoadIntegrationTest {

    @Autowired
    JdbcTemplate jdbc;

    @Autowired
    WorkbookLoadService loadService;

    @Test
    void 사업_줄은_코드를_차원으로_금액은_월_연도_기간없음으로_적재하고_합계_누락을_경고한다() throws IOException {
        LoadResult result = load(workbook());

        assertThat(result.warnings()).extracting(w -> w.code(), w -> w.cell())
                .containsExactly(tuple(ParseWarningCode.SUM_MISMATCH, "R13"));
        // 총괄표 사업 1줄(1·2월, '28년, 관계사 금액) + 합계 1줄(1·2월) + 이월표 1줄(5칸)
        // + 고정자산 값 있는 2줄(각 1칸, 값 없는 토지 줄은 빠짐) + Total(2칸)
        assertThat(result.candidateCellCount()).isEqualTo(4 + 2 + 5 + 2 + 2);
        assertThat(result.recognizedCellCount()).isEqualTo(result.candidateCellCount());

        List<Map<String, Object>> rows = jdbc.queryForList("""
                select s.version_sheet_sheet_name as sheet, r.data_row_business_key as key, r.data_row_row_role as role,
                       r.data_row_dimensions ->> '실행과제코드' as task, r.data_row_dimensions ->> '신규/이월' as kind
                from data_rows r join version_sheets s on s.version_sheet_id = r.version_sheet_id
                where r.parse_run_id = ? order by s.version_sheet_sheet_order, r.data_row_source_row
                """, result.parseRunId());
        assertThat(rows).extracting(r -> r.get("key"), r -> r.get("role"), r -> r.get("task"), r -> r.get("kind"))
                .containsExactly(
                        tuple("투자사업 총괄표 |CapEx|클라우드 구축", "DETAIL", "2743C00001", "이월"),
                        tuple("투자사업 총괄표 |CapEx|합계", "TOTAL", null, null),
                        tuple("이월사업 총괄표|CapEx - 이월사업|클라우드 구축", "DETAIL", "2743C00001", null),
                        tuple("고정자산 취득계획|클라우드 구축|유형|기계장치", "DETAIL", null, null),
                        tuple("고정자산 취득계획|클라우드 구축|무형|개발비", "DETAIL", null, null),
                        tuple("고정자산 취득계획|클라우드 구축|Total|Total", "TOTAL", null, null));

        List<Map<String, Object>> cells = jdbc.queryForList("""
                select c.cell_value_source_cell as cell, c.cell_value_period_kind as period,
                       to_char(c.cell_value_period_start, 'YYYY-MM') as start, c.cell_value_value_type as type,
                       c.cell_value_normalized_value as value
                from cell_values c join data_rows r on r.data_row_id = c.data_row_id
                where c.parse_run_id = ? and r.data_row_business_key = '투자사업 총괄표 |CapEx|클라우드 구축'
                order by c.cell_value_source_cell
                """, result.parseRunId());
        assertThat(cells).extracting(c -> c.get("cell"), c -> c.get("period"), c -> c.get("start"), c -> c.get("type"),
                c -> ((java.math.BigDecimal) c.get("value")).stripTrailingZeros().toPlainString())
                .containsExactly(
                        tuple("AH6", "YEAR", "2028-01", "PLAN", "400000"),
                        tuple("AL6", null, null, null, "150000"),
                        tuple("V6", "MONTH", "2027-01", "PLAN", "120000"),
                        tuple("W6", "MONTH", "2027-02", "PLAN", "30000"));
    }

    /** 총괄표('▣ 작성 Guide' + CapEx 블록), 이월표, 고정자산(사업 1블록, 합계 수식 빠진 개발비 줄). 단위 억원 */
    private static byte[] workbook() throws IOException {
        try (XSSFWorkbook workbook = new XSSFWorkbook(); ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            Sheet projects = workbook.createSheet("투자사업 총괄표 ");
            put(projects, "B1", "▣ 작성 Guide (기재 영역 : 노란색 셀)");
            put(projects, "B2", "1. 실행과제 코드 입력 방법");
            put(projects, "B3", "▣ CapEx");
            Map.of("B4", "조직 코드", "G4", "실행과제 코드", "I4", "투자사업명", "L4", "이월 구분", "U4", "27년",
                    "AH4", "28년", "AK4", "관계사 거래").forEach((ref, text) -> put(projects, ref, text));
            Map.of("L5", "신규 / 이월", "M5", "이월사업 Code", "U5", "연간", "V5", "1월", "W5", "2월",
                    "AK5", "회사명", "AL5", "거래금액(억원)").forEach((ref, text) -> put(projects, ref, text));
            Map.<String, Object>of("B6", "F00", "G6", "2743C00001", "I6", "클라우드 구축", "L6", "이월", "M6", "600001",
                    "U6", 1.5, "V6", 1.2, "W6", 0.3, "AH6", 4, "AL6", 1.5).forEach((ref, value) -> put(projects, ref, value));
            Map.<String, Object>of("B7", "합계", "U7", 1.5, "V7", 1.2, "W7", 0.3)
                    .forEach((ref, value) -> put(projects, ref, value));

            Sheet carryover = workbook.createSheet("이월사업 총괄표");
            put(carryover, "B1", "▣ 작성 Guide");
            put(carryover, "B3", "▣ CapEx - 이월사업");
            Map.of("G4", "실행과제코드", "I4", "투자사업명", "L4", "투자사업 Code", "N4", "승인액", "O4", "사용가능액",
                    "P4", "이월요청액\n (A)", "Q4", "기 계약분\n (B)", "R4", "이월요청액 총계\n(A+B)")
                    .forEach((ref, text) -> put(carryover, ref, text));
            Map.<String, Object>of("G5", "2743C00001", "I5", "클라우드 구축", "L5", "600001", "N5", 8, "O5", 3.5,
                    "P5", 1, "Q5", 0.5, "R5", 1.5).forEach((ref, value) -> put(carryover, ref, value));
            put(carryover, "B6", "합계");

            Sheet assets = workbook.createSheet("고정자산 취득계획");
            put(assets, "B2", "▣ 작성 Guide");
            put(assets, "F9", "'27년");
            Map.of("F10", "1월", "G10", "2월", "R10", "합계").forEach((ref, text) -> put(assets, ref, text));
            Map.<String, Object>of("B11", "사업부가", "C11", "클라우드 구축", "D11", "유형", "E11", "토지", "R11", 0)
                    .forEach((ref, value) -> put(assets, ref, value));
            Map.<String, Object>of("E12", "기계장치", "F12", 1.2, "R12", 1.2).forEach((ref, value) -> put(assets, ref, value));
            Map.<String, Object>of("D13", "무형", "E13", "개발비", "G13", 0.3).forEach((ref, value) -> put(assets, ref, value));
            Map.<String, Object>of("D14", "Total", "F14", 1.2, "G14", 0.3, "R14", 1.5)
                    .forEach((ref, value) -> put(assets, ref, value));
            workbook.write(out);
            return out.toByteArray();
        }
    }

    private static void put(Sheet sheet, String ref, Object value) {
        CellReference at = new CellReference(ref);
        var row = sheet.getRow(at.getRow()) == null ? sheet.createRow(at.getRow()) : sheet.getRow(at.getRow());
        var cell = row.createCell(at.getCol());
        if (value instanceof Number number) {
            cell.setCellValue(number.doubleValue());
        } else {
            cell.setCellValue((String) value);
        }
    }

    private LoadResult load(byte[] file) throws IOException {
        long user = jdbc.queryForObject("""
                insert into app_users (app_user_oauth_subject, app_user_email, app_user_display_name, app_user_role)
                values ('it-a3-load', 'it-a3-load@example.com', 'it', 'PLANNER') returning app_user_id
                """, Long.class);
        long template = jdbc.queryForObject("""
                insert into templates (template_key, template_name, template_subject_kind, template_workflow_scope)
                values ('IT-ATTACHMENT-3', '첨부3', 'TEAM', 'PARSE_ONLY') returning template_id
                """, Long.class);
        String rules;
        try (InputStream in = getClass().getClassLoader().getResourceAsStream("template-layouts/attachment3.json")) {
            rules = new String(in.readAllBytes(), StandardCharsets.UTF_8);
        }
        long revision = jdbc.queryForObject("""
                insert into template_revisions (template_id, template_revision_revision_no, template_revision_mapping_rules,
                    template_revision_status, template_revision_gap_error_rules, created_by_app_user_id)
                values (?, 1, cast(? as jsonb), 'DRAFT', '{}'::jsonb, ?) returning template_revision_id
                """, Long.class, template, rules, user);
        long organization = jdbc.queryForObject("""
                insert into organizations (organization_key, organization_kind, organization_name)
                values ('IT-A3-LOAD', 'TEAM', 'it') returning organization_id
                """, Long.class);
        long ledger = jdbc.queryForObject("""
                insert into ledgers (organization_id, template_id, ledger_planning_year, ledger_name)
                values (?, ?, 2099, 'it') returning ledger_id
                """, Long.class, organization, template);
        long fileAsset = jdbc.queryForObject("""
                insert into file_assets (file_asset_storage_key, file_asset_original_name, file_asset_file_format,
                    file_asset_sha256, file_asset_size_bytes, file_asset_data_origin, app_user_id)
                values ('it/a3-load.xlsx', 'a3.xlsx', 'XLSX', 'sha', 1, 'SYNTHETIC', ?) returning file_asset_id
                """, Long.class, user);
        long version = jdbc.queryForObject("""
                insert into document_versions (ledger_id, file_asset_id, document_version_version_no,
                    document_version_upload_comment, app_user_id)
                values (?, ?, 1, '', ?) returning document_version_id
                """, Long.class, ledger, fileAsset, user);
        return loadService.load(version, revision, new ByteArrayInputStream(file));
    }
}
