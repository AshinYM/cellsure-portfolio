package com.g1_3.cellsure.domain.aggregate.repository;

import java.time.OffsetDateTime;
import java.util.List;
import java.util.Optional;

import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

import com.g1_3.cellsure.domain.aggregate.dto.ScenarioResponse;
import com.g1_3.cellsure.domain.aggregate.dto.ScenarioVersionResponse;

/**
 * 시나리오(시점 스냅샷)와 원장별 승인 사건(ERD scenarios·scenario_versions, FR-M4-04).
 * SQL은 resources/mapper/aggregate/ScenarioRepository.xml에 있다(CELL-154).
 */
@Mapper
public interface ScenarioRepository {

    Optional<String> findTemplateWorkflowScope(@Param("id") long templateId);

    ScenarioResponse insert(@Param("cycle") long collectionCycleId, @Param("template") long templateId,
            @Param("set") Long adjustmentSetId, @Param("name") String name, @Param("status") String validityStatus,
            @Param("actor") long actorId, @Param("now") OffsetDateTime now);

    /** 그 해 이 양식 원장의 현재 반영 승인을 그대로 기록한다. 승인본이 없는 원장은 행을 만들지 않는다(D-11). */
    void insertCurrentVersions(@Param("scenario") long scenarioId, @Param("template") long templateId,
            @Param("year") int planningYear);

    Optional<ScenarioResponse> find(@Param("id") long scenarioId);

    List<ScenarioResponse> findByCycle(@Param("cycle") long collectionCycleId);

    List<ScenarioVersionResponse> findVersions(@Param("scenario") long scenarioId);
}
