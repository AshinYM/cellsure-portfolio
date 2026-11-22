// [CELL-154 임시] MyBatis 전환 전 구현 사본. 동치 비교 테스트에만 쓰고 PR 전에 지운다.
package com.g1_3.cellsure.legacy;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Optional;

import org.springframework.jdbc.core.simple.JdbcClient;
import com.g1_3.cellsure.domain.gap.repository.*;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

import com.g1_3.cellsure.domain.gap.dto.GapPolicyResponse;
import com.g1_3.cellsure.domain.gap.dto.ParseIssueResponse;

/**
 * 갭 계산에 필요한 회차 정책과 확인 필요 칸을 읽기만 한다.
 * gap_policies·collection_cycles(설정·회차)와 parse_issues(파싱 검증)는 다른 작업 소관이라 엔티티를 만들지 않는다.
 */
public class LegacyGapContextQueryRepository {

    private final JdbcClient jdbcClient;
    private final JsonMapper jsonMapper;

    public LegacyGapContextQueryRepository(JdbcClient jdbcClient, JsonMapper jsonMapper) {
        this.jdbcClient = jdbcClient;
        this.jsonMapper = jsonMapper;
    }

    /** 갭 기준은 월 수집 회차 단위로 적용한다(FR-M2-11). 버전이 귀속된 회차의 정책을 읽는다. */
    public Optional<GapPolicyResponse> findPolicyForCycleTarget(Long cycleTargetId) {
        return jdbcClient.sql("""
                select p.gap_policy_id, p.gap_policy_revision_no, p.gap_policy_rate_threshold,
                       p.gap_policy_amount_threshold, p.gap_policy_threshold_operator,
                       p.gap_policy_exception_rules::text as exception_rules, p.gap_policy_ping_rules::text as ping_rules,
                       p.app_user_id, p.gap_policy_created_at
                from cycle_targets t
                join collection_cycles c on c.collection_cycle_id = t.collection_cycle_id
                join gap_policies p on p.gap_policy_id = c.gap_policy_id
                where t.cycle_target_id = :cycleTargetId
                """)
                .param("cycleTargetId", cycleTargetId)
                .query((rs, rowNum) -> toPolicy(rs))
                .optional();
    }

    /** 회차에 걸린 정책 */
    public Optional<GapPolicyResponse> findPolicyForCycle(Long collectionCycleId) {
        return jdbcClient.sql("""
                select p.gap_policy_id, p.gap_policy_revision_no, p.gap_policy_rate_threshold,
                       p.gap_policy_amount_threshold, p.gap_policy_threshold_operator,
                       p.gap_policy_exception_rules::text as exception_rules, p.gap_policy_ping_rules::text as ping_rules,
                       p.app_user_id, p.gap_policy_created_at
                from collection_cycles c
                join gap_policies p on p.gap_policy_id = c.gap_policy_id
                where c.collection_cycle_id = :collectionCycleId
                """)
                .param("collectionCycleId", collectionCycleId)
                .query((rs, rowNum) -> toPolicy(rs))
                .optional();
    }

    public List<ParseIssueResponse> findIssues(Long parseRunId) {
        return jdbcClient.sql("""
                select parse_issue_id, current_parse_run_id, version_sheet_id, parse_issue_source_range,
                       parse_issue_issue_type, parse_issue_severity, parse_issue_detail::text as detail,
                       baseline_parse_run_id
                from parse_issues where current_parse_run_id = :parseRunId
                order by parse_issue_id
                """)
                .param("parseRunId", parseRunId)
                .query((rs, rowNum) -> new ParseIssueResponse(
                        rs.getLong("parse_issue_id"),
                        rs.getLong("current_parse_run_id"),
                        rs.getObject("version_sheet_id", Long.class),
                        rs.getString("parse_issue_source_range"),
                        rs.getString("parse_issue_issue_type"),
                        rs.getString("parse_issue_severity"),
                        json(rs.getString("detail")),
                        rs.getObject("baseline_parse_run_id", Long.class)))
                .list();
    }

    private GapPolicyResponse toPolicy(ResultSet rs) throws SQLException {
        return new GapPolicyResponse(
                rs.getLong("gap_policy_id"),
                rs.getInt("gap_policy_revision_no"),
                rs.getBigDecimal("gap_policy_rate_threshold"),
                rs.getBigDecimal("gap_policy_amount_threshold"),
                rs.getString("gap_policy_threshold_operator"),
                json(rs.getString("exception_rules")),
                json(rs.getString("ping_rules")),
                rs.getLong("app_user_id"),
                rs.getObject("gap_policy_created_at", OffsetDateTime.class));
    }

    private JsonNode json(String value) {
        return value == null ? null : jsonMapper.readTree(value);
    }
}
