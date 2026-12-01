package com.g1_3.cellsure.domain.notification;

import static org.assertj.core.api.Assertions.assertThat;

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
import org.springframework.transaction.support.TransactionTemplate;

import com.g1_3.cellsure.domain.notification.dto.NotificationDeliveryResponse;
import com.g1_3.cellsure.domain.notification.service.NotificationRelayService;

/**
 * CELL-205: 중계기 두 개가 동시에 가져가도 서로 다른 알림을 받는다(FOR UPDATE SKIP LOCKED).
 * 두 트랜잭션이 실제로 겹쳐야 해서 롤백 시험이 아니다. 만든 행은 끝날 때 지운다.
 * 개발 DB의 다른 대기 알림을 건드리지 않게, 시험 알림의 예정 시각을 2000년으로 두어 가장 먼저 잡히게 하고
 * limit을 시험 알림 수 이하로 준다.
 */
@SpringBootTest
class NotificationRelayConcurrencyTest {

    @Autowired
    NotificationRelayService service;

    @Autowired
    TransactionTemplate tx;

    @Autowired
    JdbcTemplate jdbc;

    long user;
    long organization;
    long template;
    long ledger;
    long file;
    long version;
    long member;

    @BeforeEach
    void setUp() {
        user = jdbc.queryForObject("""
                insert into app_users (app_user_oauth_subject, app_user_email, app_user_display_name, app_user_role)
                values ('sub-nr-concurrency', 'sub-nr-concurrency@example.com', '동시성', 'ORG_MEMBER')
                returning app_user_id
                """, Long.class);
        organization = jdbc.queryForObject("""
                insert into organizations (organization_key, organization_kind, organization_name)
                values ('IT-NR-CONCURRENCY', 'TEAM', '동시성조직') returning organization_id
                """, Long.class);
        template = jdbc.queryForObject("""
                insert into templates (template_key, template_name, template_subject_kind, template_workflow_scope)
                values ('IT-NR-CONCURRENCY', '첨부1', 'TEAM', 'FULL_REVIEW') returning template_id
                """, Long.class);
        ledger = jdbc.queryForObject("""
                insert into ledgers (organization_id, template_id, ledger_planning_year, ledger_name)
                values (?, ?, 2099, 'IT-NR-CONCURRENCY') returning ledger_id
                """, Long.class, organization, template);
        file = jdbc.queryForObject("""
                insert into file_assets (file_asset_storage_key, file_asset_original_name, file_asset_file_format,
                    file_asset_sha256, file_asset_size_bytes, file_asset_data_origin, app_user_id)
                values ('it/nr-concurrency.xlsx', 'nr.xlsx', 'XLSX', 'sha', 1, 'SYNTHETIC', ?) returning file_asset_id
                """, Long.class, user);
        version = jdbc.queryForObject("""
                insert into document_versions (ledger_id, file_asset_id, document_version_version_no,
                    document_version_upload_comment, app_user_id)
                values (?, ?, 1, '', ?) returning document_version_id
                """, Long.class, ledger, file, user);
        member = jdbc.queryForObject("""
                insert into organization_members (organization_id, app_user_id, organization_member_responsibility)
                values (?, ?, 'PRIMARY') returning organization_member_id
                """, Long.class, organization, user);
        for (int i = 0; i < 3; i++) {
            jdbc.update("""
                    insert into notifications (document_version_id, organization_member_id, notification_kind,
                        notification_idempotency_key, notification_status, notification_scheduled_at)
                    values (?, ?, 'PING', ?, 'PENDING', timestamptz '2000-01-01 00:00:00+00' + make_interval(secs => ?))
                    """, version, member, "it-nr-concurrency-" + i, i);
        }
    }

    @AfterEach
    void tearDown() {
        jdbc.update("""
                delete from audit_events where audit_event_target_type = 'NOTIFICATION' and audit_event_target_key in
                    (select notification_id::text from notifications where document_version_id = ?)
                """, version);
        jdbc.update("delete from notifications where document_version_id = ?", version);
        jdbc.update("delete from organization_members where organization_member_id = ?", member);
        jdbc.update("delete from document_versions where document_version_id = ?", version);
        jdbc.update("delete from file_assets where file_asset_id = ?", file);
        jdbc.update("delete from ledgers where ledger_id = ?", ledger);
        jdbc.update("delete from templates where template_id = ?", template);
        jdbc.update("delete from organizations where organization_id = ?", organization);
        jdbc.update("delete from app_users where app_user_id = ?", user);
    }

    @Test
    void 동시에_가져가면_잠긴_알림은_건너뛰고_서로_다른_알림을_받는다() throws Exception {
        CountDownLatch locked = new CountDownLatch(1);
        CountDownLatch release = new CountDownLatch(1);
        ExecutorService pool = Executors.newSingleThreadExecutor();
        try {
            // 첫 중계기: 가장 오래된 두 건을 잠그고 커밋하지 않은 채 기다린다
            Future<List<NotificationDeliveryResponse>> first = pool.submit(() -> tx.execute(s -> {
                List<NotificationDeliveryResponse> got = service.outbox("relay-a", 2);
                locked.countDown();
                await(release);
                return got;
            }));
            assertThat(locked.await(10, TimeUnit.SECONDS)).isTrue();

            // 두 번째 중계기: 잠긴 두 건을 기다리지 않고 건너뛰어 세 번째를 받는다
            List<NotificationDeliveryResponse> second = service.outbox("relay-b", 1);
            release.countDown();
            List<NotificationDeliveryResponse> firstGot = first.get(10, TimeUnit.SECONDS);

            List<Long> ids = jdbc.queryForList("""
                    select notification_id from notifications where document_version_id = ? order by notification_id
                    """, Long.class, version);
            assertThat(firstGot).extracting(NotificationDeliveryResponse::notificationId).containsExactly(ids.get(0), ids.get(1));
            assertThat(second).extracting(NotificationDeliveryResponse::notificationId).containsExactly(ids.get(2));
            assertThat(jdbc.queryForList("select notification_status from notifications where document_version_id = ?",
                    String.class, version)).containsOnly("SENDING");
        } finally {
            release.countDown();
            pool.shutdownNow();
        }
    }

    private static void await(CountDownLatch latch) {
        try {
            if (!latch.await(10, TimeUnit.SECONDS)) {
                throw new IllegalStateException("두 번째 중계기를 기다리다 시간이 지났습니다.");
            }
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            throw new IllegalStateException(e);
        }
    }
}
