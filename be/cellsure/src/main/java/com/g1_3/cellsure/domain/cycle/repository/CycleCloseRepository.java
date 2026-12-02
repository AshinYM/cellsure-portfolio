package com.g1_3.cellsure.domain.cycle.repository;

import java.time.OffsetDateTime;
import java.util.Optional;

import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

import com.g1_3.cellsure.domain.cycle.dto.CycleResponse;

/**
 * 회차 마감·재개(API-SY-05·06, PingPong 계약 B). 회차 행을 FOR UPDATE로 잠근 뒤 상태를 바꾼다.
 * 쓰기 서비스는 같은 행을 FOR SHARE로 읽으므로(CycleLockRepository) 마감과 엇갈리지 않는다.
 * SQL은 resources/mapper/cycle/CycleCloseRepository.xml에 있다.
 */
@Mapper
public interface CycleCloseRepository {

    Optional<CycleResponse> findForUpdate(@Param("id") long collectionCycleId);

    Optional<CycleResponse> findForUpdateByVersion(@Param("versionId") long documentVersionId);

    boolean hasAggregateBlockers(@Param("id") long collectionCycleId);

    int close(@Param("id") long collectionCycleId, @Param("actorId") long actorId, @Param("now") OffsetDateTime now);

    int reopen(@Param("id") long collectionCycleId, @Param("now") OffsetDateTime now);

    /** 감사 상세(jsonb)는 JPA 엔티티에 매핑돼 있지 않아(D-18) 여기서 넣는다. 사유만 담는다. */
    void insertAudit(@Param("actorId") long actorId, @Param("action") String action, @Param("cycleId") long cycleId,
            @Param("detail") String detailJson, @Param("now") OffsetDateTime now);
}
