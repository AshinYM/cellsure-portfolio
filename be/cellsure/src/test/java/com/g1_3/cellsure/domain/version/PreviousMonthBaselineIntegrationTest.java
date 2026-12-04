package com.g1_3.cellsure.domain.version;

import static com.g1_3.cellsure.domain.upload.UploadTestFiles.write;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.time.LocalDate;
import java.time.YearMonth;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.cycle.dto.CycleCloseRequest;
import com.g1_3.cellsure.domain.cycle.service.CycleCloseService;
import com.g1_3.cellsure.domain.parse.TestWorkbook;
import com.g1_3.cellsure.domain.upload.dto.UploadCommand;
import com.g1_3.cellsure.domain.upload.dto.UploadResponse;
import com.g1_3.cellsure.domain.upload.service.UploadService;
import com.g1_3.cellsure.domain.version.dto.ReviewDecisionResponse;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.service.ReviewDecisionService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.error.ErrorDetail;

/** 월별 갭 기준과 마감 회차 승인 철회의 실제 업로드·DB 경로를 검증한다. */
@SpringBootTest
@Transactional
class PreviousMonthBaselineIntegrationTest {

    @TempDir
    Path uploads;

    static final int YEAR = 2099;
    /** 기본 월별 파일의 합성 금액. */
    static final int AMOUNT = 1000;

    @Autowired JdbcTemplate jdbc;
    @Autowired UploadService uploadService;
    @Autowired ReviewDecisionService reviewDecisionService;
    @Autowired CycleCloseService cycleCloseService;
    @Autowired DocumentVersionRepository documentVersionRepository;

    long planner;
    long uploader;
    long template;
    long ledger;
    long julyCycle;
    long augustCycle;
    long julyTarget;
    long augustTarget;
    long septemberTarget;

    @BeforeEach
    void setUp() {
        planner = user("it-prev-month-planner", "PLANNER");
        uploader = user("it-prev-month-uploader", "PLANNER");
        template = jdbc.queryForObject("""
                insert into templates (template_key, template_name, template_subject_kind, template_workflow_scope)
                values ('IT-PREV-MONTH', '첨부1', 'TEAM', 'FULL_REVIEW') returning template_id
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
                values ('IT-PREV-MONTH-ORG', 'TEAM', 'IT') returning organization_id
                """, Long.class);
        ledger = jdbc.queryForObject("""
                insert into ledgers (organization_id, template_id, ledger_planning_year, ledger_name)
                values (?, ?, ?, 'IT') returning ledger_id
                """, Long.class, organization, template, YEAR);
        julyCycle = cycle(7, policy);
        augustCycle = cycle(8, policy);
        long septemberCycle = cycle(9, policy);
        julyTarget = target(julyCycle);
        augustTarget = target(augustCycle);
        septemberTarget = target(septemberCycle);

        approve(upload(null));
    }

    // 12/3 가드레일: 회차는 월 순서대로(앞선 달이 열려 있으면 뒷달 보류), 파일 경계 월 = 회차 월.
    // 기준선(setUp)은 2099-09까지 실적인 파일이다. 시험에 필요 없는 달은 skip으로 대상 없이 마감한다.

    @Test
    void 직전_달_마감본이_없으면_계획_비교만_계산한다() {
        approve(upload(julyTarget));
        close(julyCycle, "7월 마감");
        skip(augustCycle, augustTarget);

        UploadResponse september = upload(septemberTarget);

        assertThat(baselineOf(september)).isNull();
        assertThat(jdbc.queryForList("""
                select gap_comparison_comparison_kind from gap_comparisons where current_parse_run_id = ?
                """, String.class, september.parseRun().parseRunId())).containsExactly("PLAN_VS_CURRENT");
        assertThat(jdbc.queryForObject("""
                select g.gap_cell_delta_value
                from gap_comparisons c join gap_cells g using (gap_comparison_id)
                join cell_values v on v.cell_value_id = g.current_cell_value_id
                where c.current_parse_run_id = ? and v.cell_value_source_cell = 'BC6'
                """, BigDecimal.class, september.parseRun().parseRunId())).isEqualByComparingTo("100");
    }

