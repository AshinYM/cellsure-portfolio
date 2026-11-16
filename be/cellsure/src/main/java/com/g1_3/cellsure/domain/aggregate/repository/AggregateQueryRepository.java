package com.g1_3.cellsure.domain.aggregate.repository;

import java.math.BigDecimal;
import java.time.YearMonth;
import java.util.List;

import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;

/**
 * 전사 집계 조회(API-AG-01). 첨부1(FULL_REVIEW) 원장만 대상이고, 원장의 현재 반영 승인(ledgers.current_review_event_id)의
 * 수치 실행만 더한다. 미승인 새 제출은 현재 반영 승인을 바꾸지 않으므로 직전 승인값이 그대로 남는다(FR-M3-23).
 */
@Repository
public class AggregateQueryRepository {

    static final String FULL_REVIEW = "FULL_REVIEW";
    static final String AMOUNT = "AMOUNT";
    static final String MONTH = "MONTH";
    /** 적재 정규 단위(NormalizedRows.UNIT_CODE). 다른 단위 칸은 더하지 않는다. */
    static final String KRW_THOUSAND = "KRW_THOUSAND";

    private final JdbcClient jdbcClient;

    public AggregateQueryRepository(JdbcClient jdbcClient) {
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

    /** 현재 반영 승인의 월별 금액을 기간·계정·값 유형별로 더한다. 값을 읽지 못한 칸(정규값 null)은 빠진다. */
    public List<ApprovedSum> sumApproved(int planningYear, String accountKey, YearMonth periodMonth) {
        StringBuilder sql = new StringBuilder("""
                select c.cell_value_period_start, r.data_row_account_key, c.cell_value_value_type,
                       sum(c.cell_value_normalized_value) as amount
                from ledgers l
                join templates t on t.template_id = l.template_id
                join review_events e on e.review_event_id = l.current_review_event_id
                join cell_values c on c.parse_run_id = e.parse_run_id
                join data_rows r on r.data_row_id = c.data_row_id and r.parse_run_id = c.parse_run_id
                where l.ledger_planning_year = :year and t.template_workflow_scope = :scope
                  and c.cell_value_value_kind = :amount and c.cell_value_period_kind = :month
                  and c.cell_value_unit_code = :unit and c.cell_value_normalized_value is not null
                """);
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
                .param("year", planningYear)
                .param("scope", FULL_REVIEW)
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
}
