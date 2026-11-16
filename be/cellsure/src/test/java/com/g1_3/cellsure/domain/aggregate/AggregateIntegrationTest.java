package com.g1_3.cellsure.domain.aggregate;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.assertj.core.api.Assertions.tuple;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.YearMonth;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.aggregate.dto.AggregateResponse;
import com.g1_3.cellsure.domain.aggregate.dto.AggregateValueResponse;
import com.g1_3.cellsure.domain.aggregate.dto.UsedVersionResponse;
import com.g1_3.cellsure.domain.aggregate.service.AggregateService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * CELL-93 완료 조건: 승인된 조직만 반영된 합계(FR-M4-01, FR-M3-23).
 * 개발 시드와 섞이지 않게 계획 연도를 2099로 둔다. 실제 DB에 넣고 롤백한다.
 */
@SpringBootTest
@Transactional
class AggregateIntegrationTest {

    static final int YEAR = 2099;
    static final String ACCOUNT = "OPEX|B100";
    static final LocalDate MAY = LocalDate.of(YEAR, 5, 1);

    @Autowired
    JdbcTemplate jdbc;

    @Autowired
    AggregateService aggregateService;

    long planner;
    long member;
    long cycle;
    long fullReview;
    long parseOnly;
    int nextKey;

    @BeforeEach
    void setUp() {
        planner = user("PLANNER");
        member = user("ORG_MEMBER");
        long policy = jdbc.queryForObject("""
                insert into gap_policies (gap_policy_revision_no, gap_policy_threshold_operator,
                    gap_policy_exception_rules, gap_policy_ping_rules, app_user_id)
                select coalesce(max(gap_policy_revision_no), 0) + 1, 'OR', '{}'::jsonb, '{}'::jsonb, ?
                from gap_policies returning gap_policy_id
                """, Long.class, planner);
        cycle = jdbc.queryForObject("""
                insert into collection_cycles (collection_cycle_planning_year, collection_cycle_collection_month,
                    gap_policy_id, collection_cycle_status)
                values (?, ?, ?, 'OPEN') returning collection_cycle_id
                """, Long.class, YEAR, LocalDate.of(YEAR, 9, 1), policy);
        fullReview = template("FULL_REVIEW");
        parseOnly = template("PARSE_ONLY");
    }

    @Test
    void 승인된_조직만_합산하고_미승인_새_제출과_다른_연도_첨부2_3은_넣지_않는다() {
        // 조직 가: 승인본(계획 100, 추정 140) 뒤에 새로 올린 미승인본(추정 999)
        long a = ledger(fullReview, YEAR);
        approve(a, cells(a, 100, 140));
        cells(a, 0, 999);
        // 조직 나: 승인본(계획 50, 추정 60)
        long b = ledger(fullReview, YEAR);
        approve(b, cells(b, 50, 60));
        // 조직 다: 승인본 없음(D-11). 목록에는 있고 합계에는 없다
        long c = ledger(fullReview, YEAR);
        cells(c, 7, 7);
        // 다른 연도·첨부2·3 원장은 승인돼도 넣지 않는다
        long lastYear = ledger(fullReview, YEAR - 1);
        approve(lastYear, cells(lastYear, 1000, 1000));
        long attachment2 = ledger(parseOnly, YEAR);
        approve(attachment2, cells(attachment2, 1000, 1000));

        AggregateResponse result = aggregateService.aggregate(planner, cycle, null, null);

        assertThat(result.usedVersions()).extracting(u -> u.ledger().ledgerId(),
                u -> u.reviewEvent() == null ? null : u.reviewEvent().reviewEventAction().name(),
                u -> u.version() == null ? null : u.version().documentVersionVersionNo())
                .containsExactly(tuple(a, "APPROVE", 1), tuple(b, "APPROVE", 1), tuple(c, null, null));
        assertThat(result.values()).extracting(AggregateValueResponse::periodMonth, AggregateValueResponse::accountKey,
                AggregateValueResponse::valueType, v -> v.approvedAmount().toPlainString(),
                AggregateValueResponse::adjustmentAmount, v -> v.totalAmount().toPlainString())
                .containsExactly(
                        tuple("2099-05", ACCOUNT, "ESTIMATE", "200", null, "200"),
                        tuple("2099-05", ACCOUNT, "PLAN", "150", null, "150"));
        assertThat(result.adjustmentSet()).isNull();
    }

    @Test
    void 계정과_월로_거를_수_있다() {
        long a = ledger(fullReview, YEAR);
        approve(a, cells(a, 100, 140));

        assertThat(aggregateService.aggregate(planner, cycle, ACCOUNT, YearMonth.from(MAY)).values()).hasSize(2);
        assertThat(aggregateService.aggregate(planner, cycle, "OPEX|B999", null).values()).isEmpty();
        assertThat(aggregateService.aggregate(planner, cycle, null, YearMonth.of(YEAR, 6)).values()).isEmpty();
    }

    @Test
    void 경영기획만_볼_수_있고_없는_회차는_NOT_FOUND다() {
        assertRejected(() -> aggregateService.aggregate(member, cycle, null, null), ErrorCode.FORBIDDEN);
        assertRejected(() -> aggregateService.aggregate(planner, -1L, null, null), ErrorCode.NOT_FOUND);
    }

    private long user(String role) {
        String key = "it-aggregate-" + role + "-" + System.nanoTime();
        return jdbc.queryForObject("""
                insert into app_users (app_user_oauth_subject, app_user_email, app_user_display_name, app_user_role)
                values (?, ?, ?, ?) returning app_user_id
                """, Long.class, key, key + "@example.com", key, role);
    }

