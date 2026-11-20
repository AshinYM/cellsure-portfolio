package com.g1_3.cellsure.domain.parse;

import static com.g1_3.cellsure.domain.parse.TestWorkbook.OPEX;
import static com.g1_3.cellsure.domain.parse.TestWorkbook.SALES;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.time.LocalDate;
import java.time.YearMonth;
import java.util.List;
import java.util.Map;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.gap.dto.ParseIssueResponse;
import com.g1_3.cellsure.domain.gap.repository.GapContextQueryRepository;
import com.g1_3.cellsure.domain.parse.model.ParseWarningCode;
import com.g1_3.cellsure.domain.parse.service.WorkbookLoadService;
import com.g1_3.cellsure.domain.parse.service.WorkbookLoadService.LoadResult;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * CELL-65 완료 조건: 적재된 숫자마다 파일·시트·셀을 추적할 수 있다(FR-M1-08·13, DR-01, NFR-03).
 * 실제 DB에 적재하고 테스트가 끝나면 롤백한다. 양식 설정 행은 운영 DB에 없어서 여기서 넣는다(11/13 결정).
 */
@SpringBootTest
@Transactional
class WorkbookLoadIntegrationTest {

    static final String FILE_NAME = "조직가_회신.xlsx";

    @Autowired
    JdbcTemplate jdbc;

    @Autowired
    WorkbookLoadService loadService;

    /** 인식 결과 조회(API-UP-04)가 확인 필요 목록을 읽는 곳 */
    @Autowired
    GapContextQueryRepository issueReader;

    long organizationId;
    long templateRevisionId;
    long versionId;

    @BeforeEach
    void setUp() throws IOException {
        long user = jdbc.queryForObject("""
                insert into app_users (app_user_oauth_subject, app_user_email, app_user_display_name, app_user_role)
                values ('sub-load', 'load@example.com', 'load', 'ORG_MEMBER') returning app_user_id
                """, Long.class);
        organizationId = jdbc.queryForObject("""
                insert into organizations (organization_key, organization_kind, organization_name)
                values ('D1', 'TEAM', '사업부가') returning organization_id
                """, Long.class);
        long template = jdbc.queryForObject("""
                insert into templates (template_key, template_name, template_subject_kind, template_workflow_scope)
                values ('IT-ATTACHMENT-1', '첨부1', 'TEAM', 'FULL_REVIEW') returning template_id
                """, Long.class);
        templateRevisionId = jdbc.queryForObject("""
                insert into template_revisions (template_id, template_revision_revision_no, template_revision_mapping_rules,
                    template_revision_status, template_revision_gap_error_rules, created_by_app_user_id)
                values (?, 1, cast(? as jsonb), 'DRAFT', '{}'::jsonb, ?) returning template_revision_id
                """, Long.class, template, attachment1Layout(), user);
        long fileAsset = jdbc.queryForObject("""
                insert into file_assets (file_asset_storage_key, file_asset_original_name, file_asset_file_format,
                    file_asset_sha256, file_asset_size_bytes, file_asset_data_origin, app_user_id)
                values ('it/load.xlsx', ?, 'XLSX', 'sha', 1, 'SYNTHETIC', ?) returning file_asset_id
                """, Long.class, FILE_NAME, user);
        long ledger = jdbc.queryForObject("""
                insert into ledgers (organization_id, template_id, ledger_planning_year, ledger_name)
                values (?, ?, 2026, 'IT') returning ledger_id
                """, Long.class, organizationId, template);
        versionId = jdbc.queryForObject("""
                insert into document_versions (ledger_id, file_asset_id, document_version_version_no,
                    document_version_upload_comment, document_version_actual_through_month, app_user_id)
                values (?, ?, 1, '', 9, ?) returning document_version_id
                """, Long.class, ledger, fileAsset, user);
    }

