package com.g1_3.cellsure.domain.version.repository;

import java.util.Collection;
import java.util.List;
import java.util.Optional;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.entity.WorkflowStatus;

public interface DocumentVersionRepository extends JpaRepository<DocumentVersion, Long> {

    Optional<DocumentVersion> findTopByLedgerIdOrderByVersionNoDesc(Long ledgerId);

    List<DocumentVersion> findByLedgerIdOrderByVersionNoAsc(Long ledgerId);

    /** 회차 제출 대상에 귀속된 버전(API-SY-02) */
    List<DocumentVersion> findByCycleTargetIdInOrderByVersionNoAsc(Collection<Long> cycleTargetIds);

    /** 같은 제출 대상에 이 버전보다 새 버전이 있는지(최신 반려본 판단, CELL-177) */
    boolean existsByCycleTargetIdAndVersionNoGreaterThan(Long cycleTargetId, int versionNo);

    List<DocumentVersion> findByLedgerIdAndWorkflowStatus(Long ledgerId, WorkflowStatus workflowStatus);

    boolean existsByCycleTargetIdAndWorkflowStatus(Long cycleTargetId, WorkflowStatus workflowStatus);

    /** 원장 잠금 전에 엔티티를 영속성 컨텍스트에 올리지 않으려고 원장 ID만 읽는다. */
    @Query("select v.ledgerId from DocumentVersion v where v.id = :id")
    Optional<Long> findLedgerIdById(@Param("id") Long id);

    /** 승인할 수치 실행이 이 버전의 것인지 확인한다. parse_runs 엔티티는 파싱 domain 소관이다. */
    @Query(value = "select exists(select 1 from parse_runs where parse_run_id = :parseRunId"
            + " and document_version_id = :documentVersionId)", nativeQuery = true)
    boolean existsParseRun(@Param("documentVersionId") Long documentVersionId,
            @Param("parseRunId") Long parseRunId);
}
