package com.g1_3.cellsure.domain.agent;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.ArrayList;
import java.util.List;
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

import com.g1_3.cellsure.domain.agent.dto.AgentRunResponse.QueueItem;
import com.g1_3.cellsure.domain.agent.service.AgentRunService;

/**
 * PingPong 계약 C(API-AX-10): 실행기 두 대가 동시에 큐를 불러도 같은 실행을 두 번 가져가지 않는다(FOR UPDATE SKIP LOCKED).
 * 두 호출이 각자 커밋해야 진짜 동시 상황이라 시험 트랜잭션으로 감싸지 않고, 만든 행은 끝나면 지운다.
 */
@SpringBootTest
class AgentRunQueueConcurrencyIntegrationTest {

    static final String KEY = "IT-RUN-CONCURRENT";
    static final int RUNS = 6;
    static final int TIMEOUT_SECONDS = 30;

    @Autowired JdbcTemplate jdbc;
    @Autowired AgentRunService service;

    List<Long> created;

    @BeforeEach
    void setUp() {
        cleanUp();
        long requester = jdbc.queryForObject("""
                insert into app_users (app_user_oauth_subject, app_user_email, app_user_display_name, app_user_role)
                values (?, 'it-run-concurrent@example.com', 'IT', 'PLANNER') returning app_user_id
                """, Long.class, KEY);
        created = new ArrayList<>();
        for (int i = 0; i < RUNS; i++) {
            created.add(jdbc.queryForObject("""
                    insert into agent_runs (agent_run_kind, requester_app_user_id, agent_run_message)
                    values ('ASK', ?, '질문') returning agent_run_id
                    """, Long.class, requester));
        }
    }

    @AfterEach
    void cleanUp() {
        String users = "select app_user_id from app_users where app_user_oauth_subject = ?";
        jdbc.update("delete from agent_runs where requester_app_user_id in (" + users + ")", KEY);
        jdbc.update("delete from app_users where app_user_oauth_subject = ?", KEY);
    }

    @Test
    void 두_실행기가_동시에_큐를_불러도_같은_실행을_두_번_가져가지_않는다() throws Exception {
        ExecutorService pool = Executors.newFixedThreadPool(2);
        List<Long> taken = new ArrayList<>();
        try {
            CountDownLatch start = new CountDownLatch(1);
            List<Future<List<QueueItem>>> futures = new ArrayList<>();
            for (int i = 0; i < 2; i++) {
                futures.add(pool.submit(() -> {
                    start.await();
                    return service.queue(RUNS);
                }));
            }
            start.countDown();
            for (Future<List<QueueItem>> future : futures) {
                future.get(TIMEOUT_SECONDS, TimeUnit.SECONDS).stream().map(QueueItem::agentRunId)
                        .filter(created::contains).forEach(taken::add);
            }
        } finally {
            pool.shutdownNow();
        }

        assertThat(taken).doesNotHaveDuplicates().containsExactlyInAnyOrderElementsOf(created);
    }
}
