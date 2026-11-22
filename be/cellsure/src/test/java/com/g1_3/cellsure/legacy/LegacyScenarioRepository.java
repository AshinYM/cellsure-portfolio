// [CELL-154 임시] MyBatis 전환 전 구현 사본. 동치 비교 테스트에만 쓰고 PR 전에 지운다.
package com.g1_3.cellsure.legacy;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.sql.Types;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Optional;

import org.springframework.jdbc.core.simple.JdbcClient;
import com.g1_3.cellsure.domain.aggregate.repository.*;

import com.g1_3.cellsure.domain.aggregate.dto.ScenarioResponse;
import com.g1_3.cellsure.domain.aggregate.dto.ScenarioVersionResponse;

/** 시나리오(시점 스냅샷)와 원장별 승인 사건(ERD scenarios·scenario_versions, FR-M4-04). */
public class LegacyScenarioRepository {

    private static final String COLUMNS = """
            scenario_id, collection_cycle_id, template_id, adjustment_set_id, scenario_name, scenario_validity_status,
            app_user_id, scenario_created_at, scenario_updated_at, scenario_row_version""";
    private static final String VERSION_COLUMNS = "scenario_version_id, scenario_id, ledger_id, review_event_id";

    private final JdbcClient jdbcClient;

    public LegacyScenarioRepository(JdbcClient jdbcClient) {
        this.jdbcClient = jdbcClient;
    }

    public Optional<String> findTemplateWorkflowScope(long templateId) {
        return jdbcClient.sql("select template_workflow_scope from templates where template_id = :id")
                .param("id", templateId)
                .query(String.class)
                .optional();
    }

    public ScenarioResponse insert(long collectionCycleId, long templateId, Long adjustmentSetId, String name,
            String validityStatus, long actorId, OffsetDateTime now) {
        return jdbcClient.sql("""
                insert into scenarios (collection_cycle_id, template_id, adjustment_set_id, scenario_name,
                    scenario_validity_status, app_user_id, scenario_created_at, scenario_updated_at)
                values (:cycle, :template, :set, :name, :status, :actor, :now, :now)
                returning \s""" + COLUMNS)
                .param("cycle", collectionCycleId)
                .param("template", templateId)
                .param("set", adjustmentSetId, Types.BIGINT)
                .param("name", name)
                .param("status", validityStatus)
                .param("actor", actorId)
                .param("now", now)
                .query((rs, rowNum) -> toScenario(rs))
                .single();
    }

    /** 그 해 이 양식 원장의 현재 반영 승인을 그대로 기록한다. 승인본이 없는 원장은 행을 만들지 않는다(D-11). */
    public void insertCurrentVersions(long scenarioId, long templateId, int planningYear) {
        jdbcClient.sql("""
                insert into scenario_versions (scenario_id, ledger_id, review_event_id)
                select :scenario, ledger_id, current_review_event_id from ledgers
                where template_id = :template and ledger_planning_year = :year and current_review_event_id is not null
                """)
                .param("scenario", scenarioId)
                .param("template", templateId)
                .param("year", planningYear)
                .update();
    }

    public Optional<ScenarioResponse> find(long scenarioId) {
        return jdbcClient.sql("select " + COLUMNS + " from scenarios where scenario_id = :id")
                .param("id", scenarioId)
                .query((rs, rowNum) -> toScenario(rs))
                .optional();
    }

    public List<ScenarioResponse> findByCycle(long collectionCycleId) {
        return jdbcClient.sql("select " + COLUMNS + " from scenarios where collection_cycle_id = :cycle order by scenario_id")
                .param("cycle", collectionCycleId)
                .query((rs, rowNum) -> toScenario(rs))
                .list();
    }

    public List<ScenarioVersionResponse> findVersions(long scenarioId) {
        return jdbcClient.sql("select " + VERSION_COLUMNS
                + " from scenario_versions where scenario_id = :scenario order by ledger_id")
                .param("scenario", scenarioId)
                .query((rs, rowNum) -> new ScenarioVersionResponse(rs.getLong(1), rs.getLong(2), rs.getLong(3),
                        rs.getLong(4)))
                .list();
    }

    private static ScenarioResponse toScenario(ResultSet rs) throws SQLException {
        return new ScenarioResponse(rs.getLong(1), rs.getLong(2), rs.getLong(3), rs.getObject(4, Long.class),
                rs.getString(5), rs.getString(6), rs.getLong(7), rs.getObject(8, OffsetDateTime.class),
                rs.getObject(9, OffsetDateTime.class), rs.getInt(10));
    }
}
