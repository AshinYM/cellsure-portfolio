package com.g1_3.cellsure.domain.cycle;

import static com.g1_3.cellsure.domain.upload.UploadTestFiles.write;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.time.YearMonth;
import java.time.ZoneId;
import java.util.List;

import org.assertj.core.api.ThrowableAssert.ThrowingCallable;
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

/**
 * 워크플로 가드레일(12/3 PM 작업지시 BE-1·BE-3·BE-4): 회차 월 = 파일 경계 월, 앞선 달이 열려 있으면 뒷달 쓰기 보류,
 * 마감은 모든 대상 승인 뒤에만, 마감하면 다음 달 회차를 연다. 실제 업로드·DB 경로로 확인한다.
 */
@SpringBootTest
@Transactional
class CycleGuardrailIntegrationTest {

    static final int YEAR = 2099;
    static final String YY = "'99";
    static final String ANSWER_SHEET = "답안지_IFRS15後";
    static final String NOT_OPENED = "NOT_OPENED";

    @TempDir
    Path uploads;

    @Autowired JdbcTemplate jdbc;
    @Autowired UploadService uploadService;
    @Autowired ReviewDecisionService reviewDecisionService;
    @Autowired CycleCloseService cycleCloseService;
    @Autowired DocumentVersionRepository documentVersionRepository;

    long planner;
    long uploader;
    long template;
    long policy;
    long ledger;
    long otherLedger;
    long january;
    long januaryTarget;

    @BeforeEach
    void setUp() {
        planner = jdbc.queryForObject("""
                insert into app_users (app_user_oauth_subject, app_user_email, app_user_display_name, app_user_role)
                values ('it-guardrail-planner', 'it-guardrail-planner@example.com', 'it-guardrail-planner', 'PLANNER')
                returning app_user_id
                """, Long.class);
        uploader = jdbc.queryForObject("""
                insert into app_users (app_user_oauth_subject, app_user_email, app_user_display_name, app_user_role)
                values ('it-guardrail-uploader', 'it-guardrail-uploader@example.com', 'it-guardrail-uploader', 'PLANNER')
                returning app_user_id
                """, Long.class);
        template = jdbc.queryForObject("""
                insert into templates (template_key, template_name, template_subject_kind, template_workflow_scope)
                values ('IT-GUARDRAIL', '첨부1', 'TEAM', 'FULL_REVIEW') returning template_id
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
                select coalesce(max(gap_policy_revision_no), 0) + 1, 'OR', '{}'::jsonb, '{"remind_after_days": 0}'::jsonb, ?
                from gap_policies returning gap_policy_id
                """, Long.class, planner);
        ledger = ledger("IT-GUARDRAIL-ORG-A");
        otherLedger = ledger("IT-GUARDRAIL-ORG-B");
        january = cycle(1);
        januaryTarget = target(january, ledger);
        target(january, otherLedger);

        approve(upload(null, ledger, 1, 1000));
        approve(upload(null, otherLedger, 1, 1000));
    }

    // ---- BE-1: 회차 월 = 파일 경계 월 ----

    @Test
    void 회차_월과_답안지_경계_월이_다른_파일은_적재하지_않는다() {
        assertBlocked(() -> upload(januaryTarget, ledger, 9, 1000), "BOUNDARY_MISMATCH", "2099-01", "2099-09");
        assertBlocked(() -> upload(januaryTarget, ledger, 2, 1000), "BOUNDARY_MISMATCH", "2099-01", "2099-02");
        assertThat(versionsOf(januaryTarget)).isZero();
    }

    @Test
    void 지정한_해당월이_회차_월과_다르면_머리글이_맞아도_적재하지_않는다() {
        assertBlocked(() -> upload(januaryTarget, ledger, 1, 1000, 3), "BOUNDARY_MISMATCH", "2099-01", "3월");
        assertThat(versionsOf(januaryTarget)).isZero();
    }

    @Test
    void 답안지_경계_월을_읽지_못하면_월별_회신을_적재하지_않는다() {
        assertBlocked(() -> upload(januaryTarget, ledger, null, 1000), "BOUNDARY_UNKNOWN", "2099-01");
    }