    @Test
    void 직전_달_마감본의_추정과_동일한_대상월의_추정_및_실적을_비교한다() {
        skip(julyCycle, julyTarget);
        long august = approval(approve(upload(augustTarget, 8, 1000, 2000)));
        close(augustCycle, "8월 마감");
        // 승인된 제출 대상은 철회해야 다시 올릴 수 있다(12/3 PM). 철회하면 현재 승인본이 8월로 돌아가 9월 실적도 고칠 수 있다.
        revoke(approve(upload(septemberTarget, 9, 1100, 2200)));

        UploadResponse correction = upload(septemberTarget, 9, 1130, 2250);

        assertThat(baselineOf(correction)).isEqualTo(august);
        assertThat(jdbc.queryForList("""
                select concat(b.cell_value_value_type, '→', v.cell_value_value_type, ':',
                              trim_scale(g.gap_cell_delta_value))
                from gap_comparisons c join gap_cells g using (gap_comparison_id)
                join cell_values b on b.cell_value_id = g.baseline_cell_value_id
                join cell_values v on v.cell_value_id = g.current_cell_value_id
                where c.current_parse_run_id = ? and c.gap_comparison_comparison_kind = 'PREVIOUS_VS_CURRENT'
                """, String.class, correction.parseRun().parseRunId()))
                .containsExactlyInAnyOrder("ESTIMATE→ACTUAL:130", "ESTIMATE→ESTIMATE:250");
    }

    /** 12/3 PM 결정(#716): 회차 월보다 앞선 달의 마감 실적을 바꾼 파일은 받지 않는다. 고치려면 그 달 승인을 철회한다. */
    @Test
    void 회차_월보다_앞선_달의_마감_실적을_바꾸면_업로드를_막는다() {
        skip(julyCycle, julyTarget);
        approve(upload(augustTarget, 8, 1000, AMOUNT, AMOUNT));
        close(augustCycle, "8월 마감");

        assertThatThrownBy(() -> upload(septemberTarget, 9, 1300, AMOUNT, AMOUNT))
                .isInstanceOfSatisfying(BusinessException.class, e -> {
                    assertThat(e.getErrorCode()).isEqualTo(ErrorCode.UPLOAD_BLOCKED);
                    assertThat(e.getDetails()).singleElement().isEqualTo(new ErrorDetail.UploadBlock(
                            "CONFIRMED_VALUE_CHANGED", null, "BA6",
                            "2099-08 마감된 실적이 승인본과 다릅니다: 1,000 → 1,300"));
                });
    }

    /**
     * 기준선이 회차 월보다 뒤 달까지 실적이면(기준선 2099-09, 8월 회차) 회차 월 이후 달은 새 파일에서 추정이 된다.
     * 이 달들은 #716이 막지 않으므로 갭 계산 때 확인 필요로 남긴다(12/3 QA, #714).
     */
    @Test
    void 기준선보다_앞선_회차_파일은_막지_않고_실적_역행과_경계_월을_확인_필요로_남긴다() {
        skip(julyCycle, julyTarget);

        UploadResponse behind = upload(augustTarget, 8, 1300, AMOUNT);

        assertThat(issues(behind)).containsExactlyInAnyOrder(
                "CONFIRMED_VALUE_CHANGED:BB6:마감된 실적이 승인본과 다릅니다(새 파일에서는 추정으로 읽음): 1,000 → 1,300",
                "BOUNDARY_MISMATCH:-:마감 실적이 2099-08까지만 있어 현재 승인본(2099-09까지 실적)보다 앞섭니다. "
                        + "2099-09는 추정으로 읽었습니다. 파일의 해당월과 답안지 실적·추정 머리글을 확인해 주세요.");
    }

    @Test
    void 경계_월만_앞서고_값이_같으면_경계_월만_남긴다() {
        skip(julyCycle, julyTarget);

        UploadResponse behind = upload(augustTarget, 8, AMOUNT, AMOUNT);

        assertThat(issues(behind)).singleElement().asString().startsWith("BOUNDARY_MISMATCH:-:마감 실적이 2099-08까지만");
    }

    @Test
    void 경계_월이_승인본과_같으면_경계_월_경고가_없다() {
        skip(julyCycle, julyTarget);
        skip(augustCycle, augustTarget);

        assertThat(issues(upload(septemberTarget))).isEmpty();
    }

