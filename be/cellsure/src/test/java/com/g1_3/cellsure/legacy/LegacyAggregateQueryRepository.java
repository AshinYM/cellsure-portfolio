// [CELL-154 임시] MyBatis 전환 전 구현 사본. 동치 비교 테스트에만 쓰고 PR 전에 지운다.
package com.g1_3.cellsure.legacy;

import java.math.BigDecimal;
import java.time.YearMonth;
import java.util.List;

import org.springframework.jdbc.core.simple.JdbcClient;
import com.g1_3.cellsure.domain.aggregate.repository.*;

/**
 * 전사 집계 조회(API-AG-01·06). 첨부1(FULL_REVIEW) 원장만 대상이고, 승인 사건의 수치 실행만 더한다.
 * 미승인 새 제출은 현재 반영 승인을 바꾸지 않으므로 직전 승인값이 그대로 남는다(FR-M3-23).
 */
public class LegacyAggregateQueryRepository {

    static final String FULL_REVIEW = "FULL_REVIEW";
    static final String AMOUNT = "AMOUNT";
    static final String MONTH = "MONTH";
    /** 적재 정규 단위(NormalizedRows.UNIT_CODE). 다른 단위 칸은 더하지 않는다. */
    static final String KRW_THOUSAND = "KRW_THOUSAND";
    static final String SUCCEEDED = "SUCCEEDED";
    /** 월별 금액 칸만. 값을 읽지 못한 칸(정규값 null)은 빠진다. */
    private static final String AMOUNT_CELLS = """
              and c.cell_value_value_kind = :amount and c.cell_value_period_kind = :month
              and c.cell_value_unit_code = :unit and c.cell_value_normalized_value is not null
            """;

    private final JdbcClient jdbcClient;

    public LegacyAggregateQueryRepository(JdbcClient jdbcClient) {
        this.jdbcClient = jdbcClient;
    }

    public record ApprovedSum(YearMonth periodMonth, String accountKey, String valueType, BigDecimal amount) {
    }

    /** 그 해 첨부1 원장 id. 승인 여부와 상관없이 모두. */
    public List<Long> findLedgerIds(int planningYear) {
        return jdbcClient.sql("""
                select l.ledger_id from ledgers l join templates t on t.template_id = l.template_id
                where l.ledger_planning_year = :year and t.template_workflow_scope = :scope
                order by l.ledger_id
                """)
                .param("year", planningYear)
                .param("scope", FULL_REVIEW)
                .query(Long.class)
                .list();
    }

    /**
     * 주어진 승인 사건들의 월별 금액을 기간·계정·값 유형별로 더한다. 값을 읽지 못한 칸(정규값 null)은 빠진다.
     * 현재 집계는 원장의 현재 반영 승인을, 시나리오 재현은 저장해 둔 승인 사건을 넘긴다(FR-M4-04).
     */
    public List<ApprovedSum> sumApproved(List<Long> reviewEventIds, String accountKey, YearMonth periodMonth) {
        if (reviewEventIds.isEmpty()) {
            return List.of();
        }
        StringBuilder sql = new StringBuilder("""
                select c.cell_value_period_start, r.data_row_account_key, c.cell_value_value_type,
                       sum(c.cell_value_normalized_value) as amount
                from review_events e
                join cell_values c on c.parse_run_id = e.parse_run_id
                join data_rows r on r.data_row_id = c.data_row_id and r.parse_run_id = c.parse_run_id
                where e.review_event_id in (:reviewEventIds)
                """ + AMOUNT_CELLS);
        if (accountKey != null) {
            sql.append(" and r.data_row_account_key = :accountKey");
        }
        if (periodMonth != null) {
            sql.append(" and c.cell_value_period_start = :monthStart");
        }
        sql.append("""
                 group by c.cell_value_period_start, r.data_row_account_key, c.cell_value_value_type
                 order by c.cell_value_period_start, r.data_row_account_key, c.cell_value_value_type
                """);
        JdbcClient.StatementSpec statement = jdbcClient.sql(sql.toString())
                .param("reviewEventIds", reviewEventIds)
                .param("amount", AMOUNT)
                .param("month", MONTH)
                .param("unit", KRW_THOUSAND);
        if (accountKey != null) {
            statement = statement.param("accountKey", accountKey);
        }
        if (periodMonth != null) {
            statement = statement.param("monthStart", periodMonth.atDay(1));
        }
        return statement.query((rs, rowNum) -> new ApprovedSum(
                YearMonth.from(rs.getDate(1).toLocalDate()), rs.getString(2), rs.getString(3),
                rs.getBigDecimal(4))).list();
    }

