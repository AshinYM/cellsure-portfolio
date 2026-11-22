// [CELL-154 임시] MyBatis 전환 전 구현 사본. 동치 비교 테스트에만 쓰고 PR 전에 지운다.
package com.g1_3.cellsure.legacy;

import java.math.BigDecimal;
import java.util.List;

import org.springframework.jdbc.core.simple.JdbcClient;
import com.g1_3.cellsure.domain.gap.repository.*;

import com.g1_3.cellsure.domain.gap.dto.ContributionResponse;
import com.g1_3.cellsure.domain.gap.dto.GapAnalysisFilter;
import com.g1_3.cellsure.domain.gap.dto.GapCellResponse;
import com.g1_3.cellsure.domain.gap.entity.ChangeKind;

/**
 * 경영기획용 갭·소명 모아 보기(API-GP-04·05·06).
 * 회차의 제출 대상마다 현재 제출본(최신 버전)의 최근 성공 실행만 본다. 대체·반려된 옛 버전의 갭은 섞지 않는다.
 * 계정·월은 현재 셀(삭제된 줄이면 기준 셀)의 행·기간으로 거른다.
 */
public class LegacyGapAnalysisQueryRepository {

    static final String SUCCEEDED = "SUCCEEDED";

    /** 회차의 제출 대상 → 현재 제출본 → 최근 성공 실행 */
    private static final String CURRENT_RUNS = """
            with targets as (
                select t.cycle_target_id
                from cycle_targets t join ledgers l on l.ledger_id = t.ledger_id
                where t.collection_cycle_id = :cycleId
                  and (cast(:organizationId as bigint) is null or l.organization_id = :organizationId)
            ), current_versions as (
                select distinct on (v.cycle_target_id) v.cycle_target_id, v.document_version_id
                from document_versions v join targets t on t.cycle_target_id = v.cycle_target_id
                order by v.cycle_target_id, v.document_version_version_no desc
            ), current_runs as (
                select cv.cycle_target_id, cv.document_version_id,
                       (select p.parse_run_id from parse_runs p
                        where p.document_version_id = cv.document_version_id and p.parse_run_status = :succeeded
                        order by p.parse_run_id desc limit 1) as parse_run_id
                from current_versions cv
            )
            """;

    /** 갭 셀의 계정·기간 조건. g = gap_cells, cc·bc = 현재·기준 셀, cr·br = 그 행 */
    private static final String CELL_FILTERS = """
              and (cast(:kind as text) is null or gc.gap_comparison_comparison_kind = :kind)
              and (cast(:accountKey as text) is null
                   or coalesce(cr.data_row_account_key, br.data_row_account_key) = :accountKey)
              and (cast(:monthStart as date) is null
                   or (coalesce(cc.cell_value_period_start, bc.cell_value_period_start) = :monthStart
                       and coalesce(cc.cell_value_period_end, bc.cell_value_period_end) = :monthEnd))
            """;

    private static final String GAP_JOINS = """
            join gap_comparisons gc on gc.gap_comparison_id = g.gap_comparison_id
            left join cell_values cc on cc.cell_value_id = g.current_cell_value_id
            left join cell_values bc on bc.cell_value_id = g.baseline_cell_value_id
            left join data_rows cr on cr.data_row_id = cc.data_row_id
            left join data_rows br on br.data_row_id = bc.data_row_id
            """;

    private final JdbcClient jdbcClient;

    public LegacyGapAnalysisQueryRepository(JdbcClient jdbcClient) {
        this.jdbcClient = jdbcClient;
    }