    @Test
    void 회차_월과_같은_파일은_지정_여부와_관계없이_받는다() {
        assertThat(upload(januaryTarget, ledger, 1, 1000).version().documentVersionId()).isNotNull();
        assertThat(upload(januaryTarget, ledger, 1, 1000, 1).version().documentVersionId()).isNotNull();
    }

    // ---- 원장 연도 = 파일 원장 연도(12/3 연도 전환) ----

    /** 서버 QA(12/3): 마케팅본부 원장에 이동통신 파일이 올라갔다. 파일 줄의 조직 중 고른 원장의 조직이 없으면 막는다. */
    @Test
    void 파일의_사업부코드가_모두_다른_조직이면_적재하지_않는다() {
        long fileOrganizationLedger = ledger("D1");
        long wrongLedger = ledger("IT-GUARDRAIL-ORG-C");

        assertThatThrownBy(() -> upload(null, wrongLedger, 1, 1000))
                .isInstanceOfSatisfying(BusinessException.class, e -> {
                    assertThat(e.getErrorCode()).isEqualTo(ErrorCode.UPLOAD_BLOCKED);
                    assertThat(e.getDetails()).singleElement().isInstanceOfSatisfying(ErrorDetail.UploadBlock.class,
                            d -> {
                                assertThat(d.issueType()).isEqualTo("ORGANIZATION_MISMATCH");
                                assertThat(d.message()).contains("IT-GUARDRAIL-ORG-C", "D1");
                            });
                });
        assertThat(jdbc.queryForObject("select count(*) from document_versions where ledger_id = ?", Integer.class,
                wrongLedger)).isZero();
        assertThat(upload(null, fileOrganizationLedger, 1, 1000).version().documentVersionId()).isNotNull();
    }

    @Test
    void 원장_연도와_다른_해의_파일은_기준선으로도_적재하지_않는다() {
        long newLedger = ledger("IT-GUARDRAIL-ORG-C");

        assertThatThrownBy(() -> upload(null, newLedger, 1, 1000, null, "'98"))
                .isInstanceOfSatisfying(BusinessException.class, e -> {
                    assertThat(e.getErrorCode()).isEqualTo(ErrorCode.UPLOAD_BLOCKED);
                    assertThat(e.getDetails()).singleElement().isInstanceOfSatisfying(ErrorDetail.UploadBlock.class,
                            d -> {
                                assertThat(d.issueType()).isEqualTo("BOUNDARY_MISMATCH");
                                assertThat(d.message()).contains("2099", "2098");
                            });
                });
        assertThat(jdbc.queryForObject("select count(*) from document_versions where ledger_id = ?", Integer.class,
                newLedger)).isZero();
    }

    @Test
    void 다음_해_계획_블록이_있는_앞_해_파일은_다음_해_원장의_기준선으로_받는다() {
        // F9 시연: 2098 파일('99 계획 초안 포함)을 2099 원장에 기준선으로 올린다
        long newLedger = ledger("IT-GUARDRAIL-ORG-D");
        byte[] bytes = TestWorkbook.withCodeSheets().answerBoundary(YearMonth.of(2098, 9))
                .block(TestWorkbook.OPEX, 4, 5, "Q", "'98년 계획", "연간 계획")
                .block(TestWorkbook.OPEX, 4, 5, "AE", "'98년 실적", "연간 추정")
                .block(TestWorkbook.OPEX, 4, 5, "AS", "'99년 계획", "연간 계획").opexLabels()
                .set(TestWorkbook.OPEX, "F6", "T01").set(TestWorkbook.OPEX, "J6", "B100")
                .set(TestWorkbook.OPEX, "AT6", 1000)
                .block(TestWorkbook.SALES, 3, 4, "H", "'98년 실적", "연간 추정")
                .set(TestWorkbook.SALES, "A5", "사업부가").set(TestWorkbook.SALES, "B5", "제품매출")
                .set(TestWorkbook.SALES, "I5", 500)
                .bytes();

        UploadResponse response = uploadService.upload(uploader, new UploadCommand("it-guardrail.xlsx",
                write(uploads, bytes), newLedger, template, "", null, null));

        assertThat(response.version().documentVersionId()).isNotNull();
    }

