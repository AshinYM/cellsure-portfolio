// [CELL-154 임시] MyBatis 전환 전 구현 사본. 동치 비교 테스트에만 쓰고 PR 전에 지운다.
package com.g1_3.cellsure.legacy;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.time.YearMonth;
import java.util.List;
import java.util.Optional;

import org.springframework.jdbc.core.simple.JdbcClient;
import com.g1_3.cellsure.domain.version.repository.*;

import com.g1_3.cellsure.domain.version.dto.CellResponse;
import com.g1_3.cellsure.domain.version.dto.ParseRunResponse;
import com.g1_3.cellsure.domain.version.service.ComparableCell;

/**
 * 파서가 적재한 parse_runs·data_rows·cell_values를 읽기만 한다.
 * 적재·엔티티는 파싱 domain 소관이라 여기서는 JdbcClient로 필요한 컬럼만 조회한다.
 */
public class LegacyParsedDataQueryRepository {

    static final String SUCCEEDED = "SUCCEEDED";

    private final JdbcClient jdbcClient;

    public LegacyParsedDataQueryRepository(JdbcClient jdbcClient) {
        this.jdbcClient = jdbcClient;
    }

    /** 버전을 다시 파싱했을 수 있어서 가장 최근에 성공한 실행을 쓴다. */
    public Optional<Long> findLatestSucceededParseRunId(Long documentVersionId) {
        return jdbcClient.sql("""
                select parse_run_id from parse_runs
                where document_version_id = :documentVersionId and parse_run_status = :status
                order by parse_run_id desc limit 1
                """)
                .param("documentVersionId", documentVersionId)
                .param("status", SUCCEEDED)
                .query(Long.class)
                .optional();
    }

    public Optional<ParseRunResponse> findParseRun(Long parseRunId) {
        return jdbcClient.sql("""
                select parse_run_id, document_version_id, template_revision_id, parse_run_parser_version,
                       parse_run_status, parse_run_candidate_cell_count, parse_run_recognized_cell_count,
                       parse_run_started_at, parse_run_completed_at
                from parse_runs where parse_run_id = :parseRunId
                """)
                .param("parseRunId", parseRunId)
                .query((rs, rowNum) -> new ParseRunResponse(
                        rs.getLong("parse_run_id"),
                        rs.getLong("document_version_id"),
                        rs.getLong("template_revision_id"),
                        rs.getString("parse_run_parser_version"),
                        rs.getString("parse_run_status"),
                        rs.getInt("parse_run_candidate_cell_count"),
                        rs.getInt("parse_run_recognized_cell_count"),
                        rs.getObject("parse_run_started_at", OffsetDateTime.class),
                        rs.getObject("parse_run_completed_at", OffsetDateTime.class)))
                .optional();
    }

    /**
     * 한 실행의 셀과 그 행의 의미 키. accountKey·month가 null이면 거르지 않는다.
     * month는 그 달 한 달을 기간으로 갖는 칸만 고른다.
     */
    public List<ComparableCell> findCells(Long parseRunId, String accountKey, YearMonth month) {
        StringBuilder sql = new StringBuilder("""
                select c.cell_value_id, c.parse_run_id, c.data_row_id, c.cell_value_source_cell,
                       c.cell_value_period_start, c.cell_value_period_end, c.cell_value_period_kind,
                       c.cell_value_value_type, c.cell_value_value_kind, c.cell_value_unit_code,
                       c.cell_value_normalized_value, c.cell_value_raw_value, c.cell_value_unit_multiplier,
                       c.cell_value_recognition_status, r.data_row_business_key
                from cell_values c
                join data_rows r on r.data_row_id = c.data_row_id and r.parse_run_id = c.parse_run_id
                where c.parse_run_id = :parseRunId
                """);
        if (accountKey != null) {
            sql.append(" and r.data_row_account_key = :accountKey");
        }
        if (month != null) {
            sql.append(" and c.cell_value_period_start = :monthStart and c.cell_value_period_end = :monthEnd");
        }
        JdbcClient.StatementSpec statement = jdbcClient.sql(sql.toString()).param("parseRunId", parseRunId);
        if (accountKey != null) {
            statement = statement.param("accountKey", accountKey);
        }
        if (month != null) {
            statement = statement.param("monthStart", month.atDay(1)).param("monthEnd", month.atEndOfMonth());
        }
        return statement.query((rs, rowNum) -> new ComparableCell(rs.getString("data_row_business_key"), toCell(rs)))
                .list();
    }

    private static CellResponse toCell(ResultSet rs) throws SQLException {
        return new CellResponse(
                rs.getLong("cell_value_id"),
                rs.getLong("parse_run_id"),
                rs.getLong("data_row_id"),
                rs.getString("cell_value_source_cell"),
                rs.getObject("cell_value_period_start", LocalDate.class),
                rs.getObject("cell_value_period_end", LocalDate.class),
                rs.getString("cell_value_period_kind"),
                rs.getString("cell_value_value_type"),
                rs.getString("cell_value_value_kind"),
                rs.getString("cell_value_unit_code"),
                rs.getBigDecimal("cell_value_normalized_value"),
                rs.getString("cell_value_raw_value"),
                rs.getBigDecimal("cell_value_unit_multiplier"),
                rs.getString("cell_value_recognition_status"));
    }
}
