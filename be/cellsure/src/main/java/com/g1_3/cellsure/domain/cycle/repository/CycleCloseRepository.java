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

    /** 같은 계획 연도에 이 회차보다 뒤 달의 마감 회차가 있다. */
    boolean hasLaterClosed(@Param("id") long collectionCycleId);

    /** 다음 달 회차를 OPEN으로 만들거나 미개시면 열고 id를 돌려준다. 12월이거나 이미 열렸거나 마감됐으면 비어 있다. */
    Optional<Long> insertNextCycle(@Param("id") long closedCycleId, @Param("now") OffsetDateTime now);

    /** 그해 1월 회차가 미개시면 배타 잠금하고 id를 돌려준다. 동시에 마지막 기준선 둘을 승인해도 차례로 확인하게 한다. */
    Optional<Long> lockFirstMonthIfNotOpened(@Param("year") int planningYear);

    /** 그해 1월 회차가 미개시이고 첨부1 원장의 계획 기준선이 모두 승인됐으면 열고 id를 돌려준다. */
    Optional<Long> openFirstMonth(@Param("year") int planningYear, @Param("now") OffsetDateTime now);

    /** 회차의 계획 연도에 속한 첨부1(FULL_REVIEW) 원장 모두를 제출 대상으로 넣는다. */
    int insertTargetsForYearLedgers(@Param("id") long collectionCycleId);

    /** 감사 상세(jsonb)는 JPA 엔티티에 매핑돼 있지 않아(D-18) 여기서 넣는다. 사유만 담는다. */
    void insertAudit(@Param("actorId") long actorId, @Param("action") String action, @Param("cycleId") long cycleId,
            @Param("detail") String detailJson, @Param("now") OffsetDateTime now);
}
