// [CELL-154 임시] MyBatis 전환 전 구현 사본. 동치 비교 테스트에만 쓰고 PR 전에 지운다.
package com.g1_3.cellsure.legacy;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.util.Collection;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.stream.Collectors;

import org.springframework.jdbc.core.namedparam.MapSqlParameterSource;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.jdbc.core.simple.JdbcClient;
import com.g1_3.cellsure.domain.parse.repository.*;

import com.g1_3.cellsure.domain.parse.model.ParseWarningCode;
import com.g1_3.cellsure.domain.parse.model.SheetDisplay;

import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ObjectNode;

/**
 * 파싱 결과(parse_runs·version_sheets·data_rows·cell_values·parse_issues)를 쓴다(CELL-65·76).
 * 읽는 쪽(ParsedDataQueryRepository 등)과 같이 엔티티 없이 필요한 컬럼만 다룬다.
 */
public class LegacyParseResultRepository {

    private final JdbcClient jdbcClient;
    private final NamedParameterJdbcTemplate namedJdbc;
    private final JsonMapper jsonMapper;

    public LegacyParseResultRepository(JdbcClient jdbcClient, NamedParameterJdbcTemplate namedJdbc, JsonMapper jsonMapper) {
        this.jdbcClient = jdbcClient;
        this.namedJdbc = namedJdbc;
        this.jsonMapper = jsonMapper;
    }

    /** 버전의 실적 마지막 월(1~12). 버전이 없으면 비어 있고, 월이 없으면 null을 담는다. */
    public Optional<VersionMonth> findVersion(long documentVersionId) {
        return jdbcClient.sql("""
                select document_version_actual_through_month from document_versions
                where document_version_id = :id
                """)
                .param("id", documentVersionId)
                .query((rs, rowNum) -> new VersionMonth(rs.getObject(1, Integer.class)))
                .optional();
    }

    public record VersionMonth(Integer actualThroughMonth) {
    }

    public Optional<String> findMappingRules(long templateRevisionId) {
        return jdbcClient.sql("""
                select template_revision_mapping_rules::text from template_revisions
                where template_revision_id = :id
                """)
                .param("id", templateRevisionId)
                .query(String.class)
                .optional();
    }

    /** organization_key → organization_id. 없는 키는 결과에 없다. */
    public Map<String, Long> findOrganizationIds(Collection<String> keys) {
        if (keys.isEmpty()) {
            return Map.of();
        }
        return jdbcClient.sql("select organization_key, organization_id from organizations where organization_key in (:keys)")
                .param("keys", keys)
                .query((rs, rowNum) -> Map.entry(rs.getString(1), rs.getLong(2)))
                .list().stream()
                .collect(Collectors.toUnmodifiableMap(Map.Entry::getKey, Map.Entry::getValue));
    }

    public long insertParseRun(long documentVersionId, long templateRevisionId, String parserVersion, String status,
            int candidateCellCount, int recognizedCellCount, OffsetDateTime startedAt, OffsetDateTime completedAt) {
        return jdbcClient.sql("""
                insert into parse_runs (document_version_id, template_revision_id, parse_run_parser_version,
                    parse_run_status, parse_run_candidate_cell_count, parse_run_recognized_cell_count,
                    parse_run_started_at, parse_run_completed_at)
                values (:versionId, :revisionId, :parserVersion, :status, :candidate, :recognized, :startedAt, :completedAt)
                returning parse_run_id
                """)
                .param("versionId", documentVersionId)
                .param("revisionId", templateRevisionId)
                .param("parserVersion", parserVersion)
                .param("status", status)
                .param("candidate", candidateCellCount)
                .param("recognized", recognizedCellCount)
                .param("startedAt", startedAt)
                .param("completedAt", completedAt)
                .query(Long.class)
                .single();
    }

    /**
     * 스냅샷은 그 시트를 읽은 양식 설정에 화면용 격자 모양(columns·header_rows·labels·auto_filled)을 더한 것이다.
     * 두 쪽 키는 겹치지 않는다(양식 설정은 sheet·block_row·template_key 등).
     */
    public long insertVersionSheet(long parseRunId, String sheetName, int sheetOrder, String sheetRole,
            Object layout, SheetDisplay display) {
        ObjectNode layoutSnapshot = layout == null ? jsonMapper.createObjectNode() : jsonMapper.valueToTree(layout);
        layoutSnapshot.setAll((ObjectNode) jsonMapper.valueToTree(display));
        return jdbcClient.sql("""
                insert into version_sheets (parse_run_id, version_sheet_sheet_name, version_sheet_sheet_order,
                    version_sheet_sheet_role, version_sheet_layout_snapshot)
                values (:parseRunId, :name, :order, :role, cast(:snapshot as jsonb))
                returning version_sheet_id
                """)
                .param("parseRunId", parseRunId)
                .param("name", sheetName)
                .param("order", sheetOrder)
                .param("role", sheetRole)
                .param("snapshot", jsonMapper.writeValueAsString(layoutSnapshot))
                .query(Long.class)
                .single();
    }

    public record NewDataRow(long versionSheetId, Long organizationId, int sourceRow, String businessKey,
            String accountKey, String rowRole, Map<String, String> dimensions) {
    }

