package com.g1_3.cellsure.domain.cycle.repository;

import java.util.List;
import java.util.Optional;
import java.util.Set;

import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

import com.g1_3.cellsure.domain.cycle.dto.CycleResponse;
import com.g1_3.cellsure.domain.cycle.dto.CycleTargetResponse;

/**
 * 월 수집 회차 조회(ERD collection_cycles). 회차 생성·마감은 아직 API가 없다(D-14).
 * SQL은 resources/mapper/cycle/CycleQueryRepository.xml에 있다(CELL-154).
 */
@Mapper
public interface CycleQueryRepository {

    Optional<CycleResponse> findCycle(@Param("id") long collectionCycleId);

    /**
     * collection_cycle_id 순서로 cursor 다음부터 limit개. organizationIds가 null이면 전체,
     * 아니면 그 조직 원장이 제출 대상인 회차만 고른다. limit이 null이면 끝까지 읽는다.
     */
    default List<CycleResponse> findCycles(Set<Long> organizationIds, Long cursor, Integer limit) {
        if (organizationIds != null && organizationIds.isEmpty()) {
            return List.of();
        }
        return selectCycles(organizationIds, cursor, limit);
    }

    /**
     * 회차의 제출 대상을 cycle_target_id 순서로 cursor 다음부터 limit개. visibleOrganizationIds가 null이면 전체,
     * organizationId가 있으면 그 조직 원장만 고른다. limit이 null이면 끝까지 읽는다.
     */
    default List<CycleTargetResponse> findTargets(long collectionCycleId, Set<Long> visibleOrganizationIds,
            Long organizationId, Long cursor, Integer limit) {
        if (visibleOrganizationIds != null && visibleOrganizationIds.isEmpty()) {
            return List.of();
        }
        return selectTargets(collectionCycleId, visibleOrganizationIds, organizationId, cursor, limit);
    }

    /** findCycles가 빈 조직 조건을 걸러 낸 뒤 부른다. 직접 부르지 않는다. */
    List<CycleResponse> selectCycles(@Param("organizationIds") Set<Long> organizationIds, @Param("cursor") Long cursor,
            @Param("limit") Integer limit);

    /** findTargets가 빈 조직 조건을 걸러 낸 뒤 부른다. 직접 부르지 않는다. */
    List<CycleTargetResponse> selectTargets(@Param("cycleId") long collectionCycleId,
            @Param("visible") Set<Long> visibleOrganizationIds, @Param("organizationId") Long organizationId,
            @Param("cursor") Long cursor, @Param("limit") Integer limit);
}
