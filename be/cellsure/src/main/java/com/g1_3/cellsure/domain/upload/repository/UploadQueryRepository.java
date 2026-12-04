package com.g1_3.cellsure.domain.upload.repository;

import java.time.LocalDate;
import java.util.Optional;

import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

/**
 * 업로드에 필요한 양식 개정·회차 제출 대상 조회. 두 테이블의 엔티티는 각 담당 작업 소관이다.
 * SQL은 resources/mapper/upload/UploadQueryRepository.xml에 있다(CELL-154).
 */
@Mapper
public interface UploadQueryRepository {

    /** 확인을 마친 양식 설정 중 가장 최근 개정. 확인 전(DRAFT) 규칙으로는 업무 버전을 만들지 않는다. */
    Optional<Long> findLatestConfirmedTemplateRevisionId(@Param("templateId") Long templateId);

    /** 회차 귀속 검사에 쓰는 원장 정보. 계획 기준선은 원장의 첫 승인으로 정해진다(Ledger.fixPlanApprovalIfAbsent). */
    record LedgerAttribution(Long templateId, int planningYear, boolean planApproved, String workflowScope,
            Long organizationId, String organizationKey, String organizationName) {
    }

    /** 제출 대상이 속한 원장, 회차의 계획 연도·열림 여부·수집 월(1일). */
    record TargetAttribution(Long ledgerId, int planningYear, String cycleStatus, LocalDate collectionMonth) {
    }

    Optional<LedgerAttribution> findLedgerAttribution(@Param("id") Long ledgerId);

    Optional<TargetAttribution> findTargetAttribution(@Param("id") Long cycleTargetId);
}