    /** 12/3 PM: 승인된 제출 대상은 회차가 열려 있어도 승인을 철회하기 전에는 새 파일을 받지 않는다. */
    @Test
    void 승인된_제출_대상에는_승인을_철회하기_전까지_다시_올릴_수_없다() {
        skip(julyCycle, julyTarget);
        skip(augustCycle, augustTarget);
        approve(upload(septemberTarget));

        assertThatThrownBy(() -> upload(septemberTarget)).isInstanceOfSatisfying(BusinessException.class, e -> {
            assertThat(e.getErrorCode()).isEqualTo(ErrorCode.CONFLICT);
            assertThat(e.getMessage()).isEqualTo("이미 승인된 제출 대상입니다. 고칠 내용이 있으면 승인을 철회한 뒤 다시 올리세요.");
        });
    }

    @Test
    void 승인을_철회한_제출_대상에는_다시_올릴_수_있고_철회된_버전은_대체된다() {
        skip(julyCycle, julyTarget);
        skip(augustCycle, augustTarget);
        ReviewDecisionResponse september = approve(upload(septemberTarget));
        revoke(september);

        UploadResponse resubmitted = upload(septemberTarget);

        assertThat(jdbc.queryForObject("""
                select document_version_workflow_status from document_versions where document_version_id = ?
                """, String.class, september.version().documentVersionId())).isEqualTo("SUPERSEDED");
        assertThat(resubmitted.version().cycleTargetId()).isEqualTo(septemberTarget);
    }

    @Test
    void 다른_제출_대상의_승인은_새_업로드를_막지_않는다() {
        skip(julyCycle, julyTarget);
        approve(upload(augustTarget));
        close(augustCycle, "8월 마감");

        assertThat(upload(septemberTarget).version().cycleTargetId()).isEqualTo(septemberTarget);
    }

    @Test
    void 마감_회차에서_현재_승인을_철회하면_회차도_재개되고_철회_이력이_남는다() {
        skip(julyCycle, julyTarget);
        ReviewDecisionResponse august = approve(upload(augustTarget));
        close(augustCycle, "8월 마감");

        revoke(august);

        assertThat(cycleStatus(augustCycle)).isEqualTo("OPEN");
        assertThat(jdbc.queryForObject("select count(*) from review_events where revoked_review_event_id = ?",
                Long.class, approval(august))).isEqualTo(1L);
        assertThat(jdbc.queryForObject("""
                select count(*) from audit_events where audit_event_action = 'CYCLE_REOPENED'
                and audit_event_target_key = ?
                """, Long.class, String.valueOf(augustCycle))).isEqualTo(1L);
    }

