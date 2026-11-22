package com.g1_3.cellsure.domain.parse.repository;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.util.Collection;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.function.Consumer;
import java.util.stream.Collectors;

import org.springframework.stereotype.Repository;

import com.g1_3.cellsure.domain.parse.model.ParseWarningCode;
import com.g1_3.cellsure.domain.parse.model.SheetDisplay;
import com.g1_3.cellsure.domain.parse.repository.ParseResultMapper.IssueRow;
import com.g1_3.cellsure.domain.parse.repository.ParseResultMapper.OrganizationKey;

import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ObjectNode;

/**
 * 파싱 결과(parse_runs·version_sheets·data_rows·cell_values·parse_issues)를 쓴다(CELL-65·76).
 * 읽는 쪽(ParsedDataQueryRepository 등)과 같이 엔티티 없이 필요한 컬럼만 다룬다.
 * SQL은 ParseResultMapper(XML)에 두고, 여기서는 JSON 변환과 대량 적재 나누기만 한다(CELL-154).
 */
@Repository
public class ParseResultRepository {

    /**
     * 다중 VALUES 한 문장에 넣는 최대 행 수. 칸 한 행이 파라미터 13개라 PostgreSQL JDBC 한도(32,767개) 안에 들게 한다.
     */
    static final int ROWS_PER_STATEMENT = 1_000;

    private final ParseResultMapper mapper;
    private final JsonMapper jsonMapper;

    public ParseResultRepository(ParseResultMapper mapper, JsonMapper jsonMapper) {
        this.mapper = mapper;
        this.jsonMapper = jsonMapper;
    }

    /** 버전의 실적 마지막 월(1~12). 버전이 없으면 비어 있고, 월이 없으면 null을 담는다. */
    public Optional<VersionMonth> findVersion(long documentVersionId) {
        return mapper.findVersion(documentVersionId);
    }

    public record VersionMonth(Integer actualThroughMonth) {
    }

    public Optional<String> findMappingRules(long templateRevisionId) {
        return mapper.findMappingRules(templateRevisionId);
    }

    /** organization_key → organization_id. 없는 키는 결과에 없다. */
    public Map<String, Long> findOrganizationIds(Collection<String> keys) {
        if (keys.isEmpty()) {
            return Map.of();
        }
        return mapper.findOrganizationIds(keys).stream()
                .collect(Collectors.toUnmodifiableMap(OrganizationKey::organizationKey, OrganizationKey::organizationId));
    }

    public long insertParseRun(long documentVersionId, long templateRevisionId, String parserVersion, String status,
            int candidateCellCount, int recognizedCellCount, OffsetDateTime startedAt, OffsetDateTime completedAt) {
        return mapper.insertParseRun(documentVersionId, templateRevisionId, parserVersion, status, candidateCellCount,
                recognizedCellCount, startedAt, completedAt);
    }

    /**
     * 스냅샷은 그 시트를 읽은 양식 설정에 화면용 격자 모양(columns·header_rows·labels·auto_filled)을 더한 것이다.
     * 두 쪽 키는 겹치지 않는다(양식 설정은 sheet·block_row·template_key 등).
     */
    public long insertVersionSheet(long parseRunId, String sheetName, int sheetOrder, String sheetRole,
            Object layout, SheetDisplay display) {
        ObjectNode layoutSnapshot = layout == null ? jsonMapper.createObjectNode() : jsonMapper.valueToTree(layout);
        layoutSnapshot.setAll((ObjectNode) jsonMapper.valueToTree(display));
        return mapper.insertVersionSheet(parseRunId, sheetName, sheetOrder, sheetRole,
                jsonMapper.writeValueAsString(layoutSnapshot));
    }

    public record NewDataRow(long versionSheetId, Long organizationId, int sourceRow, String businessKey,
            String accountKey, String rowRole, Map<String, String> dimensions) {
    }

    public long insertDataRow(long parseRunId, NewDataRow row) {
        return mapper.insertDataRow(parseRunId, row.versionSheetId(), row.organizationId(), row.sourceRow(),
                row.businessKey(), row.accountKey(), row.rowRole(), jsonMapper.writeValueAsString(row.dimensions()));
    }

    public record NewCellValue(long dataRowId, String sourceCell, LocalDate periodStart, LocalDate periodEnd,
            String periodKind, String valueType, String valueKind, String unitCode, BigDecimal normalizedValue,
            String rawValue, BigDecimal unitMultiplier, String recognitionStatus) {
    }

    /** 한 파일의 칸은 수만 개가 될 수 있어 묶어서 넣는다. */
    public void insertCellValues(long parseRunId, List<NewCellValue> cells) {
        inChunks(cells, chunk -> mapper.insertCellValues(parseRunId, chunk));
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
        List<IssueRow> rows = changes.stream()
                .map(change -> new IssueRow(change.dataRowId(), null, change.sourceRange(), null, null,
                        jsonMapper.writeValueAsString(change.detail())))
                .toList();
        inChunks(rows, chunk -> mapper.insertConfirmedValueChanges(currentParseRunId, baselineParseRunId,
                ParseWarningCode.CONFIRMED_VALUE_CHANGED.name(), chunk));
    }

    public record NewParseIssue(Long versionSheetId, String sourceRange, String issueType, String severity,
            Map<String, String> detail) {
    }

    public void insertParseIssues(long parseRunId, List<NewParseIssue> issues) {
        List<IssueRow> rows = issues.stream()
                .map(issue -> new IssueRow(null, issue.versionSheetId(), issue.sourceRange(), issue.issueType(),
                        issue.severity(), jsonMapper.writeValueAsString(issue.detail())))
                .toList();
        inChunks(rows, chunk -> mapper.insertParseIssues(parseRunId, chunk));
    }

    /** 빈 목록은 넣지 않고(다중 VALUES가 비면 SQL 오류), 긴 목록은 ROWS_PER_STATEMENT씩 순서대로 넣는다. */
    private static <T> void inChunks(List<T> rows, Consumer<List<T>> insert) {
        for (int from = 0; from < rows.size(); from += ROWS_PER_STATEMENT) {
            insert.accept(rows.subList(from, Math.min(from + ROWS_PER_STATEMENT, rows.size())));
        }
    }
}
