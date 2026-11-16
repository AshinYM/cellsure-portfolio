package com.g1_3.cellsure.domain.cycle.repository;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Optional;
import java.util.Set;

import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;

import com.g1_3.cellsure.domain.cycle.dto.CycleResponse;
import com.g1_3.cellsure.domain.cycle.dto.CycleTargetResponse;

/** 월 수집 회차 조회(ERD collection_cycles). 회차 생성·마감은 아직 API가 없다(D-14). */
@Repository
public class CycleQueryRepository {

    private static final String COLUMNS = """
            c.collection_cycle_id, c.collection_cycle_planning_year, c.collection_cycle_collection_month,
            c.gap_policy_id, c.collection_cycle_due_at, c.collection_cycle_status, c.collection_cycle_updated_at,
            c.collection_cycle_row_version
            """;

    private final JdbcClient jdbcClient;

    public CycleQueryRepository(JdbcClient jdbcClient) {
        this.jdbcClient = jdbcClient;
    }

    public Optional<CycleResponse> findCycle(long collectionCycleId) {
        return jdbcClient.sql("select " + COLUMNS + " from collection_cycles c where c.collection_cycle_id = :id")
                .param("id", collectionCycleId)
                .query((rs, rowNum) -> toCycle(rs))
                .optional();
    }

    /**
     * collection_cycle_id 순서로 cursor 다음부터 limit개. organizationIds가 null이면 전체,
     * 아니면 그 조직 원장이 제출 대상인 회차만 고른다. limit이 null이면 끝까지 읽는다.
     */
    public List<CycleResponse> findCycles(Set<Long> organizationIds, Long cursor, Integer limit) {
        if (organizationIds != null && organizationIds.isEmpty()) {
            return List.of();
        }
        StringBuilder sql = new StringBuilder("select " + COLUMNS + " from collection_cycles c where true");
        if (organizationIds != null) {
            sql.append("""
                     and exists (select 1 from cycle_targets t join ledgers l on l.ledger_id = t.ledger_id
                                 where t.collection_cycle_id = c.collection_cycle_id
                                   and l.organization_id in (:organizationIds))
                    """);
        }
        if (cursor != null) {
            sql.append(" and c.collection_cycle_id > :cursor");
        }
        sql.append(" order by c.collection_cycle_id");
        if (limit != null) {
            sql.append(" limit :limit");
        }
        JdbcClient.StatementSpec statement = jdbcClient.sql(sql.toString());
        if (organizationIds != null) {
            statement = statement.param("organizationIds", List.copyOf(organizationIds));
        }
        if (cursor != null) {
            statement = statement.param("cursor", cursor);
        }
        if (limit != null) {
            statement = statement.param("limit", limit);
        }
        return statement.query((rs, rowNum) -> toCycle(rs)).list();
    }

    /**
     * 회차의 제출 대상을 cycle_target_id 순서로 cursor 다음부터 limit개. visibleOrganizationIds가 null이면 전체,
     * organizationId가 있으면 그 조직 원장만 고른다. limit이 null이면 끝까지 읽는다.
     */
    public List<CycleTargetResponse> findTargets(long collectionCycleId, Set<Long> visibleOrganizationIds,
            Long organizationId, Long cursor, Integer limit) {
        if (visibleOrganizationIds != null && visibleOrganizationIds.isEmpty()) {
            return List.of();
        }
        StringBuilder sql = new StringBuilder("""
                select t.cycle_target_id, t.collection_cycle_id, t.ledger_id, t.cycle_target_requested_at
                from cycle_targets t join ledgers l on l.ledger_id = t.ledger_id
                where t.collection_cycle_id = :cycleId
                """);
        if (visibleOrganizationIds != null) {
            sql.append(" and l.organization_id in (:visible)");
        }
        if (organizationId != null) {
            sql.append(" and l.organization_id = :organizationId");
        }
        if (cursor != null) {
            sql.append(" and t.cycle_target_id > :cursor");
        }
        sql.append(" order by t.cycle_target_id");
        if (limit != null) {
            sql.append(" limit :limit");
        }
        JdbcClient.StatementSpec statement = jdbcClient.sql(sql.toString()).param("cycleId", collectionCycleId);
        if (visibleOrganizationIds != null) {
            statement = statement.param("visible", List.copyOf(visibleOrganizationIds));
        }
        if (organizationId != null) {
            statement = statement.param("organizationId", organizationId);
        }
        if (cursor != null) {
            statement = statement.param("cursor", cursor);
        }
        if (limit != null) {
            statement = statement.param("limit", limit);
        }
        return statement.query((rs, rowNum) -> new CycleTargetResponse(
                        rs.getLong("cycle_target_id"),
                        rs.getLong("collection_cycle_id"),
                        rs.getLong("ledger_id"),
                        rs.getObject("cycle_target_requested_at", OffsetDateTime.class)))
                .list();
    }

    private static CycleResponse toCycle(ResultSet rs) throws SQLException {
        return new CycleResponse(
                rs.getLong("collection_cycle_id"),
                rs.getInt("collection_cycle_planning_year"),
                rs.getObject("collection_cycle_collection_month", LocalDate.class),
                rs.getLong("gap_policy_id"),
                rs.getObject("collection_cycle_due_at", OffsetDateTime.class),
                rs.getString("collection_cycle_status"),
                rs.getObject("collection_cycle_updated_at", OffsetDateTime.class),
                rs.getInt("collection_cycle_row_version"));
    }
}
