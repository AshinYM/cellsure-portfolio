package com.g1_3.cellsure.domain.upload;

import static com.g1_3.cellsure.domain.upload.UploadTestFiles.write;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.nio.charset.StandardCharsets;
import java.time.LocalDate;
import java.time.YearMonth;
import java.nio.file.Path;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.cycle.dto.SubmissionResponse;
import com.g1_3.cellsure.domain.cycle.service.SubmissionService;
import com.g1_3.cellsure.domain.parse.TestWorkbook;
import com.g1_3.cellsure.domain.upload.dto.UploadCommand;
import com.g1_3.cellsure.domain.upload.dto.UploadResponse;
import com.g1_3.cellsure.domain.upload.service.UploadService;
import com.g1_3.cellsure.domain.version.service.ReviewDecisionService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * CELL-136 업로드 회차 귀속. 원장의 첫 파일(회차 없음)을 승인해 계획 기준선을 만든 뒤, 월별 회신은 같은 원장·같은 연도 회차의
 * 제출 대상으로만 받는다. 받은 버전은 제출 현황에 나오고 갭 계산에 쓰인다. 실제 DB에 넣고 롤백한다.
 * 개발 시드와 섞이지 않게 계획 연도를 2099로 둔다.
 */
@SpringBootTest
@Transactional
class UploadIntegrationTest {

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

    long planner;
    long uploader;
    long template;
    long policy;
    long ledger;
    long cycle;
    long target;

    @BeforeEach
    void setUp() {
        planner = planner("it-upload-approver");
        // 직접 올린 파일은 스스로 승인할 수 없으므로 올리는 사람을 따로 둔다.
        uploader = planner("it-upload-uploader");
        template = jdbc.queryForObject("""
                insert into templates (template_key, template_name, template_subject_kind, template_workflow_scope)
                values ('IT-UPLOAD-1', '첨부1', 'TEAM', 'FULL_REVIEW') returning template_id
                """, Long.class);
        jdbc.update("""
                insert into template_revisions (template_id, template_revision_revision_no,
                    template_revision_mapping_rules, template_revision_status, template_revision_gap_error_rules,
                    created_by_app_user_id)
                values (?, 1, cast(? as jsonb), 'CONFIRMED', '{}'::jsonb, ?)
                """, template, attachment1Layout(), planner);
        policy = jdbc.queryForObject("""
                insert into gap_policies (gap_policy_revision_no, gap_policy_threshold_operator,
                    gap_policy_exception_rules, gap_policy_ping_rules, app_user_id)
                select coalesce(max(gap_policy_revision_no), 0) + 1, 'OR', '{}'::jsonb, '{}'::jsonb, ?
                from gap_policies returning gap_policy_id
                """, Long.class, planner);
        ledger = ledger("D1", YEAR);
        cycle = cycle(YEAR, 9);
        target = target(cycle, ledger);
    }

    @Test
    void 기준선을_승인한_뒤_올린_월별_회신은_제출_현황에_나오고_갭_계산에_쓰인다() {
        approve(upload(ledger, template, null, 1000));

        UploadResponse monthly = upload(ledger, template, target, 1500);

        long monthlyVersion = monthly.version().documentVersionId();
        assertThat(monthly.version().cycleTargetId()).isEqualTo(target);
        SubmissionResponse submission = submissionService.list(planner, cycle, null, null, null, null).items()
                .stream().filter(s -> s.target().cycleTargetId().equals(target)).findFirst().orElseThrow();
        assertThat(submission.versions()).extracting(v -> v.documentVersionId()).containsExactly(monthlyVersion);
        assertThat(jdbc.queryForList("""
                select gap_comparison_comparison_kind from gap_comparisons
                where cycle_target_id = ? and current_parse_run_id = ?
                """, String.class, target, monthly.parseRun().parseRunId())).contains("PLAN_VS_CURRENT");
    }

    @Test
    void 회차_없이_올린_기준선_버전은_갭을_계산하지_않는다() {
        UploadResponse baseline = upload(ledger, template, null, 1000);

        assertThat(comparisonCount(baseline.parseRun().parseRunId())).isZero();
    }