    @Test
    void 더_새로운_승인이_있으면_철회와_회차_재개_모두_하지_않는다() {
        skip(julyCycle, julyTarget);
        ReviewDecisionResponse august = approve(upload(augustTarget));
        close(augustCycle, "8월 마감");
        approve(upload(septemberTarget));

        assertThatThrownBy(() -> revoke(august)).isInstanceOfSatisfying(BusinessException.class,
                e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.DECISION_REQUIRED));
        assertThat(cycleStatus(augustCycle)).isEqualTo("CLOSED");
    }

    /** 시험에 필요 없는 달은 제출 대상을 빼고 마감한다(마감은 모든 대상 승인 뒤에만 된다). */
    private void skip(long collectionCycleId, long cycleTargetId) {
        jdbc.update("delete from cycle_targets where cycle_target_id = ?", cycleTargetId);
        close(collectionCycleId, "시험에서 건너뜀");
    }

    private java.util.List<String> issues(UploadResponse upload) {
        return jdbc.queryForList("""
                select concat(parse_issue_issue_type, ':', coalesce(parse_issue_source_range, '-'), ':',
                              parse_issue_detail ->> 'message')
                from parse_issues where current_parse_run_id = ?
                  and parse_issue_issue_type in ('CONFIRMED_VALUE_CHANGED', 'BOUNDARY_MISMATCH')
                """, String.class, upload.parseRun().parseRunId());
    }

    private String cycleStatus(long cycleId) {
        return jdbc.queryForObject("select collection_cycle_status from collection_cycles where collection_cycle_id = ?",
                String.class, cycleId);
    }

    private static Long baselineOf(UploadResponse upload) {
        return upload.version().comparisonBaselineReviewEventId();
    }

    private static long approval(ReviewDecisionResponse response) {
        return response.event().reviewEventId();
    }

    private void close(long collectionCycleId, String reason) {
        cycleCloseService.close(planner, collectionCycleId,
                new CycleCloseRequest(cycleRowVersion(collectionCycleId), reason));
    }

    private int cycleRowVersion(long collectionCycleId) {
        return jdbc.queryForObject("""
                select collection_cycle_row_version from collection_cycles where collection_cycle_id = ?
                """, Integer.class, collectionCycleId);
    }

    /** 업로드 뒤 갭 계산이 버전 행을 고치므로 화면처럼 최신 row_version을 다시 읽어 승인한다. */
    private ReviewDecisionResponse approve(UploadResponse upload) {
        long version = upload.version().documentVersionId();
        return reviewDecisionService.approve(version, upload.parseRun().parseRunId(), rowVersion(version), planner);
    }

    private void revoke(ReviewDecisionResponse approved) {
        long version = approved.version().documentVersionId();
        reviewDecisionService.revoke(version, approval(approved), "같은 달 재검토", rowVersion(version), planner);
    }

    private int rowVersion(long documentVersionId) {
        documentVersionRepository.flush();
        return documentVersionRepository.findById(documentVersionId).orElseThrow().getRowVersion();
    }

    /** 회차 제출 대상이면 그 회차 월까지 실적인 파일, 기준선이면 9월까지 실적인 파일. */
    private UploadResponse upload(Long cycleTargetId) {
        return upload(cycleTargetId, cycleTargetId == null ? 9 : monthOf(cycleTargetId), AMOUNT, AMOUNT);
    }

    private UploadResponse upload(Long cycleTargetId, int actualThrough, int september, int october) {
        return upload(cycleTargetId, actualThrough, null, september, october);
    }

    private UploadResponse upload(Long cycleTargetId, int actualThrough, Integer august, int september, int october) {
        TestWorkbook file = TestWorkbook.withCodeSheets().answerBoundary(YearMonth.of(YEAR, actualThrough))
                .block(TestWorkbook.OPEX, 4, 5, "Q", "'99년 계획", "연간 계획")
                .block(TestWorkbook.OPEX, 4, 5, "AS", "'99년 실적", "연간 추정").opexLabels()
                .set(TestWorkbook.OPEX, "AA6", 900)
                .set(TestWorkbook.OPEX, "F6", "T01").set(TestWorkbook.OPEX, "J6", "B100")
                .set(TestWorkbook.OPEX, "BB6", september).set(TestWorkbook.OPEX, "BC6", october)
                .block(TestWorkbook.SALES, 3, 4, "H", "'99년 실적", "연간 추정")
                .set(TestWorkbook.SALES, "A5", "사업부가").set(TestWorkbook.SALES, "B5", "제품매출")
                .set(TestWorkbook.SALES, "I5", 500);
        if (august != null) {
            file.set(TestWorkbook.OPEX, "BA6", august);
        }
        return uploadService.upload(uploader, new UploadCommand("it-prev-month.xlsx", write(uploads, file.bytes()),
                ledger, template, "", null, cycleTargetId));
    }

    private int monthOf(long cycleTargetId) {
        return jdbc.queryForObject("""
                select extract(month from c.collection_cycle_collection_month)::int
                from cycle_targets t join collection_cycles c using (collection_cycle_id)
                where t.cycle_target_id = ?
                """, Integer.class, cycleTargetId);
    }

    private long cycle(int month, long policy) {
        return jdbc.queryForObject("""
                insert into collection_cycles (collection_cycle_planning_year, collection_cycle_collection_month,
                    gap_policy_id, collection_cycle_status)
                values (?, ?, ?, 'OPEN') returning collection_cycle_id
                """, Long.class, YEAR, LocalDate.of(YEAR, month, 1), policy);
    }

    private long target(long collectionCycleId) {
        return jdbc.queryForObject("""
                insert into cycle_targets (collection_cycle_id, ledger_id) values (?, ?) returning cycle_target_id
                """, Long.class, collectionCycleId, ledger);
    }

    private long user(String key, String role) {
        return jdbc.queryForObject("""
                insert into app_users (app_user_oauth_subject, app_user_email, app_user_display_name, app_user_role)
                values (?, ?, ?, ?) returning app_user_id
                """, Long.class, key, key + "@example.com", key, role);
    }

    private static String attachment1Layout() {
        try (InputStream in = PreviousMonthBaselineIntegrationTest.class.getClassLoader()
                .getResourceAsStream("template-layouts/attachment1.json")) {
            return new String(in.readAllBytes(), StandardCharsets.UTF_8);
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }
}
