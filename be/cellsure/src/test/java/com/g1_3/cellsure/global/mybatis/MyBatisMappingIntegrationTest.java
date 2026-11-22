package com.g1_3.cellsure.global.mybatis;

import static org.assertj.core.api.Assertions.assertThat;

import java.time.LocalDate;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.parse.repository.ParseResultRepository;
import com.g1_3.cellsure.domain.parse.repository.ParseResultRepository.VersionMonth;
import com.g1_3.cellsure.domain.upload.dto.SheetResponse;
import com.g1_3.cellsure.domain.upload.repository.ParseViewQueryRepository;
import com.g1_3.cellsure.domain.version.repository.ParsedDataQueryRepository;
import com.g1_3.cellsure.domain.version.service.ComparableCell;

/**
 * MyBatis로 옮기며(CELL-154) JdbcClient와 달라질 수 있었던 동작을 실제 DB로 지킨다. 테스트가 끝나면 롤백된다.
 * - 중첩 매핑을 쓰면 고유 ID 없는 바깥 객체가 합쳐져 한 줄의 여러 칸 중 하나만 남는다
 * - 모든 칸이 null인 행을 객체 대신 null로 돌려준다(return-instance-for-empty-row)
 * - 같은 트랜잭션의 같은 조회를 캐시해 JPA·JdbcTemplate로 바꾼 값을 못 본다(local-cache-scope)
 */
@SpringBootTest
@Transactional
class MyBatisMappingIntegrationTest {

    @Autowired
    JdbcTemplate jdbc;

    @Autowired
    ParsedDataQueryRepository parsedData;

    @Autowired
    ParseResultRepository parseResult;

    @Autowired
    ParseViewQueryRepository parseView;

    long template;
    long version;
    long run;

    @BeforeEach
    void setUp() {
        long user = jdbc.queryForObject("""
                insert into app_users (app_user_oauth_subject, app_user_email, app_user_display_name, app_user_role)
                values ('it-mybatis', 'it-mybatis@example.com', 'IT', 'PLANNER') returning app_user_id
                """, Long.class);
        long organization = jdbc.queryForObject("""
                insert into organizations (organization_key, organization_kind, organization_name)
                values ('IT-MYBATIS', 'TEAM', 'IT') returning organization_id
                """, Long.class);
        template = jdbc.queryForObject("""
                insert into templates (template_key, template_name, template_subject_kind, template_workflow_scope)
                values ('IT-MYBATIS', '처음 이름', 'TEAM', 'FULL_REVIEW') returning template_id
                """, Long.class);
        long revision = jdbc.queryForObject("""
                insert into template_revisions (template_id, template_revision_revision_no, template_revision_mapping_rules,
                    template_revision_status, template_revision_gap_error_rules, created_by_app_user_id)
                values (?, 1, '{}'::jsonb, 'DRAFT', '{}'::jsonb, ?) returning template_revision_id
                """, Long.class, template, user);
        long file = jdbc.queryForObject("""
                insert into file_assets (file_asset_storage_key, file_asset_original_name, file_asset_file_format,
                    file_asset_sha256, file_asset_size_bytes, file_asset_data_origin, app_user_id)
                values ('it/mybatis.xlsx', 'it.xlsx', 'XLSX', 'sha', 1, 'SYNTHETIC', ?) returning file_asset_id
                """, Long.class, user);
        long ledger = jdbc.queryForObject("""
                insert into ledgers (organization_id, template_id, ledger_planning_year, ledger_name)
                values (?, ?, 2099, 'IT') returning ledger_id
                """, Long.class, organization, template);
        version = jdbc.queryForObject("""
                insert into document_versions (ledger_id, file_asset_id, document_version_version_no,
                    document_version_upload_comment, document_version_actual_through_month, app_user_id)
                values (?, ?, 1, '', null, ?) returning document_version_id
                """, Long.class, ledger, file, user);
        run = parseResult.insertParseRun(version, revision, "it/1", "SUCCEEDED", 3, 3, null, null);
        long sheet = jdbc.queryForObject("""
                insert into version_sheets (parse_run_id, version_sheet_sheet_name, version_sheet_sheet_order,
                    version_sheet_sheet_role, version_sheet_layout_snapshot)
                values (?, 'OpEx', 0, 'DETAIL', '{"columns": ["A"], "n": 1.50}'::jsonb) returning version_sheet_id
                """, Long.class, run);
        long row = jdbc.queryForObject("""
                insert into data_rows (parse_run_id, version_sheet_id, data_row_source_row, data_row_business_key,
                    data_row_account_key, data_row_row_role, data_row_dimensions)
                values (?, ?, 6, 'OpEx|T01|B100|', '계정가', 'DETAIL', '{}'::jsonb) returning data_row_id
                """, Long.class, run, sheet);
        for (int month = 1; month <= 3; month++) {
            jdbc.update("""
                    insert into cell_values (parse_run_id, data_row_id, cell_value_source_cell, cell_value_period_start,
                        cell_value_period_end, cell_value_period_kind, cell_value_value_type, cell_value_value_kind,
                        cell_value_unit_code, cell_value_normalized_value, cell_value_unit_multiplier,
                        cell_value_recognition_status)
                    values (?, ?, ?, ?, ?, 'MONTH', 'ACTUAL', 'AMOUNT', 'KRW_THOUSAND', ?, 1, 'RECOGNIZED')
                    """, run, row, "A" + month, LocalDate.of(2026, month, 1),
                    LocalDate.of(2026, month, 1).withDayOfMonth(LocalDate.of(2026, month, 1).lengthOfMonth()), month * 100);
        }
    }

    @Test
    void 한_줄의_여러_칸을_합치지_않고_모두_읽는다() {
        assertThat(parsedData.findCells(run, null, null))
                .extracting(ComparableCell::businessKey, c -> c.cell().cellValueSourceCell())
                .containsExactlyInAnyOrder(
                        org.assertj.core.groups.Tuple.tuple("OpEx|T01|B100|", "A1"),
                        org.assertj.core.groups.Tuple.tuple("OpEx|T01|B100|", "A2"),
                        org.assertj.core.groups.Tuple.tuple("OpEx|T01|B100|", "A3"));
    }

    @Test
    void 행이_있으면_모든_칸이_null이어도_비어_있지_않다() {
        assertThat(parseResult.findVersion(version)).contains(new VersionMonth(null));
        assertThat(parseResult.findVersion(-1)).isEmpty();
    }

    @Test
    void 같은_트랜잭션에서_다른_방법으로_바꾼_값을_다시_읽는다() {
        assertThat(parseView.findTemplate(template).orElseThrow().templateName()).isEqualTo("처음 이름");

        jdbc.update("update templates set template_name = '바꾼 이름' where template_id = ?", template);

        assertThat(parseView.findTemplate(template).orElseThrow().templateName()).isEqualTo("바꾼 이름");
    }

    @Test
    void jsonb_칸을_JsonNode로_읽는다() {
        SheetResponse sheet = parseView.findSheets(run, null).getFirst();

        assertThat(sheet.versionSheetLayoutSnapshot().get("columns").get(0).asString()).isEqualTo("A");
        assertThat(sheet.versionSheetLayoutSnapshot().get("n").decimalValue()).isEqualByComparingTo("1.50");
    }
}