    @Test
    void 기준선과_값이_같으면_비교_기록은_남고_갭_셀은_0건이다() {
        approve(upload(ledger, template, null, 1000));

        UploadResponse monthly = upload(ledger, template, target, 1000);

        // 계산 실패(비교 기록 없음)와 정상 0건(비교 기록은 있고 갭 셀 0건)을 DB에서 구분할 수 있다.
        long parseRunId = monthly.parseRun().parseRunId();
        assertThat(comparisonCount(parseRunId)).isPositive();
        assertThat(jdbc.queryForObject("""
                select count(*) from gap_cells c join gap_comparisons g on g.gap_comparison_id = c.gap_comparison_id
                where g.current_parse_run_id = ?
                """, Long.class, parseRunId)).isZero();
    }

    @Test
    void 계획_기준선이_승인된_원장에_회차_없이_올리면_거부한다() {
        approve(upload(ledger, template, null, 1000));

        assertRejected(() -> upload(ledger, template, null, 1500), "회차 제출 대상");
    }

    @Test
    void 계획_기준선_승인_전에는_월별_회신을_받지_않는다() {
        assertRejected(() -> upload(ledger, template, target, 1000), "기준선");
    }

    @Test
    void 다른_원장의_제출_대상으로는_올릴_수_없다() {
        approve(upload(ledger, template, null, 1000));
        long other = ledger("D2", YEAR);

        assertRejected(() -> upload(ledger, template, target(cycle, other), 1500), "같은 원장");
    }

    @Test
    void 원장과_다른_연도_회차의_제출_대상으로는_올릴_수_없다() {
        approve(upload(ledger, template, null, 1000));
        long lastYearTarget = target(cycle(YEAR - 1, 9), ledger);

        assertRejected(() -> upload(ledger, template, lastYearTarget, 1500), "회차");
    }

    @Test
    void 닫힌_회차의_제출_대상으로는_올릴_수_없다() {
        approve(upload(ledger, template, null, 1000));
        jdbc.update("""
                update collection_cycles set collection_cycle_status = 'CLOSED', collection_cycle_closed_at = now()
                where collection_cycle_id = ?
                """, cycle);

        // PingPong 계약 B(11/27 PM): 마감 회차 쓰기는 400이 아니라 409 CYCLE_CLOSED다(CELL-143 때는 400).
        assertThatThrownBy(() -> upload(ledger, template, target, 1500))
                .isInstanceOfSatisfying(BusinessException.class, e -> {
                    assertThat(e.getErrorCode()).isEqualTo(ErrorCode.CONFLICT);
                    assertThat(e.getMessage()).isEqualTo("마감된 회차입니다");
                });
    }

    @Test
    void 같은_제출_대상에_다시_올리면_새_버전이_현재_제출본이_되고_갭도_새로_계산한다() {
        approve(upload(ledger, template, null, 1000));
        UploadResponse first = upload(ledger, template, target, 1500);

        UploadResponse resubmitted = upload(ledger, template, target, 1800);

        SubmissionResponse submission = submissionService.list(planner, cycle, null, null, null, null).items()
                .stream().filter(s -> s.target().cycleTargetId().equals(target)).findFirst().orElseThrow();
        assertThat(submission.versions()).extracting(v -> v.documentVersionId())
                .containsExactly(first.version().documentVersionId(), resubmitted.version().documentVersionId());
        assertThat(submission.versions().getFirst().supersededByDocumentVersionId())
                .isEqualTo(resubmitted.version().documentVersionId());
        assertThat(jdbc.queryForList("""
                select gap_comparison_comparison_kind from gap_comparisons
                where cycle_target_id = ? and current_parse_run_id = ?
                """, String.class, target, resubmitted.parseRun().parseRunId())).contains("PLAN_VS_CURRENT");
    }

    @Test
    void 없는_제출_대상이면_거부한다() {
        approve(upload(ledger, template, null, 1000));

        assertRejected(() -> upload(ledger, template, -1L, 1500), "제출 대상");
    }

    @Test
    void 원장의_양식과_다른_양식으로는_올릴_수_없다() {
        long otherTemplate = jdbc.queryForObject("""
                insert into templates (template_key, template_name, template_subject_kind, template_workflow_scope)
                values ('IT-UPLOAD-2', '다른 양식', 'TEAM', 'FULL_REVIEW') returning template_id
                """, Long.class);

        assertRejected(() -> upload(ledger, otherTemplate, null, 1000), "양식");
    }

