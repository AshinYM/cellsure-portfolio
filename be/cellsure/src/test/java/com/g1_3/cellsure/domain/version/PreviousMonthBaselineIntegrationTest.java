package com.g1_3.cellsure.domain.version;

import static com.g1_3.cellsure.domain.upload.UploadTestFiles.write;
import static org.assertj.core.api.Assertions.assertThat;

import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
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

/**
 * 추정 변경 비교 기준은 "이전 달 최종 승인본"이다(12/2 PM 결정). 이전 달 최종 승인본은 마감된 회차(전사 집계가 끝난 달) 중
 * 새 제출의 달보다 앞선 가장 최근 달에서, 철회되지 않은 마지막 승인이다. 마감된 달이 없으면 연초 계획 승인이다.
 * 같은 달 안의 수정·보완 승인과 아직 마감 전(재개 포함)인 달의 승인은 기준이 아니다.
 */
@SpringBootTest
@Transactional
class PreviousMonthBaselineIntegrationTest {

    @TempDir
    Path uploads;

    static final int YEAR = 2099;
    /** 모든 파일 금액이 같아 기준 초과 갭이 없으므로 소명·검토 요청 없이 바로 승인 큐에 든다. 이 시험은 비교 기준만 본다. */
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
    long planApproval;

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

        planApproval = approval(approve(upload(null)));
    }

    @Test
    void 이전_달_회차가_아직_열려_있으면_그_달_승인본이_아니라_계획_승인본과_비교한다() {
        approve(upload(augustTarget));

        UploadResponse september = upload(septemberTarget);

        assertThat(baselineOf(september)).isEqualTo(planApproval);
    }

    @Test
    void 이전_달이_마감되면_그_달의_철회되지_않은_마지막_승인본과_비교하고_같은_달_재제출도_같은_기준을_쓴다() {
        long augustFirst = approval(approve(upload(augustTarget)));
        ReviewDecisionResponse augustSecond = approve(upload(augustTarget));
        revoke(augustSecond);
        close(augustCycle, "8월 마감");

        UploadResponse septemberFirst = upload(septemberTarget);
        assertThat(baselineOf(septemberFirst)).isEqualTo(augustFirst);

        approve(septemberFirst);
        UploadResponse septemberSecond = upload(septemberTarget);
        assertThat(baselineOf(septemberSecond)).isEqualTo(augustFirst);
    }

    @Test
    void 마감한_달을_다시_열어_올리면_그보다_앞선_마감_달과_비교하고_다시_마감해야_다음_달의_기준이_된다() {
        long july = approval(approve(upload(julyTarget)));
        close(julyCycle, "7월 마감");
        approve(upload(augustTarget));
        close(augustCycle, "8월 마감");
        approve(upload(septemberTarget));

        reopen(augustCycle, "8월 정정");
        UploadResponse augustAgain = upload(augustTarget);
        assertThat(baselineOf(augustAgain)).isEqualTo(july);
        long augustFinal = approval(approve(augustAgain));

        UploadResponse septemberWhileAugustOpen = upload(septemberTarget);
        assertThat(baselineOf(septemberWhileAugustOpen)).isEqualTo(july);
        approve(septemberWhileAugustOpen);

        close(augustCycle, "8월 재마감");
        UploadResponse september = upload(septemberTarget);
        assertThat(baselineOf(september)).isEqualTo(augustFinal);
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

    private void reopen(long collectionCycleId, String reason) {
        cycleCloseService.reopen(planner, collectionCycleId,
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

    private UploadResponse upload(Long cycleTargetId) {
        byte[] workbook = TestWorkbook.withCodeSheets().answerBoundary(YearMonth.of(2026, 9))
                .block(TestWorkbook.OPEX, 4, 5, "AS", "'26년 실적", "연간 추정").opexLabels()
                .set(TestWorkbook.OPEX, "F6", "T01").set(TestWorkbook.OPEX, "J6", "B100")
                .set(TestWorkbook.OPEX, "BB6", AMOUNT)
                .block(TestWorkbook.SALES, 3, 4, "H", "'26년 실적", "연간 추정")
                .set(TestWorkbook.SALES, "A5", "사업부가").set(TestWorkbook.SALES, "B5", "제품매출")
                .set(TestWorkbook.SALES, "I5", 500)
                .bytes();
        return uploadService.upload(uploader, new UploadCommand("it-prev-month.xlsx", write(uploads, workbook), ledger,
                template, "", null, cycleTargetId));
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