    @Test
    void 숫자마다_파일_시트_셀까지_추적되고_조직_계정_기간_값_유형_단위를_가진다() {
        LoadResult result = load();

        Map<String, Object> cell = jdbc.queryForMap("""
                select f.file_asset_original_name, s.version_sheet_sheet_name, c.cell_value_source_cell,
                       r.organization_id, r.data_row_account_key, r.data_row_business_key, r.data_row_source_row,
                       c.cell_value_period_start, c.cell_value_period_end, c.cell_value_period_kind,
                       c.cell_value_value_type, c.cell_value_value_kind, c.cell_value_unit_code,
                       c.cell_value_unit_multiplier, c.cell_value_normalized_value, c.cell_value_raw_value,
                       c.cell_value_recognition_status
                from cell_values c
                join data_rows r on r.data_row_id = c.data_row_id
                join version_sheets s on s.version_sheet_id = r.version_sheet_id
                join parse_runs p on p.parse_run_id = c.parse_run_id
                join document_versions v on v.document_version_id = p.document_version_id
                join file_assets f on f.file_asset_id = v.file_asset_id
                where p.parse_run_id = ? and c.cell_value_source_cell = 'BB6'
                """, result.parseRunId());

        assertThat(cell).containsEntry("file_asset_original_name", FILE_NAME)
                .containsEntry("version_sheet_sheet_name", OPEX)
                .containsEntry("organization_id", organizationId)
                .containsEntry("data_row_account_key", "계정가")
                .containsEntry("data_row_business_key", OPEX + "|T01|B100|")
                .containsEntry("data_row_source_row", 6)
                .containsEntry("cell_value_period_kind", "MONTH")
                .containsEntry("cell_value_value_type", "ACTUAL")
                .containsEntry("cell_value_value_kind", "AMOUNT")
                .containsEntry("cell_value_unit_code", "KRW_THOUSAND")
                .containsEntry("cell_value_raw_value", "-1500")
                .containsEntry("cell_value_recognition_status", "RECOGNIZED");
        assertThat(cell.get("cell_value_period_start").toString()).isEqualTo(LocalDate.of(2026, 9, 1).toString());
        assertThat(cell.get("cell_value_period_end").toString()).isEqualTo(LocalDate.of(2026, 9, 30).toString());
        assertThat((BigDecimal) cell.get("cell_value_normalized_value")).isEqualByComparingTo("-1500");
        assertThat((BigDecimal) cell.get("cell_value_unit_multiplier")).isEqualByComparingTo("1");
    }

    @Test
    void 버전에_저장된_실적_마지막_월_뒤는_추정이고_값이_있는_줄의_빈_칸은_원본값_없이_0이다() {
        LoadResult result = load();

        assertThat(cellRow(result, "BC6")).containsEntry("cell_value_value_type", "ESTIMATE")
                .containsEntry("cell_value_raw_value", null)
                .containsEntry("cell_value_recognition_status", "RECOGNIZED");
        assertThat((BigDecimal) cellRow(result, "BC6").get("cell_value_normalized_value")).isEqualByComparingTo("0");
        // 값도 예산코드도 없는 줄(10행)은 0으로 채우지 않는다(D-08: 예산코드가 있으면 빈 줄도 남긴다).
        assertThat(jdbc.queryForObject("select count(*) from data_rows where parse_run_id = ? and data_row_source_row = 10",
                Integer.class, result.parseRunId())).isZero();
    }

    @Test
    void 조직은_사업부코드로_찾고_코드는_줄의_차원에_남는다() {
        LoadResult result = load();

        String dimensions = jdbc.queryForObject("""
                select data_row_dimensions::text from data_rows r join version_sheets s on s.version_sheet_id = r.version_sheet_id
                where r.parse_run_id = ? and s.version_sheet_sheet_name = ? and r.data_row_source_row = 6
                """, String.class, result.parseRunId(), OPEX);
        assertThat(dimensions).contains("\"division_code\": \"D1\"", "\"headquarters_code\": \"H1\"",
                "\"team_code\": \"T01\"", "\"budget_code\": \"B100\"");

        Map<String, Object> sales = jdbc.queryForMap("""
                select r.organization_id, r.data_row_business_key, r.data_row_account_key
                from data_rows r join version_sheets s on s.version_sheet_id = r.version_sheet_id
                where r.parse_run_id = ? and s.version_sheet_sheet_name = ?
                """, result.parseRunId(), SALES);
        assertThat(sales).containsEntry("organization_id", organizationId)
                .containsEntry("data_row_business_key", SALES + "|사업부가|제품매출||")
                .containsEntry("data_row_account_key", "제품매출");
    }