    // ---- BE-4: 마감 검증과 다음 달 회차 ----

    @Test
    void 승인되지_않은_제출_대상이_있으면_수동_마감도_거부한다() {
        approve(upload(januaryTarget, ledger, 1, 1000));

        assertConflict(() -> close(january), "확정을 막는 제출 대상");
        assertThat(status(january)).isEqualTo("OPEN");
    }

    @Test
    void 마감하면_다음_달_회차와_원장별_제출_대상을_연다() {
        closeJanuary();

        Long february = cycleId(2);
        assertThat(february).isNotNull();
        assertThat(status(february)).isEqualTo("OPEN");
        assertThat(jdbc.queryForObject("select gap_policy_id from collection_cycles where collection_cycle_id = ?",
                Long.class, february)).isEqualTo(latestPolicy());
        assertThat(jdbc.queryForObject("select collection_cycle_due_at from collection_cycles where collection_cycle_id = ?",
                OffsetDateTime.class, february).toInstant())
                .isEqualTo(LocalDate.of(YEAR, 3, 10).atTime(18, 0).atZone(ZoneId.of("Asia/Seoul")).toInstant());
        assertThat(jdbc.queryForList("select ledger_id from cycle_targets where collection_cycle_id = ? order by ledger_id",
                Long.class, february)).containsExactly(ledger, otherLedger);
    }

    @Test
    void 십이월을_마감하면_다음_회차를_만들지_않는다() {
        long december = cycle(12);
        target(december, ledger);
        jdbc.update("update collection_cycles set collection_cycle_status = 'CLOSED', collection_cycle_closed_at = now() "
                + "where collection_cycle_id = ?", january);
        approve(upload(target(december), ledger, 12, 1000));

        close(december);

        assertThat(jdbc.queryForObject("select count(*) from collection_cycles where collection_cycle_planning_year = ?",
                Long.class, YEAR + 1)).isZero();
    }

    @Test
    void 앞선_달_회차가_열려_있으면_뒷달을_마감하지_않는다() {
        long february = cycle(2);

        assertConflict(() -> close(february), "앞선 2099-01 회차가 아직 마감되지 않았습니다");
    }

    @Test
    void 철회로_다시_연_달을_재마감해도_다음_달_회차를_새로_만들지_않는다() {
        ReviewDecisionResponse approved = closeJanuary();
        long february = cycleId(2);
        revoke(approved);

        approve(upload(januaryTarget, ledger, 1, 1000));
        close(january);

        assertThat(cycleId(2)).isEqualTo(february);
        assertThat(jdbc.queryForObject("select count(*) from cycle_targets where collection_cycle_id = ?", Long.class,
                february)).isEqualTo(2L);
    }

    @Test
    void 수동_재개는_가장_최근_마감_회차만_한다() {
        closeJanuary();
        long february = cycleId(2);
        approve(upload(target(february, ledger), ledger, 2, 1000));
        approve(upload(target(february, otherLedger), otherLedger, 2, 1000));
        close(february);

        assertConflict(() -> reopen(january), "가장 최근에 마감한 회차만");
        reopen(february);
        assertThat(status(february)).isEqualTo("OPEN");
    }

    // ---- BE-3: 앞선 달이 열려 있으면 뒷달 쓰기 보류 ----

    @Test
    void 앞선_달_회차가_열려_있으면_뒷달_업로드를_보류한다() {
        long february = cycle(2);
        long februaryTarget = target(february, ledger);

        assertConflict(() -> upload(februaryTarget, ledger, 2, 1000), "앞선 2099-01 회차");
        assertThat(versionsOf(februaryTarget)).isZero();
    }

    @Test
    void 지난_달을_다시_열면_그_조직만_다음_달_쓰기를_보류한다() {
        ReviewDecisionResponse januaryApproval = closeJanuary();
        long february = cycleId(2);
        revoke(januaryApproval);

        approve(upload(target(february, otherLedger), otherLedger, 2, 1000));
        assertConflict(() -> upload(target(february, ledger), ledger, 2, 1000), "앞선 2099-01 회차");
        assertConflict(() -> close(february), "앞선 2099-01 회차가 아직 마감되지 않았습니다");
    }

