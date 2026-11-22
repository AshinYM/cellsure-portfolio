// [CELL-154 임시] MyBatis 전환 전 구현 사본. 동치 비교 테스트에만 쓰고 PR 전에 지운다.
package com.g1_3.cellsure.legacy;

import java.time.OffsetDateTime;
import java.util.List;

import org.springframework.jdbc.core.simple.JdbcClient;
import com.g1_3.cellsure.domain.notification.repository.*;

/** Ping 판단에 필요한 갭·소명·회차를 읽기만 한다. */
public class LegacyPingQueryRepository {

    private final JdbcClient jdbcClient;

    public LegacyPingQueryRepository(JdbcClient jdbcClient) {
        this.jdbcClient = jdbcClient;
    }

    /** 이 버전의 갭 비교에 기준을 넘은 셀이 있는지 */
    public boolean hasExceedingGap(Long documentVersionId) {
        return jdbcClient.sql("""
                select exists (
                    select 1 from gap_cells g
                    join gap_comparisons m on m.gap_comparison_id = g.gap_comparison_id
                    join parse_runs p on p.parse_run_id = m.current_parse_run_id
                    where p.document_version_id = :documentVersionId and g.gap_cell_exceeds_threshold)
                """)
                .param("documentVersionId", documentVersionId)
                .query(Boolean.class)
                .single();
    }

    /**
     * 리마인드 후보: Ping을 받았고 아직 검토 대기이며 소명을 제출하지 않은 첨부1 버전.
     * 소명 제출은 개정의 제출 시각으로 본다(검토 요청 API-RS-04 전에는 늘 미제출이다).
     */
    public List<ReminderCandidate> findReminderCandidates() {
        return jdbcClient.sql("""
                select v.document_version_id, l.ledger_id, l.organization_id, c.collection_cycle_due_at,
                       p.gap_policy_ping_rules::text as ping_rules,
                       (select min(n.notification_scheduled_at) from notifications n
                        where n.document_version_id = v.document_version_id and n.notification_kind = 'PING')
                           as first_ping_at
                from document_versions v
                join ledgers l on l.ledger_id = v.ledger_id
                join cycle_targets t on t.cycle_target_id = v.cycle_target_id
                join collection_cycles c on c.collection_cycle_id = t.collection_cycle_id
                join gap_policies p on p.gap_policy_id = c.gap_policy_id
                where v.document_version_workflow_status = 'PENDING_REVIEW'
                  and c.collection_cycle_status = 'OPEN'
                  and exists (select 1 from notifications n
                              where n.document_version_id = v.document_version_id
                                and n.notification_kind = 'PING')
                  and not exists (select 1 from gap_reasons r
                                  join reason_revisions rv on rv.gap_reason_id = r.gap_reason_id
                                  where r.document_version_id = v.document_version_id
                                    and rv.reason_revision_submitted_at is not null)
                order by v.document_version_id
                """)
                .query((rs, rowNum) -> new ReminderCandidate(
                        rs.getLong("document_version_id"),
                        rs.getLong("ledger_id"),
                        rs.getLong("organization_id"),
                        rs.getObject("first_ping_at", OffsetDateTime.class),
                        rs.getObject("collection_cycle_due_at", OffsetDateTime.class),
                        rs.getString("ping_rules")))
                .list();
    }

    /** 회차에 속한 원장들의 조직 */
    public List<Long> findCycleOrganizationIds(Long collectionCycleId) {
        return jdbcClient.sql("""
                select distinct l.organization_id from cycle_targets t
                join ledgers l on l.ledger_id = t.ledger_id
                where t.collection_cycle_id = :collectionCycleId
                order by l.organization_id
                """)
                .param("collectionCycleId", collectionCycleId)
                .query(Long.class)
                .list();
    }

    public record ReminderCandidate(Long documentVersionId, Long ledgerId, Long organizationId,
            OffsetDateTime firstPingAt, OffsetDateTime dueAt, String pingRules) {
    }
}