    private long template(String scope) {
        return jdbc.queryForObject("""
                insert into templates (template_key, template_name, template_subject_kind, template_workflow_scope)
                values (?, ?, 'TEAM', ?) returning template_id
                """, Long.class, "IT-AGGREGATE-" + scope, scope, scope);
    }

    private long ledger(long template, int year) {
        String key = "IT-AGG-ORG-" + (++nextKey);
        long organization = jdbc.queryForObject("""
                insert into organizations (organization_key, organization_kind, organization_name)
                values (?, 'TEAM', ?) returning organization_id
                """, Long.class, key, key);
        return jdbc.queryForObject("""
                insert into ledgers (organization_id, template_id, ledger_planning_year, ledger_name)
                values (?, ?, ?, ?) returning ledger_id
                """, Long.class, organization, template, year, key);
    }

    /** 원장에 새 버전을 올리고 5월 계획·추정 두 칸을 적재한다. 돌려주는 값은 [버전, 파싱 실행]. */
    private long[] cells(long ledger, int plan, int estimate) {
        long template = jdbc.queryForObject("select template_id from ledgers where ledger_id = ?", Long.class, ledger);
        long revision = jdbc.queryForObject("""
                insert into template_revisions (template_id, template_revision_revision_no,
                    template_revision_mapping_rules, template_revision_status, template_revision_gap_error_rules,
                    created_by_app_user_id)
                select ?, coalesce(max(template_revision_revision_no), 0) + 1, '{}'::jsonb, 'DRAFT', '{}'::jsonb, ?
                from template_revisions where template_id = ? returning template_revision_id
                """, Long.class, template, planner, template);
        long file = jdbc.queryForObject("""
                insert into file_assets (file_asset_storage_key, file_asset_original_name, file_asset_file_format,
                    file_asset_sha256, file_asset_size_bytes, file_asset_data_origin, app_user_id)
                values (?, 'agg.xlsx', 'XLSX', 'sha', 1, 'SYNTHETIC', ?) returning file_asset_id
                """, Long.class, "it/agg-" + (++nextKey) + ".xlsx", planner);
        long version = jdbc.queryForObject("""
                insert into document_versions (ledger_id, file_asset_id, document_version_version_no,
                    document_version_upload_comment, app_user_id)
                select ?, ?, count(*) + 1, '', ? from document_versions where ledger_id = ?
                returning document_version_id
                """, Long.class, ledger, file, planner, ledger);
        long run = jdbc.queryForObject("""
                insert into parse_runs (document_version_id, template_revision_id, parse_run_parser_version,
                    parse_run_status, parse_run_candidate_cell_count, parse_run_recognized_cell_count,
                    parse_run_started_at, parse_run_completed_at)
                values (?, ?, 'it', 'SUCCEEDED', 2, 2, now(), now()) returning parse_run_id
                """, Long.class, version, revision);
        long sheet = jdbc.queryForObject("""
                insert into version_sheets (parse_run_id, version_sheet_sheet_name, version_sheet_sheet_order,
                    version_sheet_sheet_role, version_sheet_layout_snapshot)
                values (?, 'OpEx', 0, 'DETAIL', '{}'::jsonb) returning version_sheet_id
                """, Long.class, run);
        long row = jdbc.queryForObject("""
                insert into data_rows (parse_run_id, version_sheet_id, data_row_source_row, data_row_business_key,
                    data_row_account_key, data_row_row_role, data_row_dimensions)
                values (?, ?, 6, 'OPEX|T01|B100', ?, 'DETAIL', '{}'::jsonb) returning data_row_id
                """, Long.class, run, sheet, ACCOUNT);
        cell(run, row, "R6", "PLAN", plan);
        cell(run, row, "AT6", "ESTIMATE", estimate);
        return new long[] {version, run};
    }

    private void cell(long run, long row, String source, String valueType, int value) {
        jdbc.update("""
                insert into cell_values (parse_run_id, data_row_id, cell_value_source_cell, cell_value_period_start,
                    cell_value_period_end, cell_value_period_kind, cell_value_value_type, cell_value_value_kind,
                    cell_value_unit_code, cell_value_normalized_value, cell_value_raw_value,
                    cell_value_unit_multiplier, cell_value_recognition_status)
                values (?, ?, ?, ?, ?, 'MONTH', ?, 'AMOUNT', 'KRW_THOUSAND', ?, ?, 1, 'RECOGNIZED')
                """, run, row, source, MAY, MAY.withDayOfMonth(31), valueType, BigDecimal.valueOf(value),
                String.valueOf(value));
    }

    /** 승인 사건을 남기고 원장의 현재 반영 승인으로 둔다. */
    private void approve(long ledger, long[] versionAndRun) {
        long event = jdbc.queryForObject("""
                insert into review_events (document_version_id, parse_run_id, review_event_action,
                    review_event_from_status, review_event_to_status, app_user_id)
                values (?, ?, 'APPROVE', 'PENDING_REVIEW', 'APPROVED', ?) returning review_event_id
                """, Long.class, versionAndRun[0], versionAndRun[1], planner);
        jdbc.update("update ledgers set current_review_event_id = ? where ledger_id = ?", event, ledger);
    }

    private static void assertRejected(Runnable call, ErrorCode expected) {
        assertThatThrownBy(call::run).isInstanceOfSatisfying(BusinessException.class,
                e -> assertThat(e.getErrorCode()).isEqualTo(expected));
    }
}