    // ---- 미개시 회차(12/3 결정: 아직 안 연 달) ----

    @Test
    void 미개시_회차에는_업로드하지_않는다() {
        long februaryTarget = target(cycle(2, NOT_OPENED), ledger);

        assertThatThrownBy(() -> upload(februaryTarget, ledger, 2, 1000))
                .isInstanceOfSatisfying(BusinessException.class, e -> {
                    assertThat(e.getErrorCode()).isEqualTo(ErrorCode.CONFLICT);
                    assertThat(e.getMessage()).contains("아직 열리지 않은 회차");
                    assertThat(e.getDetails()).containsExactly(new ErrorDetail.CycleClosed("CYCLE_NOT_OPENED"));
                });
        assertThat(versionsOf(februaryTarget)).isZero();
    }

    @Test
    void 미개시_회차는_마감하거나_재개하지_않는다() {
        long february = cycle(2, NOT_OPENED);

        assertConflict(() -> close(february), "아직 열리지 않은 회차");
        assertConflict(() -> reopen(february), "마감된 회차만");
        assertThat(status(february)).isEqualTo(NOT_OPENED);
    }

    @Test
    void 마감하면_미개시인_다음_달_회차를_연다() {
        long february = cycle(2, NOT_OPENED);

        closeJanuary();

        assertThat(cycleId(2)).isEqualTo(february);
        assertThat(status(february)).isEqualTo("OPEN");
        assertThat(jdbc.queryForList("select ledger_id from cycle_targets where collection_cycle_id = ? order by ledger_id",
                Long.class, february)).containsExactly(ledger, otherLedger);
    }

    /** 기준 개정은 다음 회차부터 적용한다(FN-GP-02, API-GP-03). 미리 만든 회차는 열릴 때 최신 개정을 건다. */
    @Test
    void 미개시_회차를_열면_그때의_최신_갭_기준을_건다() {
        long february = cycle(2, NOT_OPENED);
        long revised = newerPolicy();

        closeJanuary();

        assertThat(policyOf(february)).isEqualTo(revised);
        assertThat(policyOf(january)).isEqualTo(policy);
    }

    @Test
    void 미개시_1월을_열면_그때의_최신_갭_기준을_건다() {
        jdbc.update("update collection_cycles set collection_cycle_status = 'NOT_OPENED' where collection_cycle_id = ?",
                january);
        long revised = newerPolicy();

        approve(upload(null, ledger("IT-GUARDRAIL-ORG-C"), 1, 1000));

        assertThat(status(january)).isEqualTo("OPEN");
        assertThat(policyOf(january)).isEqualTo(revised);
    }

    @Test
    void 모든_원장의_계획_기준선이_승인되면_미개시_1월_회차를_연다() {
        jdbc.update("update collection_cycles set collection_cycle_status = 'NOT_OPENED' where collection_cycle_id = ?",
                january);
        long thirdLedger = ledger("IT-GUARDRAIL-ORG-C");
        long fourthLedger = ledger("IT-GUARDRAIL-ORG-D");

        approve(upload(null, thirdLedger, 1, 1000));
        assertThat(status(january)).isEqualTo(NOT_OPENED);

        approve(upload(null, fourthLedger, 1, 1000));
        assertThat(status(january)).isEqualTo("OPEN");
        assertThat(jdbc.queryForList("select ledger_id from cycle_targets where collection_cycle_id = ? order by ledger_id",
                Long.class, january)).containsExactly(ledger, otherLedger, thirdLedger, fourthLedger);
    }