    @Test
    void 코드표에_없는_코드와_숫자가_아닌_값은_확인_필요로_적재하고_경고한다() {
        LoadResult result = load();

        assertThat(cellRow(result, "AT7")).containsEntry("organization_id", null)
                .containsEntry("cell_value_recognition_status", "NEEDS_REVIEW");
        assertThat(cellRow(result, "AT9")).containsEntry("cell_value_raw_value", "(1,000)")
                .containsEntry("cell_value_normalized_value", null)
                .containsEntry("cell_value_recognition_status", "NEEDS_REVIEW");
        assertThat(result.warnings()).extracting(w -> w.code() + "@" + w.cell())
                .contains(ParseWarningCode.CODE_NOT_FOUND + "@F7", ParseWarningCode.VALUE_NOT_NUMERIC + "@AT9");
    }

    @Test
    void 같은_시트에서_줄_키가_겹치면_두_줄_모두_같은_키로_두고_각각_확인_필요로_경고한다() {
        // AI/Data 결정 11/16: 겹친 두 줄의 위치와 키를 확인 필요로 남기고, 임의로 짝짓지 않는다.
        // 두 줄이 같은 키를 가지면 버전 비교·갭 계산이 그 키를 짝짓지 않는다.
        LoadResult result = load();

        // 실행과제Code(H)가 둘 다 비어 있어 확정 키(GD-9)로도 같다.
        assertThat(cellRow(result, "BB6")).containsEntry("data_row_business_key", OPEX + "|T01|B100|");
        assertThat(cellRow(result, "AT8")).containsEntry("data_row_business_key", OPEX + "|T01|B100|");
        assertThat(result.warnings()).filteredOn(w -> w.code() == ParseWarningCode.DUPLICATE_ROW_KEY)
                .extracting(w -> w.cell() + ":" + w.detail())
                .containsExactly("F6:같은 줄 키가 6·8행에 겹칩니다: " + OPEX + "|T01|B100|",
                        "F8:같은 줄 키가 6·8행에 겹칩니다: " + OPEX + "|T01|B100|");
    }

    @Test
    void 실행_기록에_시트와_인식_칸_수가_남는다() {
        LoadResult result = load();

        // OpEx 4줄 + 매출 1줄, 줄마다 12개월. 7행 12칸과 9행 숫자가 아닌 1칸은 확인 필요.
        assertThat(result.candidateCellCount()).isEqualTo(60);
        assertThat(result.recognizedCellCount()).isEqualTo(47);
        Map<String, Object> run = jdbc.queryForMap(
                "select * from parse_runs where parse_run_id = ?", result.parseRunId());
        assertThat(run).containsEntry("document_version_id", versionId)
                .containsEntry("template_revision_id", templateRevisionId)
                .containsEntry("parse_run_status", "SUCCEEDED")
                .containsEntry("parse_run_candidate_cell_count", 60)
                .containsEntry("parse_run_recognized_cell_count", 47);
        assertThat(jdbc.queryForList("""
                select version_sheet_sheet_name || ':' || version_sheet_sheet_order || ':' || version_sheet_sheet_role
                from version_sheets where parse_run_id = ? order by version_sheet_sheet_order
                """, String.class, result.parseRunId())).containsExactly(OPEX + ":3:DETAIL", SALES + ":4:DETAIL");
    }

