package com.g1_3.cellsure.domain.notification;

import static org.assertj.core.api.Assertions.assertThat;

import java.time.LocalDate;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.notification.repository.PingQueryRepository;
import com.g1_3.cellsure.domain.notification.repository.PingQueryRepository.ReminderCandidate;

/**
 * CELL-204: 리마인드 일수는 회차에 묶인 정책이 아니라 최신 정책에서 읽는다(설정 화면에서 저장하면 바로 적용).
 * 개발 시드와 섞이지 않게 계획 연도를 2099로 둔다. 실제 DB에 넣고 롤백한다.
 */
@SpringBootTest
@Transactional
class ReminderCandidateIntegrationTest {

    static final int YEAR = 2099;

    @Autowired
    JdbcTemplate jdbc;

    @Autowired
    PingQueryRepository pingQueryRepository;

    @Test
    void 회차에_묶인_정책이_아니라_최신_정책의_리마인드_일수를_읽는다() {
        long planner = user("PLANNER");
        long cyclePolicy = policy(planner, "{}");
        long version = pingedVersion(planner, cyclePolicy);
        policy(planner, "{\"remind_after_days\": 3}");

        assertThat(pingQueryRepository.findReminderCandidates())
                .filteredOn(c -> c.documentVersionId() == version)
                .singleElement()
                .extracting(ReminderCandidate::pingRules).asString()
                .contains("\"remind_after_days\": 3");
    }

    private long user(String role) {
        String key = "it-reminder-" + role + "-" + System.nanoTime();
        return jdbc.queryForObject("""
                insert into app_users (app_user_oauth_subject, app_user_email, app_user_display_name, app_user_role)
                values (?, ?, ?, ?) returning app_user_id
                """, Long.class, key, key + "@example.com", key, role);
    }

    private long policy(long planner, String pingRules) {
        return jdbc.queryForObject("""
                insert into gap_policies (gap_policy_revision_no, gap_policy_threshold_operator,
                    gap_policy_exception_rules, gap_policy_ping_rules, app_user_id)
                select coalesce(max(gap_policy_revision_no), 0) + 1, 'OR', '{}'::jsonb, ?::jsonb, ?
                from gap_policies returning gap_policy_id
                """, Long.class, pingRules, planner);
    }

    /** 열린 회차의 제출 대상 버전 하나를 검토 대기로 두고 Ping을 남긴다. */
    private long pingedVersion(long planner, long policy) {
        long cycle = jdbc.queryForObject("""
                insert into collection_cycles (collection_cycle_planning_year, collection_cycle_collection_month,
                    gap_policy_id, collection_cycle_status)
                values (?, ?, ?, 'OPEN') returning collection_cycle_id
                """, Long.class, YEAR, LocalDate.of(YEAR, 9, 1), policy);
        long organization = jdbc.queryForObject("""
                insert into organizations (organization_key, organization_kind, organization_name)
                values ('IT-REMIND-ORG', 'TEAM', 'IT-REMIND-ORG') returning organization_id
                """, Long.class);
        long template = jdbc.queryForObject("""
                insert into templates (template_key, template_name, template_subject_kind, template_workflow_scope)
                values ('IT-REMIND', 'IT-REMIND', 'TEAM', 'FULL_REVIEW') returning template_id
                """, Long.class);
        long ledger = jdbc.queryForObject("""
                insert into ledgers (organization_id, template_id, ledger_planning_year, ledger_name)
                values (?, ?, ?, 'IT-REMIND') returning ledger_id
                """, Long.class, organization, template, YEAR);
        long target = jdbc.queryForObject("""
                insert into cycle_targets (collection_cycle_id, ledger_id) values (?, ?) returning cycle_target_id
                """, Long.class, cycle, ledger);
        long file = jdbc.queryForObject("""
                insert into file_assets (file_asset_storage_key, file_asset_original_name, file_asset_file_format,
                    file_asset_sha256, file_asset_size_bytes, file_asset_data_origin, app_user_id)
                values ('it/remind.xlsx', 'remind.xlsx', 'XLSX', 'sha', 1, 'SYNTHETIC', ?) returning file_asset_id
                """, Long.class, planner);
        long version = jdbc.queryForObject("""
                insert into document_versions (ledger_id, file_asset_id, cycle_target_id, document_version_version_no,
                    document_version_upload_comment, document_version_workflow_status, app_user_id)
                values (?, ?, ?, 1, '', 'PENDING_REVIEW', ?) returning document_version_id
                """, Long.class, ledger, file, target, planner);
        long member = jdbc.queryForObject("""
                insert into organization_members (organization_id, app_user_id, organization_member_responsibility)
                values (?, ?, 'PRIMARY') returning organization_member_id
                """, Long.class, organization, user("ORG_MEMBER"));
        jdbc.update("""
                insert into notifications (document_version_id, organization_member_id, notification_kind,
                    notification_idempotency_key, notification_status, notification_scheduled_at)
                values (?, ?, 'PING', ?, 'PENDING', now())
                """, version, member, "it-remind-" + version);
        return version;
    }
}
