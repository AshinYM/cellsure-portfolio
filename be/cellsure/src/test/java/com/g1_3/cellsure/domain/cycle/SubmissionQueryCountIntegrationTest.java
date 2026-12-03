package com.g1_3.cellsure.domain.cycle;

import static com.g1_3.cellsure.domain.upload.UploadTestFiles.write;
import static org.assertj.core.api.Assertions.assertThat;

import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.nio.charset.StandardCharsets;
import java.time.LocalDate;
import java.time.YearMonth;
import java.util.List;
import java.nio.file.Path;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.cycle.dto.SubmissionResponse;
import com.g1_3.cellsure.domain.cycle.service.SubmissionService;
import com.g1_3.cellsure.domain.parse.TestWorkbook;
import com.g1_3.cellsure.domain.upload.dto.UploadCommand;
import com.g1_3.cellsure.domain.upload.dto.UploadResponse;
import com.g1_3.cellsure.domain.upload.service.UploadService;
import com.g1_3.cellsure.domain.version.service.ReviewDecisionService;
import com.g1_3.cellsure.global.SqlStatementCounter;

/**
 * API-CY-04 제출 현황은 회차의 제출 대상마다 현재 버전의 소명·갭을 함께 돌려준다. 대상마다 따로 조회하면 대상 수만큼 SQL이
 * 늘어난다(회차 하나에 조직 수십 곳). 대상이 늘어도 SQL 수가 같은지 본다. 실제 DB에 넣고 롤백한다.
 */
@SpringBootTest
@Transactional
@Import(SqlStatementCounter.Config.class)
class SubmissionQueryCountIntegrationTest {

    @TempDir
    Path uploads;

    static final int YEAR = 2099;

    @Autowired
    JdbcTemplate jdbc;

    @Autowired
    UploadService uploadService;

    @Autowired
    ReviewDecisionService reviewDecisionService;

    @Autowired
    SubmissionService submissionService;

    @Autowired
    SqlStatementCounter sqlCounter;

    long planner;
    long uploader;
    long template;
    long cycle;

    @BeforeEach
    void setUp() {
        planner = planner("it-sub-count-approver");
        uploader = planner("it-sub-count-uploader");
        template = jdbc.queryForObject("""
                insert into templates (template_key, template_name, template_subject_kind, template_workflow_scope)
                values ('IT-SUB-COUNT', '첨부1', 'TEAM', 'FULL_REVIEW') returning template_id
                """, Long.class);
        jdbc.update("""
                insert into template_revisions (template_id, template_revision_revision_no,
                    template_revision_mapping_rules, template_revision_status, template_revision_gap_error_rules,
                    created_by_app_user_id)
                values (?, 1, cast(? as jsonb), 'CONFIRMED', '{}'::jsonb, ?)
                """, template, attachment1Layout(), planner);
        long policy = jdbc.queryForObject("""
                insert into gap_policies (gap_policy_revision_no, gap_policy_rate_threshold, gap_policy_threshold_operator,
                    gap_policy_exception_rules, gap_policy_ping_rules, app_user_id)
                select coalesce(max(gap_policy_revision_no), 0) + 1, 0.05, 'OR', '{}'::jsonb, '{}'::jsonb, ?
                from gap_policies returning gap_policy_id
                """, Long.class, planner);
        cycle = jdbc.queryForObject("""
                insert into collection_cycles (collection_cycle_planning_year, collection_cycle_collection_month,
                    gap_policy_id, collection_cycle_status)
                values (?, ?, ?, 'OPEN') returning collection_cycle_id
                """, Long.class, YEAR, LocalDate.of(YEAR, 9, 1), policy);
    }

    @Test
    void 제출_현황_조회의_SQL_수는_제출_대상_수와_무관하다() {
        submitMonthly("SC1");
        int oneTarget = countListQueries(1);

        submitMonthly("SC2");
        submitMonthly("SC3");
        int threeTargets = countListQueries(3);

        assertThat(threeTargets).isEqualTo(oneTarget);
    }

