// [CELL-154 임시] MyBatis 전환 전 구현 사본. 동치 비교 테스트에만 쓰고 PR 전에 지운다.
package com.g1_3.cellsure.legacy;

import java.util.Optional;

import org.springframework.jdbc.core.simple.JdbcClient;
import com.g1_3.cellsure.domain.upload.repository.*;

/** 업로드에 필요한 양식 개정·회차 제출 대상 조회. 두 테이블의 엔티티는 각 담당 작업 소관이다. */
public class LegacyUploadQueryRepository {

    static final String CONFIRMED = "CONFIRMED";

    private final JdbcClient jdbcClient;

    public LegacyUploadQueryRepository(JdbcClient jdbcClient) {
        this.jdbcClient = jdbcClient;
    }

    /** 확인을 마친 양식 설정 중 가장 최근 개정. 확인 전(DRAFT) 규칙으로는 업무 버전을 만들지 않는다. */
    public Optional<Long> findLatestConfirmedTemplateRevisionId(Long templateId) {
        return jdbcClient.sql("""
                select template_revision_id from template_revisions
                where template_id = :templateId and template_revision_status = :status
                order by template_revision_revision_no desc limit 1
                """)
                .param("templateId", templateId)
                .param("status", CONFIRMED)
                .query(Long.class)
                .optional();
    }

    /** 회차 귀속 검사에 쓰는 원장 정보. 계획 기준선은 원장의 첫 승인으로 정해진다(Ledger.fixPlanApprovalIfAbsent). */
    public record LedgerAttribution(Long templateId, int planningYear, boolean planApproved, String workflowScope) {
    }

    /** 제출 대상이 속한 원장과 회차의 계획 연도. */
    public record TargetAttribution(Long ledgerId, int planningYear) {
    }

    public Optional<LedgerAttribution> findLedgerAttribution(Long ledgerId) {
        return jdbcClient.sql("""
                select l.template_id, l.ledger_planning_year, l.plan_review_event_id is not null as plan_approved,
                       t.template_workflow_scope
                from ledgers l join templates t on t.template_id = l.template_id
                where l.ledger_id = :id
                """)
                .param("id", ledgerId)
                .query((rs, row) -> new LedgerAttribution(rs.getLong("template_id"), rs.getInt("ledger_planning_year"),
                        rs.getBoolean("plan_approved"), rs.getString("template_workflow_scope")))
                .optional();
    }

    public Optional<TargetAttribution> findTargetAttribution(Long cycleTargetId) {
        return jdbcClient.sql("""
                select t.ledger_id, c.collection_cycle_planning_year
                from cycle_targets t join collection_cycles c on c.collection_cycle_id = t.collection_cycle_id
                where t.cycle_target_id = :id
                """)
                .param("id", cycleTargetId)
                .query((rs, row) -> new TargetAttribution(rs.getLong("ledger_id"),
                        rs.getInt("collection_cycle_planning_year")))
                .optional();
    }
}
