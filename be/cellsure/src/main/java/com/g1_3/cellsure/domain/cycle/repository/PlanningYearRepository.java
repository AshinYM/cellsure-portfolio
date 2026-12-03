package com.g1_3.cellsure.domain.cycle.repository;

import java.time.OffsetDateTime;

import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

/**
 * 계획연도 개설(API-SY-07). 같은 연도의 동시 개설은 연도별 트랜잭션 잠금으로 차례로 처리하고,
 * 이미 있는 원장·회차·제출 대상은 고유 제약으로 건너뛴다(등록 SQL campus_registration.sql과 같은 규칙).
 */
@Mapper
public interface PlanningYearRepository {

    int lockYear(@Param("year") int planningYear);

    boolean hasGapPolicy();

    boolean hasFullReviewTemplate();

    /** 활성 TEAM 조직마다 첨부1(FULL_REVIEW) 원장. */
    int insertLedgers(@Param("year") int planningYear, @Param("now") OffsetDateTime now);

    /** 1~12월 미개시 회차. 최신 갭 기준, 마감은 회차 월의 다음 달 10일 18:00(KST). */
    int insertCycles(@Param("year") int planningYear, @Param("now") OffsetDateTime now);

    /** 그해 마감되지 않은 회차 × 그해 첨부1 원장. 마감된 달에는 새 대상을 넣지 않는다. */
    int insertTargets(@Param("year") int planningYear);

    void insertAudit(@Param("actorId") long actorId, @Param("year") int planningYear,
            @Param("detail") String detailJson, @Param("now") OffsetDateTime now);
}
