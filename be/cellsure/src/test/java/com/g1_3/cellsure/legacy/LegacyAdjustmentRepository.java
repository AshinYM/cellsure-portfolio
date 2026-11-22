// [CELL-154 임시] MyBatis 전환 전 구현 사본. 동치 비교 테스트에만 쓰고 PR 전에 지운다.
package com.g1_3.cellsure.legacy;

import java.math.BigDecimal;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.OffsetDateTime;
import java.time.YearMonth;
import java.util.List;
import java.util.Optional;

import org.springframework.jdbc.core.simple.JdbcClient;
import com.g1_3.cellsure.domain.aggregate.repository.*;

import com.g1_3.cellsure.domain.aggregate.dto.AdjustmentItemResponse;
import com.g1_3.cellsure.domain.aggregate.dto.AdjustmentSetResponse;

/**
 * 월별 Contingency 개정(ERD adjustment_sets·adjustment_items). 고치지 않고 새 개정만 추가해 이력을 남긴다(FR-M4-02·03).
 */
public class LegacyAdjustmentRepository {

    private static final String SET_COLUMNS = """
            adjustment_set_id, collection_cycle_id, adjustment_set_revision_no, app_user_id, adjustment_set_created_at""";
    private static final String ITEM_COLUMNS = """
            adjustment_item_id, adjustment_set_id, adjustment_item_period_month, adjustment_item_account_key,
            adjustment_item_amount, adjustment_item_reason""";

    private final JdbcClient jdbcClient;

    public LegacyAdjustmentRepository(JdbcClient jdbcClient) {
        this.jdbcClient = jdbcClient;
    }

    /** 회차의 다음 개정 번호로 추가한다. 동시에 같은 번호가 나오면 UNIQUE 제약이 막는다(동시 개정 D-12). */
    public AdjustmentSetResponse insertSet(long collectionCycleId, long actorId, OffsetDateTime now) {
        return jdbcClient.sql("""
                insert into adjustment_sets (collection_cycle_id, adjustment_set_revision_no, app_user_id,
                    adjustment_set_created_at)
                select :cycle, coalesce(max(adjustment_set_revision_no), 0) + 1, :actor, :now
                from adjustment_sets where collection_cycle_id = :cycle
                returning \s""" + SET_COLUMNS)
                .param("cycle", collectionCycleId)
                .param("actor", actorId)
                .param("now", now)
                .query((rs, rowNum) -> toSet(rs))
                .single();
    }

    public AdjustmentItemResponse insertItem(long adjustmentSetId, YearMonth month, BigDecimal amount, String reason) {
        return jdbcClient.sql("""
                insert into adjustment_items (adjustment_set_id, adjustment_item_period_month, adjustment_item_amount,
                    adjustment_item_reason)
                values (:set, :month, :amount, :reason)
                returning \s""" + ITEM_COLUMNS)
                .param("set", adjustmentSetId)
                .param("month", month.atDay(1))
                .param("amount", amount)
                .param("reason", reason)
                .query((rs, rowNum) -> toItem(rs))
                .single();
    }

    /** 회차의 개정 이력. 오래된 개정부터 */
    public List<AdjustmentSetResponse> findSets(long collectionCycleId) {
        return jdbcClient.sql("select " + SET_COLUMNS
                + " from adjustment_sets where collection_cycle_id = :cycle order by adjustment_set_revision_no")
                .param("cycle", collectionCycleId)
                .query((rs, rowNum) -> toSet(rs))
                .list();
    }

    public Optional<AdjustmentSetResponse> findLatestSet(long collectionCycleId) {
        return jdbcClient.sql("select " + SET_COLUMNS + """
                 from adjustment_sets where collection_cycle_id = :cycle
                 order by adjustment_set_revision_no desc limit 1
                """)
                .param("cycle", collectionCycleId)
                .query((rs, rowNum) -> toSet(rs))
                .optional();
    }

    public Optional<AdjustmentSetResponse> findSet(long adjustmentSetId) {
        return jdbcClient.sql("select " + SET_COLUMNS + " from adjustment_sets where adjustment_set_id = :id")
                .param("id", adjustmentSetId)
                .query((rs, rowNum) -> toSet(rs))
                .optional();
    }

    public List<AdjustmentItemResponse> findItems(List<Long> adjustmentSetIds) {
        if (adjustmentSetIds.isEmpty()) {
            return List.of();
        }
        return jdbcClient.sql("select " + ITEM_COLUMNS + """
                 from adjustment_items where adjustment_set_id in (:sets)
                 order by adjustment_set_id, adjustment_item_period_month
                """)
                .param("sets", adjustmentSetIds)
                .query((rs, rowNum) -> toItem(rs))
                .list();
    }

    private static AdjustmentSetResponse toSet(ResultSet rs) throws SQLException {
        return new AdjustmentSetResponse(rs.getLong(1), rs.getLong(2), rs.getInt(3), rs.getLong(4),
                rs.getObject(5, OffsetDateTime.class));
    }

    private static AdjustmentItemResponse toItem(ResultSet rs) throws SQLException {
        return new AdjustmentItemResponse(rs.getLong(1), rs.getLong(2),
                YearMonth.from(rs.getDate(3).toLocalDate()).toString(), rs.getString(4), rs.getBigDecimal(5),
                rs.getString(6));
    }
}
