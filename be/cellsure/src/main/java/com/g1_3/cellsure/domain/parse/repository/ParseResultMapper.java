package com.g1_3.cellsure.domain.parse.repository;

import java.time.OffsetDateTime;
import java.util.Collection;
import java.util.List;
import java.util.Optional;

import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

import com.g1_3.cellsure.domain.parse.repository.ParseResultRepository.NewCellValue;
import com.g1_3.cellsure.domain.parse.repository.ParseResultRepository.VersionMonth;

/**
 * 파싱 결과 적재 SQL(CELL-154). JSON 변환·묶음 나누기 같은 자바 쪽 일은 ParseResultRepository가 하고 여기는 SQL만 둔다.
 * SQL은 resources/mapper/parse/ParseResultMapper.xml에 있다.
 */
@Mapper
interface ParseResultMapper {

    Optional<VersionMonth> findVersion(@Param("id") long documentVersionId);

    Optional<String> findMappingRules(@Param("id") long templateRevisionId);

    List<OrganizationKey> findOrganizationIds(@Param("keys") Collection<String> keys);

    record OrganizationKey(String organizationKey, Long organizationId) {
    }

    long insertParseRun(@Param("versionId") long documentVersionId, @Param("revisionId") long templateRevisionId,
            @Param("parserVersion") String parserVersion, @Param("status") String status,
            @Param("candidate") int candidateCellCount, @Param("recognized") int recognizedCellCount,
            @Param("startedAt") OffsetDateTime startedAt, @Param("completedAt") OffsetDateTime completedAt);

    long insertVersionSheet(@Param("parseRunId") long parseRunId, @Param("name") String sheetName,
            @Param("order") int sheetOrder, @Param("role") String sheetRole, @Param("snapshot") String snapshotJson);

    long insertDataRow(@Param("parseRunId") long parseRunId, @Param("sheetId") long versionSheetId,
            @Param("organizationId") Long organizationId, @Param("sourceRow") int sourceRow,
            @Param("businessKey") String businessKey, @Param("accountKey") String accountKey,
            @Param("rowRole") String rowRole, @Param("dimensions") String dimensionsJson);

    /** 여러 칸을 한 문장으로 넣는다. 호출하는 쪽이 비어 있지 않게, 파라미터 한도를 넘지 않게 나눠 넘긴다. */
    void insertCellValues(@Param("parseRunId") long parseRunId, @Param("cells") List<NewCellValue> cells);

    /** 확정값 변동 한 칸(시트는 새 제출 줄에서 찾는다). detail은 JSON 문자열이다. */
    record IssueRow(Long dataRowId, Long versionSheetId, String sourceRange, String issueType, String severity,
            String detailJson) {
    }

    void insertConfirmedValueChanges(@Param("currentRun") long currentParseRunId,
            @Param("baselineRun") long baselineParseRunId, @Param("type") String issueType,
            @Param("changes") List<IssueRow> changes);

    void insertParseIssues(@Param("parseRunId") long parseRunId, @Param("issues") List<IssueRow> issues);
}