    private int countListQueries(int expectedTargets) {
        sqlCounter.reset();
        List<SubmissionResponse> items = submissionService.list(planner, cycle, null, null, null, null).items();
        int count = sqlCounter.count();
        // 대상마다 현재 버전과 갭 비교 기록이 있어야 소명·파싱 실행·비교·갭 셀 조회가 모두 일어난다.
        assertThat(items).hasSize(expectedTargets).allSatisfy(s -> assertThat(s.versions()).isNotEmpty());
        assertThat(jdbc.queryForObject("""
                select count(distinct g.cycle_target_id) from gap_comparisons g
                join cycle_targets t on t.cycle_target_id = g.cycle_target_id where t.collection_cycle_id = ?
                """, Integer.class, cycle)).isEqualTo(expectedTargets);
        return count;
    }

    /** 원장마다 기준선을 승인하고, 값을 바꾼 월별 회신을 이 회차 제출 대상으로 올린다(갭 비교가 생긴다). */
    private void submitMonthly(String organizationKey) {
        long ledger = ledger(organizationKey);
        long target = jdbc.queryForObject("""
                insert into cycle_targets (collection_cycle_id, ledger_id) values (?, ?) returning cycle_target_id
                """, Long.class, cycle, ledger);
        UploadResponse baseline = upload(ledger, null, 1000);
        reviewDecisionService.approve(baseline.version().documentVersionId(), baseline.parseRun().parseRunId(),
                baseline.version().documentVersionRowVersion(), planner);
        upload(ledger, target, 1500);
    }

    private UploadResponse upload(long ledger, Long cycleTargetId, int amount) {
        // 기준선은 실제 흐름처럼 1월 파일로 둔다. 9월까지 실적인 기준선을 승인하면 월별 회신이 승인된 9월 실적을 바꾸는 셈이라 차단된다(12/3 PM).
        byte[] workbook = TestWorkbook.withCodeSheets().answerBoundary(YearMonth.of(YEAR, cycleTargetId == null ? 1 : 9))
                .block(TestWorkbook.OPEX, 4, 5, "AS", "'99년 실적", "연간 추정").opexLabels()
                .set(TestWorkbook.OPEX, "F6", "T01").set(TestWorkbook.OPEX, "J6", "B100")
                .set(TestWorkbook.OPEX, "BB6", amount)
                .block(TestWorkbook.SALES, 3, 4, "H", "'99년 실적", "연간 추정")
                .set(TestWorkbook.SALES, "A5", "사업부가").set(TestWorkbook.SALES, "B5", "제품매출")
                .set(TestWorkbook.SALES, "I5", 500)
                .bytes();
        return uploadService.upload(uploader, new UploadCommand("it-sub-count.xlsx", write(uploads, workbook), ledger, template, "",
                null, cycleTargetId));
    }

    private long planner(String key) {
        return jdbc.queryForObject("""
                insert into app_users (app_user_oauth_subject, app_user_email, app_user_display_name, app_user_role)
                values (?, ?, ?, 'PLANNER') returning app_user_id
                """, Long.class, key, key + "@example.com", key);
    }

    private long ledger(String organizationKey) {
        long organization = jdbc.queryForObject("""
                insert into organizations (organization_key, organization_kind, organization_name)
                values (?, 'TEAM', ?) returning organization_id
                """, Long.class, organizationKey, organizationKey);
        return jdbc.queryForObject("""
                insert into ledgers (organization_id, template_id, ledger_planning_year, ledger_name)
                values (?, ?, ?, ?) returning ledger_id
                """, Long.class, organization, template, YEAR, organizationKey);
    }

    private static String attachment1Layout() {
        try (InputStream in = SubmissionQueryCountIntegrationTest.class.getClassLoader()
                .getResourceAsStream("template-layouts/attachment1.json")) {
            return new String(in.readAllBytes(), StandardCharsets.UTF_8);
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }
}