    /** 기준을 넘은 갭 셀을 gap_cell_id 순서로 cursor 다음부터 limit개(null이면 끝까지). */
    public List<GapCellResponse> findExceedingGaps(GapAnalysisFilter filter, Long cursor, Integer limit) {
        String sql = CURRENT_RUNS + """
                select g.gap_cell_id, g.gap_comparison_id, g.baseline_cell_value_id, g.current_cell_value_id,
                       g.gap_cell_match_key, g.gap_cell_change_kind, g.gap_cell_delta_value, g.gap_cell_delta_rate,
                       g.gap_cell_exceeds_threshold
                from gap_cells g
                """ + GAP_JOINS + """
                join current_runs r on r.cycle_target_id = gc.cycle_target_id
                                   and r.parse_run_id = gc.current_parse_run_id
                where g.gap_cell_exceeds_threshold
                  and (cast(:cursor as bigint) is null or g.gap_cell_id > :cursor)
                """ + CELL_FILTERS + """
                order by g.gap_cell_id
                """ + (limit == null ? "" : " limit :limit");
        JdbcClient.StatementSpec statement = bind(jdbcClient.sql(sql), filter).param("cursor", cursor);
        if (limit != null) {
            statement = statement.param("limit", limit);
        }
        return statement.query((rs, rowNum) -> new GapCellResponse(
                        rs.getLong("gap_cell_id"),
                        rs.getLong("gap_comparison_id"),
                        rs.getObject("baseline_cell_value_id", Long.class),
                        rs.getObject("current_cell_value_id", Long.class),
                        rs.getString("gap_cell_match_key"),
                        ChangeKind.valueOf(rs.getString("gap_cell_change_kind")),
                        rs.getObject("gap_cell_delta_value", BigDecimal.class),
                        rs.getObject("gap_cell_delta_rate", BigDecimal.class),
                        rs.getBoolean("gap_cell_exceeds_threshold")))
                .list();
    }

    /**
     * 현재 제출본에 달린 소명 묶음 ID. 계정·월 조건이 있으면 그 조건의 갭 셀에 연결된 원문 개정이 하나라도 있는 소명만.
     * 비교 종류 조건은 쓰지 않는다(소명은 셀 묶음이라 두 비교에 걸칠 수 있다).
     */
    public List<Long> findReasonIds(GapAnalysisFilter filter, Long cursor, Integer limit) {
        String sql = CURRENT_RUNS + """
                select r.gap_reason_id
                from gap_reasons r
                join current_runs cv on cv.document_version_id = r.document_version_id
                where (cast(:cursor as bigint) is null or r.gap_reason_id > :cursor)
                  and ((cast(:accountKey as text) is null and cast(:monthStart as date) is null)
                       or exists (
                           select 1 from reason_revisions rv
                           join reason_gaps rg on rg.reason_revision_id = rv.reason_revision_id
                           join gap_cells g on g.gap_cell_id = rg.gap_cell_id
                """ + GAP_JOINS + """
                           where rv.gap_reason_id = r.gap_reason_id
                """ + CELL_FILTERS + """
                       ))
                order by r.gap_reason_id
                """ + (limit == null ? "" : " limit :limit");
        JdbcClient.StatementSpec statement = bind(jdbcClient.sql(sql), withoutKind(filter)).param("cursor", cursor);
        if (limit != null) {
            statement = statement.param("limit", limit);
        }
        return statement.query(Long.class).list();
    }

    public List<ContributionResponse> findContributions(long summaryCellValueId, Long cursor, Integer limit) {
        String sql = """
                select cell_contribution_id, summary_cell_value_id, detail_cell_value_id, cell_contribution_coefficient
                from cell_contributions
                where summary_cell_value_id = :summary
                  and (cast(:cursor as bigint) is null or cell_contribution_id > :cursor)
                order by cell_contribution_id
                """ + (limit == null ? "" : " limit :limit");
        JdbcClient.StatementSpec statement = jdbcClient.sql(sql).param("summary", summaryCellValueId)
                .param("cursor", cursor);
        if (limit != null) {
            statement = statement.param("limit", limit);
        }
        return statement.query((rs, rowNum) -> new ContributionResponse(
                        rs.getLong("cell_contribution_id"),
                        rs.getLong("summary_cell_value_id"),
                        rs.getLong("detail_cell_value_id"),
                        rs.getBigDecimal("cell_contribution_coefficient")))
                .list();
    }

    private static GapAnalysisFilter withoutKind(GapAnalysisFilter filter) {
        return new GapAnalysisFilter(filter.collectionCycleId(), filter.organizationId(), filter.accountKey(),
                filter.periodMonth(), null);
    }

    private static JdbcClient.StatementSpec bind(JdbcClient.StatementSpec statement, GapAnalysisFilter filter) {
        return statement
                .param("cycleId", filter.collectionCycleId())
                .param("organizationId", filter.organizationId())
                .param("succeeded", SUCCEEDED)
                .param("kind", filter.comparisonKind() == null ? null : filter.comparisonKind().name())
                .param("accountKey", filter.accountKey())
                .param("monthStart", filter.periodMonth() == null ? null : filter.periodMonth().atDay(1))
                .param("monthEnd", filter.periodMonth() == null ? null : filter.periodMonth().atEndOfMonth());
    }
}
