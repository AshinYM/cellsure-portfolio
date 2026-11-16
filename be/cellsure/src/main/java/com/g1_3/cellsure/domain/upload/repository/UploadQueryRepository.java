package com.g1_3.cellsure.domain.upload.repository;

import java.util.Optional;

import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;

/** 업로드에 필요한 양식 개정·회차 제출 대상 조회. 두 테이블의 엔티티는 각 담당 작업 소관이다. */
@Repository
public class UploadQueryRepository {

    static final String CONFIRMED = "CONFIRMED";

    private final JdbcClient jdbcClient;

    public UploadQueryRepository(JdbcClient jdbcClient) {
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

    public Optional<Long> findCycleTargetLedgerId(Long cycleTargetId) {
        return jdbcClient.sql("select ledger_id from cycle_targets where cycle_target_id = :id")
                .param("id", cycleTargetId)
                .query(Long.class)
                .optional();
    }
}