    /** 작업지시 검증 5: 2월 수집 중 1월 정정 → 2월 보류 → 1월 재승인·재마감 → 2월 재개. */
    @Test
    void 지난_달을_정정하는_동안_다음_달은_멈췄다가_재마감_뒤_이어간다() {
        ReviewDecisionResponse januaryApproval = closeJanuary();
        long februaryTarget = target(cycleId(2), ledger);

        revoke(januaryApproval);
        assertThat(status(january)).isEqualTo("OPEN");
        assertConflict(() -> upload(februaryTarget, ledger, 2, 1000), "앞선 2099-01 회차");

        approve(upload(januaryTarget, ledger, 1, 1100));
        close(january);

        assertThat(upload(februaryTarget, ledger, 2, 1100).version().documentVersionId()).isNotNull();
    }

    // ---- 도우미 ----

    /** 1월 두 원장을 모두 승인하고 마감한다. 첫 원장의 승인을 돌려준다. */
    private ReviewDecisionResponse closeJanuary() {
        ReviewDecisionResponse approved = approve(upload(januaryTarget, ledger, 1, 1000));
        approve(upload(target(january, otherLedger), otherLedger, 1, 1000));
        close(january);
        return approved;
    }

    private void assertBlocked(ThrowingCallable call, String issueType, String... messageParts) {
        assertThatThrownBy(call).isInstanceOfSatisfying(BusinessException.class, e -> {
            assertThat(e.getErrorCode()).isEqualTo(ErrorCode.UPLOAD_BLOCKED);
            assertThat(e.getDetails()).singleElement().isInstanceOfSatisfying(ErrorDetail.UploadBlock.class, d -> {
                assertThat(d.issueType()).isEqualTo(issueType);
                assertThat(d.sheet()).isEqualTo(ANSWER_SHEET);
                assertThat(d.message()).contains(messageParts);
            });
        });
    }

    private static void assertConflict(ThrowingCallable call, String messagePart) {
        assertThatThrownBy(call).isInstanceOfSatisfying(BusinessException.class, e -> {
            assertThat(e.getErrorCode()).isEqualTo(ErrorCode.CONFLICT);
            assertThat(e.getMessage()).contains(messagePart);
        });
    }

    private UploadResponse upload(Long cycleTargetId, long ledgerId, Integer headerMonth, int amount) {
        return upload(cycleTargetId, ledgerId, headerMonth, amount, null);
    }

    /** headerMonth가 null이면 답안지 머리글을 쓰지 않는다. throughMonth는 제출 때 지정하는 해당월. */
    private UploadResponse upload(Long cycleTargetId, long ledgerId, Integer headerMonth, int amount,
            Integer throughMonth) {
        return upload(cycleTargetId, ledgerId, headerMonth, amount, throughMonth, YY);
    }

    /** yy는 블록 머리글의 연도("'99"). 답안지 머리글도 같은 해로 쓴다. */
    private UploadResponse upload(Long cycleTargetId, long ledgerId, Integer headerMonth, int amount,
            Integer throughMonth, String yy) {
        int year = 2000 + Integer.parseInt(yy.substring(1));
        TestWorkbook workbook = TestWorkbook.withCodeSheets();
        if (headerMonth != null) {
            workbook.answerBoundary(YearMonth.of(year, headerMonth));
        }
        byte[] bytes = workbook
                .block(TestWorkbook.OPEX, 4, 5, "Q", yy + "년 계획", "연간 계획")
                .block(TestWorkbook.OPEX, 4, 5, "AS", yy + "년 실적", "연간 추정").opexLabels()
                .set(TestWorkbook.OPEX, "AA6", 900)
                .set(TestWorkbook.OPEX, "F6", "T01").set(TestWorkbook.OPEX, "J6", "B100")
                .set(TestWorkbook.OPEX, "AT6", amount)
                .block(TestWorkbook.SALES, 3, 4, "H", yy + "년 실적", "연간 추정")
                .set(TestWorkbook.SALES, "A5", "사업부가").set(TestWorkbook.SALES, "B5", "제품매출")
                .set(TestWorkbook.SALES, "I5", 500)
                .bytes();
        return uploadService.upload(uploader, new UploadCommand("it-guardrail.xlsx", write(uploads, bytes), ledgerId,
                template, "", throughMonth, cycleTargetId));
    }

