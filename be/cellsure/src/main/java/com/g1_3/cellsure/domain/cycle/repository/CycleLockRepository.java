package com.g1_3.cellsure.domain.cycle.repository;

import java.time.LocalDate;
import java.util.List;
import java.util.Optional;

import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

/**
 * 쓰기 전에 회차 상태를 공유 잠금(FOR SHARE)으로 읽는다. 마감(FOR UPDATE)과 동시에 들어온 쓰기는
 * 마감이 끝날 때까지 기다리거나 마감을 기다리게 해서, 마감 뒤 쓰기가 끼어들지 않는다.
 * 회차가 없으면(회차 없는 기준선 버전 등) 비어 있다. SQL은 resources/mapper/cycle/CycleLockRepository.xml에 있다.
 */
@Mapper
public interface CycleLockRepository {

    Optional<String> lockStatus(@Param("cycleId") long collectionCycleId);

    Optional<String> lockStatusByTarget(@Param("cycleTargetId") long cycleTargetId);

    Optional<String> lockStatusByVersion(@Param("documentVersionId") long documentVersionId);

    Optional<String> lockStatusByReason(@Param("gapReasonId") long gapReasonId);

    /**
     * 같은 계획 연도의 앞선 달 회차(월 순). 회차·제출 대상·버전 중 하나로 기준 회차를 찾는다. ledgerApproved는
     * 기준 원장의 그 달 제출이 승인됐거나 제출 대상이 없는지다(회차로 찾으면 원장이 없어 의미 없음).
     */
    record EarlierCycle(LocalDate collectionMonth, String status, boolean ledgerApproved) {
    }

    List<EarlierCycle> lockEarlierCycles(@Param("cycleId") Long collectionCycleId,
            @Param("cycleTargetId") Long cycleTargetId, @Param("documentVersionId") Long documentVersionId);
}