    public long insertDataRow(long parseRunId, NewDataRow row) {
        return jdbcClient.sql("""
                insert into data_rows (parse_run_id, version_sheet_id, organization_id, data_row_source_row,
                    data_row_business_key, data_row_account_key, data_row_row_role, data_row_dimensions)
                values (:parseRunId, :sheetId, :organizationId, :sourceRow, :businessKey, :accountKey, :rowRole,
                    cast(:dimensions as jsonb))
                returning data_row_id
                """)
                .param("parseRunId", parseRunId)
                .param("sheetId", row.versionSheetId())
                .param("organizationId", row.organizationId())
                .param("sourceRow", row.sourceRow())
                .param("businessKey", row.businessKey())
                .param("accountKey", row.accountKey())
                .param("rowRole", row.rowRole())
                .param("dimensions", jsonMapper.writeValueAsString(row.dimensions()))
                .query(Long.class)
                .single();
    }

    public record NewCellValue(long dataRowId, String sourceCell, LocalDate periodStart, LocalDate periodEnd,
            String periodKind, String valueType, String valueKind, String unitCode, BigDecimal normalizedValue,
            String rawValue, BigDecimal unitMultiplier, String recognitionStatus) {
    }

    /** 한 파일의 칸은 수만 개가 될 수 있어 한 번에 묶어 넣는다. */
    public void insertCellValues(long parseRunId, List<NewCellValue> cells) {
        MapSqlParameterSource[] batch = cells.stream().map(cell -> new MapSqlParameterSource()
                .addValue("parseRunId", parseRunId)
                .addValue("dataRowId", cell.dataRowId())
                .addValue("sourceCell", cell.sourceCell())
                .addValue("periodStart", cell.periodStart())
                .addValue("periodEnd", cell.periodEnd())
                .addValue("periodKind", cell.periodKind())
                .addValue("valueType", cell.valueType())
                .addValue("valueKind", cell.valueKind())
                .addValue("unitCode", cell.unitCode())
                .addValue("normalized", cell.normalizedValue())
                .addValue("raw", cell.rawValue())
                .addValue("multiplier", cell.unitMultiplier())
                .addValue("status", cell.recognitionStatus()))
                .toArray(MapSqlParameterSource[]::new);
        namedJdbc.batchUpdate("""
                insert into cell_values (parse_run_id, data_row_id, cell_value_source_cell, cell_value_period_start,
                    cell_value_period_end, cell_value_period_kind, cell_value_value_type, cell_value_value_kind,
                    cell_value_unit_code, cell_value_normalized_value, cell_value_raw_value, cell_value_unit_multiplier,
                    cell_value_recognition_status)
                values (:parseRunId, :dataRowId, :sourceCell, :periodStart, :periodEnd, :periodKind, :valueType,
                    :valueKind, :unitCode, :normalized, :raw, :multiplier, :status)
                """, batch);
    }

    /** 승인본과 달라진 확정값 칸. 시트는 새 제출 줄(data_rows)에서 찾는다. */
    public record ConfirmedValueChange(long dataRowId, String sourceRange, Map<String, String> detail) {

        public ConfirmedValueChange {
            detail = Map.copyOf(detail);
        }
    }

    /** 확정값 변동을 확인 필요(WARNING)로 남긴다. baseline_parse_run_id는 비교한 승인본의 실행이다(CELL-89). */
    public void insertConfirmedValueChanges(long currentParseRunId, long baselineParseRunId,
            List<ConfirmedValueChange> changes) {
        MapSqlParameterSource[] batch = changes.stream().map(change -> new MapSqlParameterSource()
                .addValue("currentRun", currentParseRunId)
                .addValue("baselineRun", baselineParseRunId)
                .addValue("dataRowId", change.dataRowId())
                .addValue("range", change.sourceRange())
                .addValue("type", ParseWarningCode.CONFIRMED_VALUE_CHANGED.name())
                .addValue("detail", jsonMapper.writeValueAsString(change.detail())))
                .toArray(MapSqlParameterSource[]::new);
        namedJdbc.batchUpdate("""
                insert into parse_issues (current_parse_run_id, version_sheet_id, parse_issue_source_range,
                    parse_issue_issue_type, parse_issue_severity, parse_issue_detail, baseline_parse_run_id)
                select :currentRun, r.version_sheet_id, :range, :type, 'WARNING', cast(:detail as jsonb), :baselineRun
                from data_rows r where r.data_row_id = :dataRowId
                """, batch);
    }

    public record NewParseIssue(Long versionSheetId, String sourceRange, String issueType, String severity,
            Map<String, String> detail) {
    }

    public void insertParseIssues(long parseRunId, List<NewParseIssue> issues) {
        MapSqlParameterSource[] batch = issues.stream().map(issue -> new MapSqlParameterSource()
                .addValue("parseRunId", parseRunId)
                .addValue("sheetId", issue.versionSheetId())
                .addValue("range", issue.sourceRange())
                .addValue("type", issue.issueType())
                .addValue("severity", issue.severity())
                .addValue("detail", jsonMapper.writeValueAsString(issue.detail())))
                .toArray(MapSqlParameterSource[]::new);
        namedJdbc.batchUpdate("""
                insert into parse_issues (current_parse_run_id, version_sheet_id, parse_issue_source_range,
                    parse_issue_issue_type, parse_issue_severity, parse_issue_detail)
                values (:parseRunId, :sheetId, :range, :type, :severity, cast(:detail as jsonb))
                """, batch);
    }
}