    public record LineSum(YearMonth periodMonth, String line, String valueType, BigDecimal amount) {
    }

    /** 연결 합산의 별도분(API-AG-09). 승인 사건들의 월 금액을 시트·월·값 유형별로 더한다. line은 시트 이름이다. */
    public List<LineSum> sumApprovedBySheet(List<Long> reviewEventIds, YearMonth periodMonth) {
        if (reviewEventIds.isEmpty()) {
            return List.of();
        }
        String sql = """
                select c.cell_value_period_start, s.version_sheet_sheet_name, c.cell_value_value_type,
                       sum(c.cell_value_normalized_value)
                from review_events e
                join cell_values c on c.parse_run_id = e.parse_run_id
                join data_rows r on r.data_row_id = c.data_row_id and r.parse_run_id = c.parse_run_id
                join version_sheets s on s.version_sheet_id = r.version_sheet_id
                where e.review_event_id in (:reviewEventIds)
                """ + AMOUNT_CELLS + (periodMonth == null ? "" : " and c.cell_value_period_start = :monthStart") + """
                 group by 1, 2, 3
                """;
        return lineSums(jdbcClient.sql(sql).param("reviewEventIds", reviewEventIds), periodMonth);
    }

    /**
     * 연결 합산의 자회사분(API-AG-09). 그 해 첨부2 원장마다 최신 버전의 최신 적재 하나에서 법인 블록·계정별로 더한다.
     * 첨부2는 승인 흐름이 없어 최신 적재를 쓴다(선정 기준 기획서 미규정, MVP 추천안).
     */
    public List<LineSum> sumLatestAttachment2(String templateKey, int planningYear, String entity, List<String> lines,
            YearMonth periodMonth) {
        if (lines.isEmpty()) {
            return List.of();
        }
        String sql = """
                with latest as (
                    select distinct on (l.ledger_id) p.parse_run_id
                    from ledgers l
                    join templates t on t.template_id = l.template_id
                    join document_versions v on v.ledger_id = l.ledger_id
                    join parse_runs p on p.document_version_id = v.document_version_id
                    where t.template_key = :templateKey and l.ledger_planning_year = :year
                      and p.parse_run_status = :succeeded
                    order by l.ledger_id, v.document_version_version_no desc, p.parse_run_id desc
                )
                select c.cell_value_period_start, r.data_row_account_key, c.cell_value_value_type,
                       sum(c.cell_value_normalized_value)
                from latest
                join cell_values c on c.parse_run_id = latest.parse_run_id
                join data_rows r on r.data_row_id = c.data_row_id and r.parse_run_id = c.parse_run_id
                where r.data_row_dimensions ->> 'section' = :entity and r.data_row_account_key in (:lines)
                """ + AMOUNT_CELLS + (periodMonth == null ? "" : " and c.cell_value_period_start = :monthStart") + """
                 group by 1, 2, 3
                """;
        return lineSums(jdbcClient.sql(sql)
                .param("templateKey", templateKey)
                .param("year", planningYear)
                .param("succeeded", SUCCEEDED)
                .param("entity", entity)
                .param("lines", lines), periodMonth);
    }

    private List<LineSum> lineSums(JdbcClient.StatementSpec statement, YearMonth periodMonth) {
        JdbcClient.StatementSpec withAmounts = statement
                .param("amount", AMOUNT)
                .param("month", MONTH)
                .param("unit", KRW_THOUSAND);
        if (periodMonth != null) {
            withAmounts = withAmounts.param("monthStart", periodMonth.atDay(1));
        }
        return withAmounts.query((rs, rowNum) -> new LineSum(YearMonth.from(rs.getDate(1).toLocalDate()),
                rs.getString(2), rs.getString(3), rs.getBigDecimal(4))).list();
    }
}