    @Test
    void 시트_스냅샷에는_양식_설정과_화면_격자_모양이_같이_남는다() {
        LoadResult result = load();

        Map<String, Object> snapshot = jdbc.queryForMap("""
                select version_sheet_layout_snapshot ->> 'sheet' as sheet,
                       version_sheet_layout_snapshot ->> 'first_data_row' as first_data_row,
                       version_sheet_layout_snapshot -> 'columns' ->> 0 as first_column,
                       jsonb_array_length(version_sheet_layout_snapshot -> 'header_rows') as header_rows,
                       version_sheet_layout_snapshot -> 'labels' ->> 'F6' as f6,
                       version_sheet_layout_snapshot -> 'labels' ->> 'J9' as j9,
                       version_sheet_layout_snapshot -> 'auto_filled' is not null as has_auto_filled
                from version_sheets where parse_run_id = ? and version_sheet_sheet_name = ?
                """, result.parseRunId(), OPEX);

        // OpEx 머리글은 블록(4행)·월(5행) 두 행이고, 6행부터 본문이다.
        assertThat(snapshot).containsEntry("sheet", OPEX).containsEntry("first_data_row", "6")
                .containsEntry("header_rows", 2).containsEntry("f6", "T01").containsEntry("j9", "B200")
                .containsEntry("has_auto_filled", true);
        assertThat(snapshot.get("first_column")).isNotNull();
    }

    @Test
    void 인식률_후보는_추정_머리글_블록을_빼고_예산코드가_있는_빈_줄을_넣어_센다() {
        // D-08(AI/Data 11/19): OpEx '27년 추정 블록은 후보에서 빼되 칸은 그대로 적재한다. 예산코드가 있는 빈 줄은 0으로 후보에 넣는다.
        byte[] bytes = TestWorkbook.withCodeSheets().answerBoundary(YearMonth.of(2026, 9))
                .block(OPEX, 4, 5, "AS", "'26년 실적", "연간 추정")
                .block(OPEX, 4, 5, "BU", "'27년 추정", "연간 추정")
                .set(OPEX, "F6", "T01").set(OPEX, "J6", "B100").set(OPEX, "AT6", 10).set(OPEX, "BV6", 20)
                .set(OPEX, "F7", "T01").set(OPEX, "J7", "B200")
                .bytes();

        LoadResult result = loadService.load(versionId, templateRevisionId, new ByteArrayInputStream(bytes));

        // 6행 '26년 12칸 + 7행 빈 줄 12칸. 6행 '27년 추정 12칸은 후보가 아니다.
        assertThat(result.candidateCellCount()).isEqualTo(24);
        assertThat(result.recognizedCellCount()).isEqualTo(24);
        assertThat(cellRow(result, "BV6")).containsEntry("cell_value_raw_value", "20");
        assertThat(cellRow(result, "AT7")).containsEntry("cell_value_raw_value", null)
                .containsEntry("cell_value_recognition_status", "RECOGNIZED");
    }

    @Test
    void 없는_버전이나_양식_설정이면_NOT_FOUND이고_엑셀이_아니면_UNREADABLE_FILE이다() {
        assertErrorCode(() -> loadService.load(-1L, templateRevisionId, workbook()), ErrorCode.NOT_FOUND);
        assertErrorCode(() -> loadService.load(versionId, -1L, workbook()), ErrorCode.NOT_FOUND);
        assertErrorCode(() -> loadService.load(versionId, templateRevisionId,
                new ByteArrayInputStream("not excel".getBytes(StandardCharsets.UTF_8))), ErrorCode.UNREADABLE_FILE);
        assertThat(jdbc.queryForObject("select count(*) from parse_runs where document_version_id = ?",
                Integer.class, versionId)).isZero();
    }

