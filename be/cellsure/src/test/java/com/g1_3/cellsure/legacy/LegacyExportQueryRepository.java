// [CELL-154 임시] MyBatis 전환 전 구현 사본. 동치 비교 테스트에만 쓰고 PR 전에 지운다.
package com.g1_3.cellsure.legacy;

import java.math.BigDecimal;
import java.util.List;
import java.util.Optional;

import org.springframework.jdbc.core.simple.JdbcClient;
import com.g1_3.cellsure.domain.export.repository.*;

/** 승인본 내보내기(API-AG-08)에 필요한 원본 파일과 적재된 금액 칸을 읽는다. */
public class LegacyExportQueryRepository {

    static final String AMOUNT = "AMOUNT";

    private final JdbcClient jdbcClient;

    public LegacyExportQueryRepository(JdbcClient jdbcClient) {
        this.jdbcClient = jdbcClient;
    }

    /** 승인 사건이 가리키는 버전의 양식 범위와 업로드 원본. */
    public record Source(String workflowScope, String storageKey, String originalName) {
    }

    /** 적재된 금액 한 칸. 원래 단위 값은 normalizedValue / unitMultiplier다. */
    public record StoredCell(String sheet, String cell, BigDecimal normalizedValue, BigDecimal unitMultiplier) {
    }

    public Optional<Source> findSource(long reviewEventId) {
        return jdbcClient.sql("""
                select t.template_workflow_scope, f.file_asset_storage_key, f.file_asset_original_name
                from review_events e
                join document_versions v on v.document_version_id = e.document_version_id
                join ledgers l on l.ledger_id = v.ledger_id
                join templates t on t.template_id = l.template_id
                join file_assets f on f.file_asset_id = v.file_asset_id
                where e.review_event_id = :id
                """)
                .param("id", reviewEventId)
                .query((rs, rowNum) -> new Source(rs.getString(1), rs.getString(2), rs.getString(3)))
                .optional();
    }

    /** 원본에 값이 있던 금액 칸만. 빈 칸(0으로 읽음)과 못 읽은 칸은 원본 그대로 둔다. */
    public List<StoredCell> findCells(long parseRunId) {
        return jdbcClient.sql("""
                select s.version_sheet_sheet_name, c.cell_value_source_cell, c.cell_value_normalized_value,
                       c.cell_value_unit_multiplier
                from cell_values c
                join data_rows r on r.data_row_id = c.data_row_id and r.parse_run_id = c.parse_run_id
                join version_sheets s on s.version_sheet_id = r.version_sheet_id
                where c.parse_run_id = :run and c.cell_value_value_kind = :amount
                  and c.cell_value_normalized_value is not null and c.cell_value_raw_value is not null
                order by c.cell_value_id
                """)
                .param("run", parseRunId)
                .param("amount", AMOUNT)
                .query((rs, rowNum) -> new StoredCell(rs.getString(1), rs.getString(2), rs.getBigDecimal(3),
                        rs.getBigDecimal(4)))
                .list();
    }
}
