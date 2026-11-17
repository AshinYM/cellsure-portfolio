package com.g1_3.cellsure.domain.parse;

import static org.assertj.core.api.Assertions.assertThat;

import java.io.IOException;
import java.io.InputStream;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.text.Normalizer;
import java.util.Map;
import java.util.stream.Collectors;
import java.util.stream.Stream;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.parse.service.WorkbookLoadService;
import com.g1_3.cellsure.domain.parse.service.WorkbookLoadService.LoadResult;

/**
 * CELL-91: AI/Data 첨부3 합성 샘플(CELL-80, 원본양식 사업 2건·확장양식 5건)이 원본 양식 구조 그대로 읽히는지 정합 조건으로 확인한다.
 * - 경고 없이 전부 인식(가이드 작성 블록·시트 이름 끝 공백·희소 행렬·블록 수 차이에 영향 없음)
 * - 조건 1: 총괄표 이월 사업 '27년 금액 합계 = 이월사업 총괄표 총계(R열) 합계
 * - 조건 5: 고정자산 사업 블록 Total = 총괄표 그 사업 '27년 월별 금액
 * - 조건 6: 고정자산 합계 블록 Total = 사업 블록 Total의 합
 * - 확장양식 합계: CapEx 28.70억, 지분투자 6.00억, 고정자산 34.70억
 * 샘플은 현업 양식 사본이라 저장소에 없다. CELLSURE_ATTACHMENT3_SAMPLE_DIR(샘플 xlsx 폴더)이 있을 때만 돈다.
 */
@EnabledIfEnvironmentVariable(named = "CELLSURE_ATTACHMENT3_SAMPLE_DIR", matches = ".+")
@SpringBootTest
@Transactional
class Attachment3SampleLoadTest {

    static final String PROJECTS = "투자사업 총괄표 ";
    static final String CARRYOVER = "이월사업 총괄표";
    static final String ASSETS = "고정자산 취득계획";
    /** 1억원 = 100,000천원 */
    static final BigDecimal HUNDRED_MILLION = new BigDecimal("100000");

    final Path sampleDir = Path.of(System.getenv("CELLSURE_ATTACHMENT3_SAMPLE_DIR"));

    @Autowired
    JdbcTemplate jdbc;

    @Autowired
    WorkbookLoadService loadService;

    @Test
    void 원본양식_사업2건은_경고_없이_읽히고_시트끼리_금액이_맞는다() throws IOException {
        LoadResult result = load("원본양식", insertTemplateRevision());

        assertConsistent(result, "5");
        assertThat(projectTotal(result, "CapEx")).isEqualByComparingTo(hundredMillion("17"));
    }

    @Test
    void 확장양식_사업5건은_블록_수가_달라도_같은_규칙으로_읽힌다() throws IOException {
        LoadResult result = load("확장양식", insertTemplateRevision());

        assertConsistent(result, "8.2");
        assertThat(projectTotal(result, "CapEx")).isEqualByComparingTo(hundredMillion("28.7"));
        assertThat(projectTotal(result, "지분투자")).isEqualByComparingTo(hundredMillion("6"));
        assertThat(assetMonths(result, "합계").values().stream().reduce(BigDecimal.ZERO, BigDecimal::add))
                .isEqualByComparingTo(hundredMillion("34.7"));
        assertThat(jdbc.queryForList("""
                select r.data_row_dimensions ->> '실행과제코드' from data_rows r
                join version_sheets s on s.version_sheet_id = r.version_sheet_id
                where r.parse_run_id = ? and s.version_sheet_sheet_name = ? and r.data_row_row_role = 'DETAIL'
                order by r.data_row_source_row
                """, String.class, result.parseRunId(), PROJECTS))
                .containsExactly("2743C27210", "2743C95610", "2643C86820", "2643C27370", "2743C86010");
    }

