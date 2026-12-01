package com.g1_3.cellsure.domain.cycle.repository;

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
}
