package com.g1_3.cellsure.global;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.time.LocalDate;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;

/**
 * V4(PingPong 계약, 11/27 PM): 회차 상태 고정·마감 기록, Agent 실행 요청 대기열, 사용자·제안 단위 알림.
 * 제약이 실제로 걸리는지 DB에 직접 넣어 본다. 시험마다 롤백.
 */
@SpringBootTest
@Transactional
class PingPongSchemaIntegrationTest {

    @Autowired
    JdbcTemplate jdbc;

    long user;
    long policy;

    @BeforeEach
    void setUp() {
        user = jdbc.queryForObject("""
                insert into app_users (app_user_oauth_subject, app_user_email, app_user_display_name, app_user_role)
                values ('sub-v4', 'v4@example.com', 'v4', 'PLANNER') returning app_user_id
                """, Long.class);
        policy = jdbc.queryForObject("""
                insert into gap_policies (gap_policy_revision_no, gap_policy_threshold_operator,
                    gap_policy_exception_rules, gap_policy_ping_rules, app_user_id)
                values (990400, 'OR', '{}', '{}', ?) returning gap_policy_id
                """, Long.class, user);
    }

    @Test
    void 회차_상태는_OPEN과_CLOSED만_받는다() {
        assertThatThrownBy(() -> cycle("DRAFT", false)).isInstanceOf(DataIntegrityViolationException.class);
    }

    @Test
    void 마감된_회차에는_마감_시각이_있어야_하고_열린_회차에는_없어야_한다() {
        assertThat(cycle("CLOSED", true)).isPositive();
        assertThatThrownBy(() -> cycle("CLOSED", false)).isInstanceOf(DataIntegrityViolationException.class);
    }

    @Test
    void 열린_회차에_마감_시각이_있으면_거부한다() {
        assertThatThrownBy(() -> cycle("OPEN", true)).isInstanceOf(DataIntegrityViolationException.class);
    }

    @Test
    void 실행_요청은_PENDING으로_시작하고_시도_0회다() {
        long run = jdbc.queryForObject("""
                insert into agent_runs (agent_run_kind, requester_app_user_id, agent_run_message)
                values ('ASK', ?, '이번 달 갭 요약') returning agent_run_id
                """, Long.class, user);

        assertThat(jdbc.queryForMap("""
                select agent_run_status, agent_run_attempt_count, agent_run_proposal_ids::text as ids, agent_run_row_version
                from agent_runs where agent_run_id = ?
                """, run))
                .containsEntry("agent_run_status", "PENDING").containsEntry("agent_run_attempt_count", 0)
                .containsEntry("ids", "{}").containsEntry("agent_run_row_version", 1);
    }

    @Test
    void 실행_요청_본문은_2000자까지다() {
        assertThatThrownBy(() -> jdbc.update("""
                insert into agent_runs (agent_run_kind, requester_app_user_id, agent_run_message) values ('ASK', ?, ?)
                """, user, "가".repeat(2001))).isInstanceOf(DataIntegrityViolationException.class);
    }

    @Test
    void 알림은_조직_담당자_없이_수신_사용자만으로도_남길_수_있다() {
        int inserted = jdbc.update("""
                insert into notifications (recipient_app_user_id, notification_kind, notification_idempotency_key,
                    notification_status, notification_scheduled_at)
                values (?, 'AGENT_PROPOSAL', 'v4-test:1', 'PENDING', now())
                """, user);

        assertThat(inserted).isOne();
    }

    @Test
    void 알림에_받는_사람이_하나도_없으면_거부한다() {
        assertThatThrownBy(() -> jdbc.update("""
                insert into notifications (notification_kind, notification_idempotency_key, notification_status,
                    notification_scheduled_at)
                values ('AGENT_PROPOSAL', 'v4-test:2', 'PENDING', now())
                """)).isInstanceOf(DataIntegrityViolationException.class);
    }

    private long cycle(String status, boolean closedAt) {
        return jdbc.queryForObject("""
                insert into collection_cycles (collection_cycle_planning_year, collection_cycle_collection_month,
                    gap_policy_id, collection_cycle_status, collection_cycle_closed_at)
                values (2099, ?, ?, ?, case when ? then now() end) returning collection_cycle_id
                """, Long.class, LocalDate.of(2099, 11, 1), policy, status, closedAt);
    }
}
