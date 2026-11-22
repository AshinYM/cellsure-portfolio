// [CELL-154 임시] MyBatis 전환 전 구현 사본. 동치 비교 테스트에만 쓰고 PR 전에 지운다.
package com.g1_3.cellsure.legacy;

import java.math.BigDecimal;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.util.Collection;
import java.util.List;
import java.util.Optional;

import org.springframework.jdbc.core.simple.JdbcClient;
import com.g1_3.cellsure.domain.upload.repository.*;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

import com.g1_3.cellsure.domain.upload.dto.DataRowResponse;
import com.g1_3.cellsure.domain.upload.dto.ReferenceCodeResponse;
import com.g1_3.cellsure.domain.upload.dto.SheetResponse;
import com.g1_3.cellsure.domain.upload.dto.TemplateResponse;
import com.g1_3.cellsure.domain.upload.dto.TemplateRevisionResponse;
import com.g1_3.cellsure.domain.version.dto.CellResponse;

/**
 * 양식 설정과 파싱 결과의 읽기 전용 조회(API-UP-01·02·04·05·06).
 * 적재는 파싱 domain(CELL-64·65)이 맡고, 여기서는 화면에 내보낼 행만 읽는다.
 */
public class LegacyParseViewQueryRepository {

    private static final String CELL_COLUMNS = """
            cell_value_id, parse_run_id, data_row_id, cell_value_source_cell, cell_value_period_start,
            cell_value_period_end, cell_value_period_kind, cell_value_value_type, cell_value_value_kind,
            cell_value_unit_code, cell_value_normalized_value, cell_value_raw_value, cell_value_unit_multiplier,
            cell_value_recognition_status
            """;
    private static final String ROW_COLUMNS = """
            data_row_id, parse_run_id, version_sheet_id, organization_id, data_row_source_row,
            data_row_business_key, data_row_account_key, data_row_account_path, data_row_row_role,
            data_row_dimensions::text as dimensions, data_row_calculation_basis
            """;
    private static final String TEMPLATE_COLUMNS = """
            template_id, template_key, template_name, template_subject_kind, template_active,
            template_workflow_scope, template_updated_at, template_row_version
            """;

    private final JdbcClient jdbcClient;
    private final JsonMapper jsonMapper;

    public LegacyParseViewQueryRepository(JdbcClient jdbcClient, JsonMapper jsonMapper) {
        this.jdbcClient = jdbcClient;
        this.jsonMapper = jsonMapper;
    }

    public List<TemplateResponse> findTemplates() {
        return jdbcClient.sql("select " + TEMPLATE_COLUMNS + " from templates order by template_id")
                .query((rs, rowNum) -> toTemplate(rs))
                .list();
    }

    public Optional<TemplateResponse> findTemplate(long templateId) {
        return jdbcClient.sql("select " + TEMPLATE_COLUMNS + " from templates where template_id = :id")
                .param("id", templateId)
                .query((rs, rowNum) -> toTemplate(rs))
                .optional();
    }

    public Optional<TemplateRevisionResponse> findTemplateRevision(long templateRevisionId) {
        return jdbcClient.sql("""
                select template_revision_id, template_id, template_revision_revision_no,
                       template_revision_mapping_rules::text as mapping_rules, template_revision_status,
                       confirmed_by_app_user_id, template_revision_confirmed_at,
                       template_revision_gap_error_rules::text as gap_error_rules, created_by_app_user_id,
                       template_revision_created_at
                from template_revisions where template_revision_id = :id
                """)
                .param("id", templateRevisionId)
                .query((rs, rowNum) -> new TemplateRevisionResponse(
                        rs.getLong("template_revision_id"),
                        rs.getLong("template_id"),
                        rs.getInt("template_revision_revision_no"),
                        json(rs.getString("mapping_rules")),
                        rs.getString("template_revision_status"),
                        rs.getObject("confirmed_by_app_user_id", Long.class),
                        rs.getObject("template_revision_confirmed_at", OffsetDateTime.class),
                        json(rs.getString("gap_error_rules")),
                        rs.getLong("created_by_app_user_id"),
                        rs.getObject("template_revision_created_at", OffsetDateTime.class)))
                .optional();
    }

    public List<ReferenceCodeResponse> findReferenceCodes(long templateRevisionId) {
        return jdbcClient.sql("""
                select reference_code_id, template_revision_id, reference_code_code_kind, reference_code_code_value,
                       reference_code_label, parent_reference_code_id, reference_code_attributes::text as attributes
                from reference_codes where template_revision_id = :id
                order by reference_code_code_kind, reference_code_id
                """)
                .param("id", templateRevisionId)
                .query((rs, rowNum) -> new ReferenceCodeResponse(
                        rs.getLong("reference_code_id"),
                        rs.getLong("template_revision_id"),
                        rs.getString("reference_code_code_kind"),
                        rs.getString("reference_code_code_value"),
                        rs.getString("reference_code_label"),
                        rs.getObject("parent_reference_code_id", Long.class),
                        json(rs.getString("attributes"))))
                .list();
    }

    /** 처리 상태를 보여 주려고 실패한 실행도 포함해 가장 최근 실행을 고른다. */
    public Optional<Long> findLatestParseRunId(long documentVersionId) {
        return jdbcClient.sql("""
                select parse_run_id from parse_runs where document_version_id = :id
                order by parse_run_id desc limit 1
                """)
                .param("id", documentVersionId)
                .query(Long.class)
                .optional();
    }

