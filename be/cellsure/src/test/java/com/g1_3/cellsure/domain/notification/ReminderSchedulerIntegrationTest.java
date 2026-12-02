package com.g1_3.cellsure.domain.notification;

import static com.g1_3.cellsure.domain.upload.UploadTestFiles.write;
import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;

import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.time.LocalDate;
import java.time.YearMonth;
import java.util.List;
import java.util.Map;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.runner.ApplicationContextRunner;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.notification.service.ReminderScheduler;
import com.g1_3.cellsure.domain.notification.service.PingService;
import com.g1_3.cellsure.domain.notification.service.ReminderService;
import com.g1_3.cellsure.domain.parse.TestWorkbook;
import com.g1_3.cellsure.domain.upload.dto.UploadCommand;
import com.g1_3.cellsure.domain.upload.dto.UploadResponse;
import com.g1_3.cellsure.domain.upload.service.UploadService;
import com.g1_3.cellsure.domain.version.service.ReviewDecisionService;

/**
 * CELL-214: 열린 회차에서 기준을 넘어 Ping을 받고도 소명하지 않은 버전은, 스케줄러가 실행되면 수신 설정을 켠 책임 정·부에게
 * PENDING 리마인드 알림이 생긴다. 업로드 → 갭 계산 → 자동 Ping → 리마인드까지 실제 서비스·DB로 잇고 시험마다 롤백한다.
 */
@SpringBootTest
@Transactional
class ReminderSchedulerIntegrationTest {

    static final int YEAR = 2099;

    @TempDir
    Path uploads;

    @Autowired JdbcTemplate jdbc;
    @Autowired UploadService uploadService;
    @Autowired ReviewDecisionService reviewDecisionService;
    @Autowired ReminderService reminderService;
    @Autowired PingService pingService;

    long planner;
    long uploader;
    long primary;
    long backup;
    long muted;
    long monthlyVersion;

    @BeforeEach
    void setUp() {
        planner = user("it-remind-planner", "PLANNER");
        uploader = user("it-remind-uploader", "PLANNER");
        long template = jdbc.queryForObject("""
                insert into templates (template_key, template_name, template_subject_kind, template_workflow_scope)
                values ('IT-REMIND-SCHED', '첨부1', 'TEAM', 'FULL_REVIEW') returning template_id
                """, Long.class);
        jdbc.update("""
                insert into template_revisions (template_id, template_revision_revision_no,
                    template_revision_mapping_rules, template_revision_status, template_revision_gap_error_rules,
                    created_by_app_user_id)
                values (?, 1, cast(? as jsonb), 'CONFIRMED', '{}'::jsonb, ?)
                """, template, attachment1Layout(), planner);
        // 리마인드 일수는 최신 정책에서 읽는다(CELL-204). 0일이라 Ping 직후에도 대상이다.
        long policy = jdbc.queryForObject("""
                insert into gap_policies (gap_policy_revision_no, gap_policy_rate_threshold, gap_policy_threshold_operator,
                    gap_policy_exception_rules, gap_policy_ping_rules, app_user_id)
                select coalesce(max(gap_policy_revision_no), 0) + 1, 0.05, 'OR', '{}'::jsonb,
                       '{"remind_after_days": 0}'::jsonb, ?
                from gap_policies returning gap_policy_id
                """, Long.class, planner);
        long organization = jdbc.queryForObject("""
                insert into organizations (organization_key, organization_kind, organization_name)
                values ('IT-REMIND-SCHED-ORG', 'TEAM', 'IT') returning organization_id
                """, Long.class);
        primary = member(organization, "it-remind-primary", "PRIMARY", true);
        backup = member(organization, "it-remind-backup", "BACKUP", true);
        muted = member(organization, "it-remind-muted", "BACKUP", false);
        long ledger = jdbc.queryForObject("""
                insert into ledgers (organization_id, template_id, ledger_planning_year, ledger_name)
                values (?, ?, ?, 'IT') returning ledger_id
                """, Long.class, organization, template, YEAR);
        long cycle = jdbc.queryForObject("""
                insert into collection_cycles (collection_cycle_planning_year, collection_cycle_collection_month,
                    gap_policy_id, collection_cycle_status)
                values (?, ?, ?, 'OPEN') returning collection_cycle_id
                """, Long.class, YEAR, LocalDate.of(YEAR, 9, 1), policy);
        long target = jdbc.queryForObject("""
                insert into cycle_targets (collection_cycle_id, ledger_id) values (?, ?) returning cycle_target_id
                """, Long.class, cycle, ledger);
        UploadResponse baseline = upload(ledger, template, null, 1000);
        reviewDecisionService.approve(baseline.version().documentVersionId(), baseline.parseRun().parseRunId(),
                baseline.version().documentVersionRowVersion(), planner);
        monthlyVersion = upload(ledger, template, target, 1500).version().documentVersionId();
    }

