package com.g1_3.cellsure.domain.cycle;

import static com.g1_3.cellsure.domain.upload.UploadTestFiles.write;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.time.LocalDate;
import java.time.YearMonth;
import java.util.List;
import java.util.Map;
import java.nio.file.Path;

import org.assertj.core.api.ThrowableAssert.ThrowingCallable;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.aggregate.dto.AdjustmentRequest;
import com.g1_3.cellsure.domain.aggregate.service.AdjustmentService;
import com.g1_3.cellsure.domain.aggregate.service.AggregateService;
import com.g1_3.cellsure.domain.cycle.service.SubmissionService;
import com.g1_3.cellsure.domain.gap.dto.PolicyRevisionRequest;
import com.g1_3.cellsure.domain.gap.service.GapPolicyService;
import com.g1_3.cellsure.domain.notification.dto.PingSettingsRequest;
import com.g1_3.cellsure.domain.notification.service.PingService;
import com.g1_3.cellsure.domain.notification.service.PingSettingsService;
import com.g1_3.cellsure.domain.notification.service.ReminderService;
import com.g1_3.cellsure.domain.parse.TestWorkbook;
import com.g1_3.cellsure.domain.reason.dto.PlanningRevisionRequest;
import com.g1_3.cellsure.domain.reason.dto.ReasonRequest;
import com.g1_3.cellsure.domain.reason.dto.ReviewSubmitRequest;
import com.g1_3.cellsure.domain.reason.service.ReasonService;
import com.g1_3.cellsure.domain.reason.service.ReviewRequestService;
import com.g1_3.cellsure.domain.upload.dto.UploadCommand;
import com.g1_3.cellsure.domain.upload.dto.UploadResponse;
import com.g1_3.cellsure.domain.upload.service.UploadService;
import com.g1_3.cellsure.domain.version.service.ReviewDecisionService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.error.ErrorDetail;

import tools.jackson.databind.json.JsonMapper;

/**
 * PingPong 계약 B(11/27 PM): 마감된 회차에는 쓰지 않는다. 쓰기는 409 CONFLICT "마감된 회차입니다"와
 * error.details[0].reason=CYCLE_CLOSED, 읽기는 그대로다. 실제 DB, 시험마다 롤백.
 */
@SpringBootTest
@Transactional
class CycleLockIntegrationTest {

    @TempDir
    Path uploads;

    static final int YEAR = 2099;

    @Autowired JdbcTemplate jdbc;
    @Autowired JsonMapper jsonMapper;
    @Autowired UploadService uploadService;
    @Autowired ReviewDecisionService reviewDecisionService;
    @Autowired ReasonService reasonService;
    @Autowired ReviewRequestService reviewRequestService;
    @Autowired AdjustmentService adjustmentService;
    @Autowired GapPolicyService gapPolicyService;
    @Autowired PingSettingsService pingSettingsService;
    @Autowired PingService pingService;
    @Autowired ReminderService reminderService;
    @Autowired SubmissionService submissionService;
    @Autowired AggregateService aggregateService;

    long planner;
    long uploader;
    long template;
    long ledger;
    long cycle;
    long target;
    UploadResponse monthly;

    @BeforeEach
    void setUp() {
        planner = user("it-lock-approver", "PLANNER");
        uploader = user("it-lock-uploader", "PLANNER");
        template = jdbc.queryForObject("""
                insert into templates (template_key, template_name, template_subject_kind, template_workflow_scope)
                values ('IT-LOCK', '첨부1', 'TEAM', 'FULL_REVIEW') returning template_id
                """, Long.class);
        jdbc.update("""
                insert into template_revisions (template_id, template_revision_revision_no,
                    template_revision_mapping_rules, template_revision_status, template_revision_gap_error_rules,
                    created_by_app_user_id)
                values (?, 1, cast(? as jsonb), 'CONFIRMED', '{}'::jsonb, ?)
                """, template, attachment1Layout(), planner);
        long policy = jdbc.queryForObject("""
                insert into gap_policies (gap_policy_revision_no, gap_policy_threshold_operator,
                    gap_policy_exception_rules, gap_policy_ping_rules, app_user_id)
                select coalesce(max(gap_policy_revision_no), 0) + 1, 'OR', '{}'::jsonb, '{"remind_after_days": 0}'::jsonb, ?
                from gap_policies returning gap_policy_id
                """, Long.class, planner);
        long organization = jdbc.queryForObject("""
                insert into organizations (organization_key, organization_kind, organization_name)
                values ('IT-LOCK-ORG', 'TEAM', 'IT') returning organization_id
                """, Long.class);
        ledger = jdbc.queryForObject("""
                insert into ledgers (organization_id, template_id, ledger_planning_year, ledger_name)
                values (?, ?, ?, 'IT') returning ledger_id
                """, Long.class, organization, template, YEAR);
        cycle = jdbc.queryForObject("""
                insert into collection_cycles (collection_cycle_planning_year, collection_cycle_collection_month,
                    gap_policy_id, collection_cycle_status)
                values (?, ?, ?, 'OPEN') returning collection_cycle_id
                """, Long.class, YEAR, LocalDate.of(YEAR, 9, 1), policy);
        target = jdbc.queryForObject("""
                insert into cycle_targets (collection_cycle_id, ledger_id) values (?, ?) returning cycle_target_id
                """, Long.class, cycle, ledger);
        UploadResponse baseline = upload(null, 1000);
        reviewDecisionService.approve(baseline.version().documentVersionId(), baseline.parseRun().parseRunId(),
                baseline.version().documentVersionRowVersion(), planner);
        monthly = upload(target, 1500);
        jdbc.update("""
                update collection_cycles set collection_cycle_status = 'CLOSED', collection_cycle_closed_at = now()
                where collection_cycle_id = ?
                """, cycle);
    }