    private ReviewDecisionResponse approve(UploadResponse upload) {
        long version = upload.version().documentVersionId();
        return reviewDecisionService.approve(version, upload.parseRun().parseRunId(), rowVersion(version), planner);
    }

    private void revoke(ReviewDecisionResponse approved) {
        long version = approved.version().documentVersionId();
        reviewDecisionService.revoke(version, approved.event().reviewEventId(), "1월 정정", rowVersion(version), planner);
    }

    private int rowVersion(long documentVersionId) {
        documentVersionRepository.flush();
        return documentVersionRepository.findById(documentVersionId).orElseThrow().getRowVersion();
    }

    private void close(long cycleId) {
        cycleCloseService.close(planner, cycleId, new CycleCloseRequest(cycleRowVersion(cycleId), "마감"));
    }

    private void reopen(long cycleId) {
        cycleCloseService.reopen(planner, cycleId, new CycleCloseRequest(cycleRowVersion(cycleId), "재개"));
    }

    private int cycleRowVersion(long cycleId) {
        return jdbc.queryForObject("select collection_cycle_row_version from collection_cycles where collection_cycle_id = ?",
                Integer.class, cycleId);
    }

    private String status(long cycleId) {
        return jdbc.queryForObject("select collection_cycle_status from collection_cycles where collection_cycle_id = ?",
                String.class, cycleId);
    }

    private Long cycleId(int month) {
        List<Long> ids = jdbc.queryForList("""
                select collection_cycle_id from collection_cycles
                where collection_cycle_planning_year = ? and collection_cycle_collection_month = ?
                """, Long.class, YEAR, LocalDate.of(YEAR, month, 1));
        return ids.isEmpty() ? null : ids.getFirst();
    }

    private long latestPolicy() {
        return jdbc.queryForObject("select gap_policy_id from gap_policies order by gap_policy_revision_no desc limit 1",
                Long.class);
    }

    private long versionsOf(long cycleTargetId) {
        return jdbc.queryForObject("select count(*) from document_versions where cycle_target_id = ?", Long.class,
                cycleTargetId);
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

    private long cycle(int month) {
        return cycle(month, "OPEN");
    }

    private long newerPolicy() {
        return jdbc.queryForObject("""
                insert into gap_policies (gap_policy_revision_no, gap_policy_rate_threshold, gap_policy_threshold_operator,
                    gap_policy_exception_rules, gap_policy_ping_rules, app_user_id)
                select max(gap_policy_revision_no) + 1, 0.05, 'OR', '{}'::jsonb, '{}'::jsonb, ?
                from gap_policies returning gap_policy_id
                """, Long.class, planner);
    }

    private long policyOf(long cycleId) {
        return jdbc.queryForObject("select gap_policy_id from collection_cycles where collection_cycle_id = ?",
                Long.class, cycleId);
    }

    private long cycle(int month, String status) {
        return jdbc.queryForObject("""
                insert into collection_cycles (collection_cycle_planning_year, collection_cycle_collection_month,
                    gap_policy_id, collection_cycle_status)
                values (?, ?, ?, ?) returning collection_cycle_id
                """, Long.class, YEAR, LocalDate.of(YEAR, month, 1), policy, status);
    }

    /** 이미 있으면 그 제출 대상을 돌려준다(마감 때 자동으로 만든 대상 포함). */
    private long target(long cycleId, long ledgerId) {
        List<Long> existing = jdbc.queryForList(
                "select cycle_target_id from cycle_targets where collection_cycle_id = ? and ledger_id = ?", Long.class,
                cycleId, ledgerId);
        return existing.isEmpty() ? jdbc.queryForObject("""
                insert into cycle_targets (collection_cycle_id, ledger_id) values (?, ?) returning cycle_target_id
                """, Long.class, cycleId, ledgerId) : existing.getFirst();
    }

    private long target(long cycleId) {
        return target(cycleId, ledger);
    }

    private static String attachment1Layout() {
        try (InputStream in = CycleGuardrailIntegrationTest.class.getClassLoader()
                .getResourceAsStream("template-layouts/attachment1.json")) {
            return new String(in.readAllBytes(), StandardCharsets.UTF_8);
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }
}
