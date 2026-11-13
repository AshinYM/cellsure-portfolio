package com.g1_3.cellsure.domain.version.repository;

import java.util.Optional;

import jakarta.persistence.LockModeType;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.JpaSpecificationExecutor;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import com.g1_3.cellsure.domain.version.entity.Ledger;

public interface LedgerRepository extends JpaRepository<Ledger, Long>, JpaSpecificationExecutor<Ledger> {

    /**
     * 업로드·승인·반려·철회는 같은 원장 행을 잠근 트랜잭션에서 처리한다(API 명세 1.4, ERD 9장).
     * 같은 원장의 동시 요청이 온 순서대로 반영된다.
     */
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select l from Ledger l where l.id = :id")
    Optional<Ledger> findByIdForUpdate(@Param("id") Long id);

    /**
     * 원장 양식의 업무 범위. FULL_REVIEW(첨부1)만 상태·사건을 만들고 PARSE_ONLY(첨부2·3)는 적재까지다.
     * templates 엔티티는 양식 domain 소관이라 컬럼 하나만 읽는다.
     */
    @Query(value = "select t.template_workflow_scope from templates t join ledgers l on l.template_id = t.template_id"
            + " where l.ledger_id = :ledgerId", nativeQuery = true)
    String findTemplateWorkflowScope(@Param("ledgerId") Long ledgerId);
}