    @Test
    void 마감_회차_대상으로는_업로드할_수_없다() {
        assertClosed(() -> upload(target, 1700));
    }

    @Test
    void 마감_회차_버전의_소명_작성_수정_정리본은_막힌다() {
        long version = monthly.version().documentVersionId();
        assertClosed(() -> reasonService.create(version, uploader, new ReasonRequest("소명", List.of(1L))));
        long reason = jdbc.queryForObject("""
                insert into gap_reasons (document_version_id, app_user_id) values (?, ?) returning gap_reason_id
                """, Long.class, version, uploader);
        assertClosed(() -> reasonService.revise(reason, uploader, new ReasonRequest("소명", List.of(1L))));
        assertClosed(() -> reasonService.addPlanningRevision(reason, planner, new PlanningRevisionRequest(null, "정리")));
    }

    @Test
    void 마감_회차_버전의_검토_요청_승인_반려는_막힌다() {
        long version = monthly.version().documentVersionId();
        long run = monthly.parseRun().parseRunId();
        int rowVersion = monthly.version().documentVersionRowVersion();
        assertClosed(() -> reviewRequestService.submit(version, uploader, new ReviewSubmitRequest(List.of(), rowVersion)));
        assertClosed(() -> reviewDecisionService.approve(version, run, rowVersion, planner));
        assertClosed(() -> reviewDecisionService.reject(version, run, "다시", rowVersion, planner));
    }

    @Test
    void 마감_회차의_조정_갭_기준_Ping_설정은_바꿀_수_없다() {
        assertClosed(() -> adjustmentService.save(planner, cycle, new AdjustmentRequest(List.of())));
        assertClosed(() -> gapPolicyService.revise(planner, cycle,
                new PolicyRevisionRequest(new BigDecimal("0.1"), null, "OR")));
        assertClosed(() -> pingSettingsService.save(cycle, planner,
                new PingSettingsRequest(List.of(), jsonMapper.valueToTree(Map.of("remind_after_days", 3)))));
    }

    @Test
    void 마감_회차_버전에는_Ping을_보낼_수_없고_리마인드는_오류_없이_건너뛴다() {
        long version = monthly.version().documentVersionId();
        assertClosed(() -> pingService.ping(version, planner));
        assertThat(reminderService.remind()).isZero();
    }

    @Test
    void 마감_회차의_제출_현황과_집계는_그대로_읽는다() {
        assertThat(submissionService.list(planner, cycle, null, null, null, null).items()).hasSize(1);
        assertThat(aggregateService.aggregate(planner, cycle, null, null)).isNotNull();
    }

    private static void assertClosed(ThrowingCallable call) {
        assertThatThrownBy(call).isInstanceOfSatisfying(BusinessException.class, e -> {
            assertThat(e.getErrorCode()).isEqualTo(ErrorCode.CONFLICT);
            assertThat(e.getMessage()).isEqualTo("마감된 회차입니다");
            assertThat(e.getDetails()).containsExactly(new ErrorDetail.CycleClosed("CYCLE_CLOSED"));
        });
    }

    private UploadResponse upload(Long cycleTargetId, int amount) {
        // 기준선은 실제 흐름처럼 1월 파일로 둔다. 9월까지 실적인 기준선을 승인하면 월별 회신이 승인된 9월 실적을 바꾸는 셈이라 차단된다(12/3 PM).
        byte[] workbook = TestWorkbook.withCodeSheets().answerBoundary(YearMonth.of(YEAR, cycleTargetId == null ? 1 : 9))
                .block(TestWorkbook.OPEX, 4, 5, "AS", "'99년 실적", "연간 추정").opexLabels()
                .set(TestWorkbook.OPEX, "F6", "T01").set(TestWorkbook.OPEX, "J6", "B100")
                .set(TestWorkbook.OPEX, "BB6", amount)
                .block(TestWorkbook.SALES, 3, 4, "H", "'99년 실적", "연간 추정")
                .set(TestWorkbook.SALES, "A5", "사업부가").set(TestWorkbook.SALES, "B5", "제품매출")
                .set(TestWorkbook.SALES, "I5", 500)
                .bytes();
        return uploadService.upload(uploader,
                new UploadCommand("it-lock.xlsx", write(uploads, workbook), ledger, template, "", null, cycleTargetId));
    }

    private long user(String key, String role) {
        return jdbc.queryForObject("""
                insert into app_users (app_user_oauth_subject, app_user_email, app_user_display_name, app_user_role)
                values (?, ?, ?, ?) returning app_user_id
                """, Long.class, key, key + "@example.com", key, role);
    }

    private static String attachment1Layout() {
        try (InputStream in = CycleLockIntegrationTest.class.getClassLoader()
                .getResourceAsStream("template-layouts/attachment1.json")) {
            return new String(in.readAllBytes(), StandardCharsets.UTF_8);
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }
}
