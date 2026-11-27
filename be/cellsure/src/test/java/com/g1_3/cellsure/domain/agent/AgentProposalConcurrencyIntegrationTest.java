package com.g1_3.cellsure.domain.agent;

import static org.assertj.core.api.Assertions.assertThat;

import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.Callable;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;

import com.g1_3.cellsure.domain.agent.dto.AgentProposalRequests;
import com.g1_3.cellsure.domain.agent.service.AgentProposalService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * PingPong 계약 A: 정·부 두 사람이 같은 제안을 같은 row_version으로 동시에 확정하면 한 명만 성공하고 다른 한 명은 409다.
 * 제안 행 잠금(FOR UPDATE)과 row_version으로 막는다. 두 요청이 각자 커밋해야 진짜 동시 상황이라 시험 트랜잭션으로 감싸지 않는다.
 */
@SpringBootTest
class AgentProposalConcurrencyIntegrationTest {

    static final String KEY = "IT-AP-CONCURRENT";
    static final int TIMEOUT_SECONDS = 30;

    @Autowired JdbcTemplate jdbc;
    @Autowired AgentProposalService service;

    long planner;
    long otherPlanner;
    long cycle;
    long proposal;

    @BeforeEach
    void setUp() {
        cleanUp();
        planner = user(KEY + "-1");
        otherPlanner = user(KEY + "-2");
        long policy = jdbc.queryForObject("""
                insert into gap_policies (gap_policy_revision_no, gap_policy_threshold_operator,
                    gap_policy_exception_rules, gap_policy_ping_rules, app_user_id)
                values (990700, 'OR', '{}', '{}', ?) returning gap_policy_id
                """, Long.class, planner);
        cycle = jdbc.queryForObject("""
                insert into collection_cycles (collection_cycle_planning_year, collection_cycle_collection_month,
                    gap_policy_id, collection_cycle_status)
                values (2098, ?, ?, 'OPEN') returning collection_cycle_id
                """, Long.class, LocalDate.of(2098, 7, 1), policy);
        proposal = jdbc.queryForObject("""
                insert into agent_proposals (agent_proposal_kind, owner_app_user_id, agent_proposal_proposed_by,
                    agent_proposal_summary, collection_cycle_id, agent_proposal_payload)
                values ('AGGREGATE_DECISION', ?, 'ax-mcp/agent', '보류', ?,
                    jsonb_build_object('collection_cycle_id', ?, 'decision', 'HOLD', 'content', '보류'))
                returning agent_proposal_id
                """, Long.class, planner, cycle, cycle);
    }

    @AfterEach
    void cleanUp() {
        String users = "select app_user_id from app_users where app_user_oauth_subject like ?";
        jdbc.update("delete from audit_events where app_user_id in (" + users + ")", KEY + "%");
        jdbc.update("delete from notifications where recipient_app_user_id in (" + users + ")", KEY + "%");
        jdbc.update("delete from agent_proposals where owner_app_user_id in (" + users + ")", KEY + "%");
        jdbc.update("delete from collection_cycles where gap_policy_id in (select gap_policy_id from gap_policies"
                + " where app_user_id in (" + users + "))", KEY + "%");
        jdbc.update("delete from gap_policies where app_user_id in (" + users + ")", KEY + "%");
        jdbc.update("delete from app_users where app_user_oauth_subject like ?", KEY + "%");
    }

    @Test
    void 두_사람이_같은_row_version으로_동시에_확정하면_한_명만_성공하고_다른_한_명은_409다() throws Exception {
        AgentProposalRequests.Confirm sameVersion = new AgentProposalRequests.Confirm(null, 1);

        List<Throwable> errors = runTogether(
                () -> service.confirm(planner, proposal, sameVersion),
                () -> service.confirm(otherPlanner, proposal, sameVersion));

        assertThat(errors).filteredOn(e -> e == null).hasSize(1);
        assertThat(errors).filteredOn(e -> e != null).singleElement()
                .isInstanceOfSatisfying(BusinessException.class,
                        e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.CONFLICT));
        assertThat(jdbc.queryForObject("select agent_proposal_status from agent_proposals where agent_proposal_id = ?",
                String.class, proposal)).isEqualTo("CONFIRMED");
    }

    /** 두 작업을 같은 순간에 출발시켜 끝날 때까지 기다린다. 성공하면 null, 실패하면 예외. */
    private static List<Throwable> runTogether(Callable<?> first, Callable<?> second) throws Exception {
        ExecutorService pool = Executors.newFixedThreadPool(2);
        try {
            CountDownLatch start = new CountDownLatch(1);
            List<Future<Throwable>> futures = new ArrayList<>();
            for (Callable<?> task : List.of(first, second)) {
                futures.add(pool.submit(() -> {
                    start.await();
                    try {
                        task.call();
                        return null;
                    } catch (Exception e) {
                        return e;
                    }
                }));
            }
            start.countDown();
            List<Throwable> errors = new ArrayList<>();
            for (Future<Throwable> future : futures) {
                errors.add(future.get(TIMEOUT_SECONDS, TimeUnit.SECONDS));
            }
            return errors;
        } finally {
            pool.shutdownNow();
        }
    }

    private long user(String subject) {
        return jdbc.queryForObject("""
                insert into app_users (app_user_oauth_subject, app_user_email, app_user_display_name, app_user_role)
                values (?, ?, ?, 'PLANNER') returning app_user_id
                """, Long.class, subject, subject + "@example.com", subject);
    }
}