    @Test
    void 경고는_시트_위치_종류와_함께_parse_issues에_남는다() {
        LoadResult result = load();

        List<Map<String, Object>> issues = jdbc.queryForList("""
                select s.version_sheet_sheet_name, i.parse_issue_source_range, i.parse_issue_issue_type,
                       i.parse_issue_severity, i.parse_issue_detail::text as detail
                from parse_issues i left join version_sheets s on s.version_sheet_id = i.version_sheet_id
                where i.current_parse_run_id = ? order by i.parse_issue_id
                """, result.parseRunId());
        assertThat(issues).hasSize(result.warnings().size());
        assertThat(issues).anySatisfy(issue -> assertThat(issue)
                .containsEntry("version_sheet_sheet_name", OPEX)
                .containsEntry("parse_issue_source_range", "F7")
                .containsEntry("parse_issue_issue_type", "CODE_NOT_FOUND")
                .containsEntry("parse_issue_severity", "WARNING")
                .satisfies(found -> assertThat((String) found.get("detail")).contains("\"sheet\": \"" + OPEX + "\"")));
        assertThat(issues).allSatisfy(issue -> assertThat((String) issue.get("detail")).contains("message"));
    }

    @Test
    void 인식_결과_조회는_저장된_경고를_확인_필요_목록으로_읽는다() {
        LoadResult result = load();

        List<ParseIssueResponse> issues = issueReader.findIssues(result.parseRunId());

        assertThat(issues).hasSize(result.warnings().size());
        assertThat(issues).anySatisfy(issue -> {
            assertThat(issue.parseIssueIssueType()).isEqualTo("VALUE_NOT_NUMERIC");
            assertThat(issue.parseIssueSourceRange()).isEqualTo("AT9");
            assertThat(issue.versionSheetId()).isNotNull();
            assertThat(issue.parseIssueDetail().get("message").asString()).isNotBlank();
        });
    }

    private LoadResult load() {
        return loadService.load(versionId, templateRevisionId, workbook());
    }

    private Map<String, Object> cellRow(LoadResult result, String sourceCell) {
        return jdbc.queryForMap("""
                select r.organization_id, r.data_row_business_key, c.cell_value_value_type, c.cell_value_raw_value,
                       c.cell_value_normalized_value, c.cell_value_recognition_status
                from cell_values c join data_rows r on r.data_row_id = c.data_row_id
                join version_sheets s on s.version_sheet_id = r.version_sheet_id
                where c.parse_run_id = ? and s.version_sheet_sheet_name = ? and c.cell_value_source_cell = ?
                """, result.parseRunId(), OPEX, sourceCell);
    }

    /** OpEx '26년 실적 블록(AS 연간, AT=1월 … BB=9월, BC=10월), 매출 '26년 계획 블록(H 연간, I=1월). 답안지 없음. */
    private static InputStream workbook() {
        byte[] bytes = TestWorkbook.withCodeSheets().answerBoundary(YearMonth.of(2026, 9))
                .block(OPEX, 4, 5, "AS", "'26년 실적", "연간 추정")
                .set(OPEX, "F6", "T01").set(OPEX, "J6", "B100").set(OPEX, "BB6", -1500).set(OPEX, "BD6", 1000)
                .set(OPEX, "F7", "T99").set(OPEX, "J7", "B100").set(OPEX, "AT7", 10)
                .set(OPEX, "F8", "T01").set(OPEX, "J8", "B100").set(OPEX, "AT8", 20)
                .set(OPEX, "F9", "T01").set(OPEX, "J9", "B200").set(OPEX, "AT9", "(1,000)")
                .set(OPEX, "F10", "T01")
                .block(SALES, 3, 4, "H", "'26년 계획", "연간 계획")
                .set(SALES, "A5", "사업부가").set(SALES, "B5", "제품매출").set(SALES, "I5", 500)
                .bytes();
        return new ByteArrayInputStream(bytes);
    }

    private static String attachment1Layout() throws IOException {
        try (InputStream in = WorkbookLoadIntegrationTest.class.getClassLoader()
                .getResourceAsStream("template-layouts/attachment1.json")) {
            return new String(in.readAllBytes(), StandardCharsets.UTF_8);
        }
    }

    private static void assertErrorCode(Runnable call, ErrorCode expected) {
        assertThatThrownBy(call::run).isInstanceOfSatisfying(BusinessException.class,
                e -> assertThat(e.getErrorCode()).isEqualTo(expected));
    }
}