    @Test
    void 기준을_넘어_Ping을_받고_소명하지_않은_버전은_수신_설정을_켠_정_부에게_PENDING_리마인드가_생긴다() {
        assertThat(notifications("PING")).containsExactlyInAnyOrder(primary, backup);

        reminderService.remind();

        assertThat(notifications("REMINDER")).containsExactlyInAnyOrder(primary, backup);
        assertThat(jdbc.queryForList("""
                select distinct n.notification_status from notifications n
                where n.document_version_id = ? and n.notification_kind = 'REMINDER'
                """, String.class, monthlyVersion)).containsExactly("PENDING");
    }

    @Test
    void 경영기획이_직접_올린_파일도_수동_Ping은_자동_Ping과_같은_비교로_같은_알림을_돌려준다() {
        Long autoComparison = jdbc.queryForObject("""
                select distinct gap_comparison_id from notifications
                where document_version_id = ? and notification_kind = 'PING'
                """, Long.class, monthlyVersion);

        var requested = pingService.ping(monthlyVersion, uploader);

        assertThat(requested.createdCount()).isZero();
        assertThat(requested.notifications()).extracting(n -> n.getGapComparisonId()).containsOnly(autoComparison);
        assertThat(notifications("PING")).containsExactlyInAnyOrder(primary, backup);
    }

    @Test
    void 스케줄러가_한_번_돌면_같은_리마인드를_만들고_다시_돌아도_늘지_않는다() {
        ReminderScheduler scheduler = new ReminderScheduler(reminderService);

        scheduler.run();
        scheduler.run();

        assertThat(notifications("REMINDER")).containsExactlyInAnyOrder(primary, backup);
    }

    @Test
    void 리마인드_스케줄러는_설정을_켠_때만_등록된다() {
        ApplicationContextRunner runner = new ApplicationContextRunner().withBean(ReminderService.class,
                () -> mock(ReminderService.class)).withUserConfiguration(ReminderScheduler.class);

        runner.run(context -> assertThat(context).doesNotHaveBean(ReminderScheduler.class));
        runner.withPropertyValues("cellsure.reminder.enabled=true")
                .run(context -> assertThat(context).hasSingleBean(ReminderScheduler.class));
    }

    /** 이 버전에 해당 종류로 만들어진 알림의 수신 사용자 ID. */
    private List<Long> notifications(String kind) {
        return jdbc.queryForList("""
                select m.app_user_id from notifications n
                join organization_members m on m.organization_member_id = n.organization_member_id
                where n.document_version_id = ? and n.notification_kind = ?
                """, Long.class, monthlyVersion, kind);
    }

    private long member(long organization, String key, String responsibility, boolean receivePing) {
        long user = user(key, "ORG_MEMBER");
        jdbc.update("""
                insert into organization_members (organization_id, app_user_id, organization_member_responsibility,
                    organization_member_receive_ping)
                values (?, ?, ?, ?)
                """, organization, user, responsibility, receivePing);
        return user;
    }

    private long user(String key, String role) {
        return jdbc.queryForObject("""
                insert into app_users (app_user_oauth_subject, app_user_email, app_user_display_name, app_user_role)
                values (?, ?, ?, ?) returning app_user_id
                """, Long.class, key, key + "@example.com", key, role);
    }

    private UploadResponse upload(long ledger, long template, Long cycleTargetId, int amount) {
        byte[] workbook = TestWorkbook.withCodeSheets().answerBoundary(YearMonth.of(2026, 9))
                .block(TestWorkbook.OPEX, 4, 5, "Q", "'26년 계획", "연간 계획")
                .block(TestWorkbook.OPEX, 4, 5, "AS", "'26년 실적", "연간 추정").opexLabels()
                .set(TestWorkbook.OPEX, "F6", "T01").set(TestWorkbook.OPEX, "J6", "B100")
                // 첫 회신의 10월 추정을 연초에 확정한 10월 계획과 비교하여 Ping이 발생한다.
                .set(TestWorkbook.OPEX, "AA6", 1000)
                .set(TestWorkbook.OPEX, "BC6", amount)
                .block(TestWorkbook.SALES, 3, 4, "H", "'26년 실적", "연간 추정")
                .set(TestWorkbook.SALES, "A5", "사업부가").set(TestWorkbook.SALES, "B5", "제품매출")
                .set(TestWorkbook.SALES, "I5", 500)
                .bytes();
        return uploadService.upload(uploader, new UploadCommand("it-remind-sched.xlsx", write(uploads, workbook),
                ledger, template, "", null, cycleTargetId));
    }

    private static String attachment1Layout() {
        try (InputStream in = ReminderSchedulerIntegrationTest.class.getClassLoader()
                .getResourceAsStream("template-layouts/attachment1.json")) {
            return new String(in.readAllBytes(), StandardCharsets.UTF_8);
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }
}