    private void assertConsistent(LoadResult result, String carryoverTotal) {
        assertThat(result.warnings()).isEmpty();
        assertThat(result.recognizedCellCount()).isEqualTo(result.candidateCellCount()).isGreaterThan(10);

        // 조건 1
        BigDecimal carriedIn2027 = jdbc.queryForObject("""
                select coalesce(sum(c.cell_value_normalized_value), 0) from cell_values c
                join data_rows r on r.data_row_id = c.data_row_id
                join version_sheets s on s.version_sheet_id = r.version_sheet_id
                where c.parse_run_id = ? and s.version_sheet_sheet_name = ? and r.data_row_row_role = 'DETAIL'
                  and r.data_row_dimensions ->> '신규/이월' = '이월' and c.cell_value_period_kind = 'MONTH'
                """, BigDecimal.class, result.parseRunId(), PROJECTS);
        BigDecimal carryoverRequested = jdbc.queryForObject("""
                select coalesce(sum(c.cell_value_normalized_value), 0) from cell_values c
                join data_rows r on r.data_row_id = c.data_row_id
                join version_sheets s on s.version_sheet_id = r.version_sheet_id
                where c.parse_run_id = ? and s.version_sheet_sheet_name = ? and r.data_row_row_role = 'DETAIL'
                  and c.cell_value_source_cell like 'R%'
                """, BigDecimal.class, result.parseRunId(), CARRYOVER);
        assertThat(carriedIn2027).isEqualByComparingTo(hundredMillion(carryoverTotal));
        assertThat(carryoverRequested).isEqualByComparingTo(carriedIn2027);

        // 조건 5·6
        Map<String, BigDecimal> projectMonths = sums(result, PROJECTS, "r.data_row_account_key", "DETAIL");
        Map<String, BigDecimal> assetTotals = sums(result, ASSETS, "r.data_row_dimensions ->> 'project'", "TOTAL");
        assetTotals.forEach((key, value) -> {
            if (!key.startsWith("합계|")) {
                assertThat(projectMonths.getOrDefault(key, BigDecimal.ZERO)).as(key).isEqualByComparingTo(value);
            }
        });
        Map<String, BigDecimal> summary = assetMonths(result, "합계");
        summary.forEach((month, value) -> assertThat(assetTotals.entrySet().stream()
                .filter(e -> !e.getKey().startsWith("합계|") && e.getKey().endsWith("|" + month))
                .map(Map.Entry::getValue).reduce(BigDecimal.ZERO, BigDecimal::add)).as(month).isEqualByComparingTo(value));
    }

    /** 사업|월 → '27년 월 금액. 고정자산은 블록의 Total 줄(합계 블록은 자산유형 줄도 TOTAL이라 Total만), 총괄표는 사업 줄 */
    private Map<String, BigDecimal> sums(LoadResult result, String sheet, String projectExpression, String role) {
        return jdbc.queryForList("""
                select %s as project, c.cell_value_period_start as month, sum(c.cell_value_normalized_value) as amount
                from cell_values c
                join data_rows r on r.data_row_id = c.data_row_id
                join version_sheets s on s.version_sheet_id = r.version_sheet_id
                where c.parse_run_id = ? and s.version_sheet_sheet_name = ? and r.data_row_row_role = ?
                  and c.cell_value_period_kind = 'MONTH' and (? = 'DETAIL' or r.data_row_account_key = 'Total')
                group by 1, 2
                """.formatted(projectExpression), result.parseRunId(), sheet, role, role).stream()
                .collect(Collectors.toMap(row -> row.get("project") + "|" + row.get("month"),
                        row -> (BigDecimal) row.get("amount")));
    }

    private Map<String, BigDecimal> assetMonths(LoadResult result, String project) {
        return sums(result, ASSETS, "r.data_row_dimensions ->> 'project'", "TOTAL").entrySet().stream()
                .filter(e -> e.getKey().startsWith(project + "|"))
                .collect(Collectors.toMap(e -> e.getKey().substring(project.length() + 1), Map.Entry::getValue));
    }

