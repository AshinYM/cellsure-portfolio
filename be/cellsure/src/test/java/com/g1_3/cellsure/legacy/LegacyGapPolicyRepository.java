// [CELL-154 임시] MyBatis 전환 전 구현 사본. 동치 비교 테스트에만 쓰고 PR 전에 지운다.
package com.g1_3.cellsure.legacy;

import java.math.BigDecimal;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.OffsetDateTime;
import java.util.Optional;

import org.springframework.jdbc.core.simple.JdbcClient;
import com.g1_3.cellsure.domain.gap.repository.*;

import tools.jackson.databind.json.JsonMapper;

import com.g1_3.cellsure.domain.gap.dto.GapPolicyResponse;

/** 갭 기준 개정(ERD gap_policies). 추가만 하고 고치지 않는다(API-GP-03). */
public class LegacyGapPolicyRepository {

    private static final String COLUMNS = """
            gap_policy_id, gap_policy_revision_no, gap_policy_rate_threshold, gap_policy_amount_threshold,
            gap_policy_threshold_operator, gap_policy_exception_rules::text as exception_rules,
            gap_policy_ping_rules::text as ping_rules, app_user_id, gap_policy_created_at
            """;

    private final JdbcClient jdbcClient;
    private final JsonMapper jsonMapper;

    public LegacyGapPolicyRepository(JdbcClient jdbcClient, JsonMapper jsonMapper) {
        this.jdbcClient = jdbcClient;
        this.jsonMapper = jsonMapper;
    }

    public record NewGapPolicy(int revisionNo, BigDecimal rateThreshold, BigDecimal amountThreshold,
            String thresholdOperator, String exceptionRulesJson, String pingRulesJson, long appUserId,
            OffsetDateTime createdAt) {
    }

    public Optional<GapPolicyResponse> findPolicy(long gapPolicyId) {
        return jdbcClient.sql("select " + COLUMNS + " from gap_policies where gap_policy_id = :id")
                .param("id", gapPolicyId)
                .query((rs, rowNum) -> toPolicy(rs))
                .optional();
    }

    public Optional<GapPolicyResponse> findLatestPolicy() {
        return jdbcClient.sql("select " + COLUMNS + " from gap_policies order by gap_policy_revision_no desc limit 1")
                .query((rs, rowNum) -> toPolicy(rs))
                .optional();
    }

    /** revisionNo보다 새 개정 중 가장 최근 것 */
    public Optional<GapPolicyResponse> findLatestPolicyAfter(int revisionNo) {
        return jdbcClient.sql("select " + COLUMNS + """
                 from gap_policies where gap_policy_revision_no > :revisionNo
                order by gap_policy_revision_no desc limit 1
                """)
                .param("revisionNo", revisionNo)
                .query((rs, rowNum) -> toPolicy(rs))
                .optional();
    }

    /** 같은 번호가 동시에 들어오면 UNIQUE(gap_policy_revision_no)가 DuplicateKeyException을 낸다. */
    public long insert(NewGapPolicy policy) {
        return jdbcClient.sql("""
                insert into gap_policies (gap_policy_revision_no, gap_policy_rate_threshold,
                       gap_policy_amount_threshold, gap_policy_threshold_operator, gap_policy_exception_rules,
                       gap_policy_ping_rules, app_user_id, gap_policy_created_at)
                values (:revisionNo, :rate, :amount, :operator, cast(:exceptionRules as jsonb),
                        cast(:pingRules as jsonb), :appUserId, :createdAt)
                returning gap_policy_id
                """)
                .param("revisionNo", policy.revisionNo())
                .param("rate", policy.rateThreshold())
                .param("amount", policy.amountThreshold())
                .param("operator", policy.thresholdOperator())
                .param("exceptionRules", policy.exceptionRulesJson())
                .param("pingRules", policy.pingRulesJson())
                .param("appUserId", policy.appUserId())
                .param("createdAt", policy.createdAt())
                .query(Long.class)
                .single();
    }

    private GapPolicyResponse toPolicy(ResultSet rs) throws SQLException {
        return new GapPolicyResponse(
                rs.getLong("gap_policy_id"),
                rs.getInt("gap_policy_revision_no"),
                rs.getBigDecimal("gap_policy_rate_threshold"),
                rs.getBigDecimal("gap_policy_amount_threshold"),
                rs.getString("gap_policy_threshold_operator"),
                jsonMapper.readTree(rs.getString("exception_rules")),
                jsonMapper.readTree(rs.getString("ping_rules")),
                rs.getLong("app_user_id"),
                rs.getObject("gap_policy_created_at", OffsetDateTime.class));
    }
}
