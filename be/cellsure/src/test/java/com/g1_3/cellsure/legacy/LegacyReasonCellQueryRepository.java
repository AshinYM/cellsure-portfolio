// [CELL-154 임시] MyBatis 전환 전 구현 사본. 동치 비교 테스트에만 쓰고 PR 전에 지운다.
package com.g1_3.cellsure.legacy;

import java.util.Collection;
import java.util.List;

import org.springframework.jdbc.core.simple.JdbcClient;
import com.g1_3.cellsure.domain.reason.repository.*;

import com.g1_3.cellsure.domain.gap.entity.ComparisonKind;
import com.g1_3.cellsure.domain.reason.service.ReasonCell;

/** gap_cells와 파싱 결과(parse_runs·cell_values·data_rows)를 읽기만 한다. */
public class LegacyReasonCellQueryRepository {

    private final JdbcClient jdbcClient;

    public LegacyReasonCellQueryRepository(JdbcClient jdbcClient) {
        this.jdbcClient = jdbcClient;
    }

    /** 없는 ID는 결과에서 빠진다. */
    public List<ReasonCell> findCells(Collection<Long> gapCellIds) {
        if (gapCellIds.isEmpty()) {
            return List.of();
        }
        return jdbcClient.sql("""
                select g.gap_cell_id, p.document_version_id, m.gap_comparison_comparison_kind,
                       g.gap_cell_exceeds_threshold, g.gap_cell_delta_value,
                       coalesce(cr.data_row_account_key, br.data_row_account_key) as account_key,
                       coalesce(cc.cell_value_unit_code, bc.cell_value_unit_code) as unit_code
                from gap_cells g
                join gap_comparisons m on m.gap_comparison_id = g.gap_comparison_id
                join parse_runs p on p.parse_run_id = m.current_parse_run_id
                left join cell_values cc on cc.cell_value_id = g.current_cell_value_id
                left join data_rows cr on cr.data_row_id = cc.data_row_id
                left join cell_values bc on bc.cell_value_id = g.baseline_cell_value_id
                left join data_rows br on br.data_row_id = bc.data_row_id
                where g.gap_cell_id in (:gapCellIds)
                order by g.gap_cell_id
                """)
                .param("gapCellIds", gapCellIds)
                .query((rs, rowNum) -> new ReasonCell(
                        rs.getLong("gap_cell_id"),
                        rs.getLong("document_version_id"),
                        ComparisonKind.valueOf(rs.getString("gap_comparison_comparison_kind")),
                        rs.getBoolean("gap_cell_exceeds_threshold"),
                        rs.getBigDecimal("gap_cell_delta_value"),
                        rs.getString("account_key"),
                        rs.getString("unit_code")))
                .list();
    }
}