    public List<SheetResponse> findSheets(long parseRunId, Long versionSheetId) {
        String sql = """
                select version_sheet_id, parse_run_id, version_sheet_sheet_name, version_sheet_sheet_order,
                       version_sheet_sheet_role, version_sheet_layout_snapshot::text as layout
                from version_sheets where parse_run_id = :parseRunId
                """ + (versionSheetId == null ? "" : " and version_sheet_id = :sheetId")
                + " order by version_sheet_sheet_order";
        JdbcClient.StatementSpec statement = jdbcClient.sql(sql).param("parseRunId", parseRunId);
        if (versionSheetId != null) {
            statement = statement.param("sheetId", versionSheetId);
        }
        return statement.query((rs, rowNum) -> new SheetResponse(
                        rs.getLong("version_sheet_id"),
                        rs.getLong("parse_run_id"),
                        rs.getString("version_sheet_sheet_name"),
                        rs.getInt("version_sheet_sheet_order"),
                        rs.getString("version_sheet_sheet_role"),
                        json(rs.getString("layout"))))
                .list();
    }

    /** data_row_id 순서로 afterDataRowId 다음부터 limit개. limit이 null이면 끝까지 읽는다. */
    public List<DataRowResponse> findRows(long parseRunId, Long versionSheetId, Long afterDataRowId,
            Integer limit) {
        StringBuilder sql = new StringBuilder("select " + ROW_COLUMNS + " from data_rows where parse_run_id = :parseRunId");
        if (versionSheetId != null) {
            sql.append(" and version_sheet_id = :sheetId");
        }
        if (afterDataRowId != null) {
            sql.append(" and data_row_id > :after");
        }
        sql.append(" order by data_row_id");
        if (limit != null) {
            sql.append(" limit :limit");
        }
        JdbcClient.StatementSpec statement = jdbcClient.sql(sql.toString()).param("parseRunId", parseRunId);
        if (versionSheetId != null) {
            statement = statement.param("sheetId", versionSheetId);
        }
        if (afterDataRowId != null) {
            statement = statement.param("after", afterDataRowId);
        }
        if (limit != null) {
            statement = statement.param("limit", limit);
        }
        return statement.query((rs, rowNum) -> toRow(rs)).list();
    }

    public Optional<DataRowResponse> findRow(long dataRowId) {
        return jdbcClient.sql("select " + ROW_COLUMNS + " from data_rows where data_row_id = :id")
                .param("id", dataRowId)
                .query((rs, rowNum) -> toRow(rs))
                .optional();
    }

    public List<CellResponse> findCellsOfRows(long parseRunId, List<Long> dataRowIds) {
        if (dataRowIds.isEmpty()) {
            return List.of();
        }
        return jdbcClient.sql("select " + CELL_COLUMNS + """
                 from cell_values where parse_run_id = :parseRunId and data_row_id in (:rowIds)
                order by data_row_id, cell_value_id
                """)
                .param("parseRunId", parseRunId)
                .param("rowIds", dataRowIds)
                .query((rs, rowNum) -> toCell(rs))
                .list();
    }

    /** 갭 분석·기여 조회가 가리키는 셀들(API-GP-04·05) */
    public List<CellResponse> findCellsByIds(Collection<Long> cellValueIds) {
        if (cellValueIds.isEmpty()) {
            return List.of();
        }
        return jdbcClient.sql("select " + CELL_COLUMNS + " from cell_values where cell_value_id in (:ids) order by cell_value_id")
                .param("ids", List.copyOf(cellValueIds))
                .query((rs, rowNum) -> toCell(rs))
                .list();
    }

    public List<DataRowResponse> findRowsByIds(Collection<Long> dataRowIds) {
        if (dataRowIds.isEmpty()) {
            return List.of();
        }
        return jdbcClient.sql("select " + ROW_COLUMNS + " from data_rows where data_row_id in (:ids) order by data_row_id")
                .param("ids", List.copyOf(dataRowIds))
                .query((rs, rowNum) -> toRow(rs))
                .list();
    }

    public Optional<CellResponse> findCell(long cellValueId) {
        return jdbcClient.sql("select " + CELL_COLUMNS + " from cell_values where cell_value_id = :id")
                .param("id", cellValueId)
                .query((rs, rowNum) -> toCell(rs))
                .optional();
    }

    private static TemplateResponse toTemplate(ResultSet rs) throws SQLException {
        return new TemplateResponse(
                rs.getLong("template_id"),
                rs.getString("template_key"),
                rs.getString("template_name"),
                rs.getString("template_subject_kind"),
                rs.getBoolean("template_active"),
                rs.getString("template_workflow_scope"),
                rs.getObject("template_updated_at", OffsetDateTime.class),
                rs.getInt("template_row_version"));
    }

    private DataRowResponse toRow(ResultSet rs) throws SQLException {
        return new DataRowResponse(
                rs.getLong("data_row_id"),
                rs.getLong("parse_run_id"),
                rs.getLong("version_sheet_id"),
                rs.getObject("organization_id", Long.class),
                rs.getInt("data_row_source_row"),
                rs.getString("data_row_business_key"),
                rs.getString("data_row_account_key"),
                rs.getString("data_row_account_path"),
                rs.getString("data_row_row_role"),
                json(rs.getString("dimensions")),
                rs.getString("data_row_calculation_basis"));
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
                rs.getObject("cell_value_normalized_value", BigDecimal.class),
                rs.getString("cell_value_raw_value"),
                rs.getObject("cell_value_unit_multiplier", BigDecimal.class),
                rs.getString("cell_value_recognition_status"));
    }

    private JsonNode json(String value) {
        return value == null ? null : jsonMapper.readTree(value);
    }
}