    /** 총괄표 블록 합계 줄의 '27년 월 합계 */
    private BigDecimal projectTotal(LoadResult result, String block) {
        return jdbc.queryForObject("""
                select coalesce(sum(c.cell_value_normalized_value), 0) from cell_values c
                join data_rows r on r.data_row_id = c.data_row_id
                join version_sheets s on s.version_sheet_id = r.version_sheet_id
                where c.parse_run_id = ? and s.version_sheet_sheet_name = ? and r.data_row_row_role = 'TOTAL'
                  and r.data_row_dimensions ->> 'block' = ? and c.cell_value_period_kind = 'MONTH'
                """, BigDecimal.class, result.parseRunId(), PROJECTS, block);
    }

    private static BigDecimal hundredMillion(String amount) {
        return new BigDecimal(amount).multiply(HUNDRED_MILLION);
    }

    private LoadResult load(String fileNamePart, long revision) throws IOException {
        Path file;
        try (Stream<Path> files = Files.list(sampleDir)) {
            // macOS 파일 이름은 한글이 자모로 나뉜(NFD) 채 올 수 있다.
            file = files.filter(path -> {
                String name = Normalizer.normalize(path.getFileName().toString(), Normalizer.Form.NFC);
                return name.contains("첨부3") && name.contains(fileNamePart);
            }).findFirst().orElseThrow(() -> new IllegalStateException("샘플이 없습니다: " + fileNamePart));
        }
        long user = jdbc.queryForObject("select created_by_app_user_id from template_revisions where template_revision_id = ?",
                Long.class, revision);
        long organization = jdbc.queryForObject("""
                insert into organizations (organization_key, organization_kind, organization_name)
                values (?, 'TEAM', ?) returning organization_id
                """, Long.class, "IT-A3-" + fileNamePart, fileNamePart);
        long ledger = jdbc.queryForObject("""
                insert into ledgers (organization_id, template_id, ledger_planning_year, ledger_name)
                select ?, template_id, 2099, ? from template_revisions where template_revision_id = ?
                returning ledger_id
                """, Long.class, organization, fileNamePart, revision);
        long fileAsset = jdbc.queryForObject("""
                insert into file_assets (file_asset_storage_key, file_asset_original_name, file_asset_file_format,
                    file_asset_sha256, file_asset_size_bytes, file_asset_data_origin, app_user_id)
                values (?, 'a3.xlsx', 'XLSX', 'sha', 1, 'SYNTHETIC', ?) returning file_asset_id
                """, Long.class, "it/a3-sample-" + fileNamePart, user);
        long version = jdbc.queryForObject("""
                insert into document_versions (ledger_id, file_asset_id, document_version_version_no,
                    document_version_upload_comment, app_user_id)
                values (?, ?, 1, '', ?) returning document_version_id
                """, Long.class, ledger, fileAsset, user);
        try (InputStream in = Files.newInputStream(file)) {
            return loadService.load(version, revision, in);
        }
    }

    private long insertTemplateRevision() throws IOException {
        long template = jdbc.queryForObject("""
                insert into templates (template_key, template_name, template_subject_kind, template_workflow_scope)
                values ('IT-SAMPLE-ATTACHMENT-3', '첨부3', 'TEAM', 'PARSE_ONLY') returning template_id
                """, Long.class);
        long user = jdbc.queryForObject("""
                insert into app_users (app_user_oauth_subject, app_user_email, app_user_display_name, app_user_role)
                values ('sub-a3-template', 'a3-template@example.com', 'template', 'PLANNER') returning app_user_id
                """, Long.class);
        String rules;
        try (InputStream in = getClass().getClassLoader().getResourceAsStream("template-layouts/attachment3.json")) {
            rules = new String(in.readAllBytes(), StandardCharsets.UTF_8);
        }
        return jdbc.queryForObject("""
                insert into template_revisions (template_id, template_revision_revision_no, template_revision_mapping_rules,
                    template_revision_status, template_revision_gap_error_rules, created_by_app_user_id)
                values (?, 1, cast(? as jsonb), 'DRAFT', '{}'::jsonb, ?) returning template_revision_id
                """, Long.class, template, rules, user);
    }
}