    private UploadResponse upload(long ledgerId, long templateId, Long cycleTargetId, int amount) {
        byte[] workbook = workbook(amount, cycleTargetId == null ? 1 : 9);
        return uploadService.upload(uploader, new UploadCommand("it-upload.xlsx", write(uploads, workbook), ledgerId,
                templateId, "", null, cycleTargetId));
    }

    private long comparisonCount(long parseRunId) {
        return jdbc.queryForObject("select count(*) from gap_comparisons where current_parse_run_id = ?", Long.class,
                parseRunId);
    }

    private void approve(UploadResponse uploaded) {
        reviewDecisionService.approve(uploaded.version().documentVersionId(), uploaded.parseRun().parseRunId(),
                uploaded.version().documentVersionRowVersion(), planner);
    }

    private long planner(String key) {
        return jdbc.queryForObject("""
                insert into app_users (app_user_oauth_subject, app_user_email, app_user_display_name, app_user_role)
                values (?, ?, ?, 'PLANNER') returning app_user_id
                """, Long.class, key, key + "@example.com", key);
    }

    private long ledger(String organizationKey, int year) {
        long organization = jdbc.queryForObject("""
                insert into organizations (organization_key, organization_kind, organization_name)
                values (?, 'TEAM', ?) returning organization_id
                """, Long.class, organizationKey, organizationKey);
        return jdbc.queryForObject("""
                insert into ledgers (organization_id, template_id, ledger_planning_year, ledger_name)
                values (?, ?, ?, ?) returning ledger_id
                """, Long.class, organization, template, year, organizationKey);
    }

    private long cycle(int year, int month) {
        return jdbc.queryForObject("""
                insert into collection_cycles (collection_cycle_planning_year, collection_cycle_collection_month,
                    gap_policy_id, collection_cycle_status)
                values (?, ?, ?, 'OPEN') returning collection_cycle_id
                """, Long.class, year, LocalDate.of(year, month, 1), policy);
    }

    private long target(long cycleId, long ledgerId) {
        return jdbc.queryForObject("""
                insert into cycle_targets (collection_cycle_id, ledger_id) values (?, ?) returning cycle_target_id
                """, Long.class, cycleId, ledgerId);
    }

    /**
     * OpEx '99년 실적 블록 한 줄(T01·B100, 9월 값 amount)과 매출 한 줄. actualThrough월까지 실적.
     * 기준선은 실제 흐름처럼 1월 파일(1), 월별 회신은 9월 파일(9)로 올린다. 9월까지 실적인 기준선을 승인하면
     * 월별 회신이 승인된 9월 실적을 바꾸는 셈이라 차단된다(12/3 PM).
     */
    private static byte[] workbook(int amount, int actualThrough) {
        return TestWorkbook.withCodeSheets().answerBoundary(YearMonth.of(YEAR, actualThrough))
                .block(TestWorkbook.OPEX, 4, 5, "AS", "'99년 실적", "연간 추정").opexLabels()
                .set(TestWorkbook.OPEX, "F6", "T01").set(TestWorkbook.OPEX, "J6", "B100")
                .set(TestWorkbook.OPEX, "BB6", amount)
                // 매출 시트도 필수 시트다(E20). 없으면 업로드가 막힌다. OpEx처럼 실적 블록으로 둬야
                // 기준선에 계획 칸이 생기지 않아 "같은 값이면 갭 0건" 같은 비교 시험이 OpEx 값만으로 정해진다.
                .block(TestWorkbook.SALES, 3, 4, "H", "'99년 실적", "연간 추정")
                .set(TestWorkbook.SALES, "A5", "사업부가").set(TestWorkbook.SALES, "B5", "제품매출").set(TestWorkbook.SALES, "I5", 500)
                .bytes();
    }

    private static String attachment1Layout() {
        try (InputStream in = UploadIntegrationTest.class.getClassLoader()
                .getResourceAsStream("template-layouts/attachment1.json")) {
            return new String(in.readAllBytes(), StandardCharsets.UTF_8);
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }

    private static void assertRejected(Runnable call, String messagePart) {
        assertThatThrownBy(call::run).isInstanceOfSatisfying(BusinessException.class, e -> {
            assertThat(e.getErrorCode()).isEqualTo(ErrorCode.INVALID_REQUEST);
            assertThat(e.getMessage()).contains(messagePart);
        });
    }
}
