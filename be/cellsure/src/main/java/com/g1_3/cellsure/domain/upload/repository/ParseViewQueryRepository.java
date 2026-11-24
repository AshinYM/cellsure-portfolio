package com.g1_3.cellsure.domain.upload.repository;

import java.util.Collection;
import java.util.List;
import java.util.Optional;

import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

import com.g1_3.cellsure.domain.upload.dto.DataRowResponse;
import com.g1_3.cellsure.domain.upload.dto.ReferenceCodeResponse;
import com.g1_3.cellsure.domain.upload.dto.SheetResponse;
import com.g1_3.cellsure.domain.upload.dto.TemplateResponse;
import com.g1_3.cellsure.domain.upload.dto.TemplateRevisionResponse;
import com.g1_3.cellsure.domain.version.dto.CellResponse;

/**
 * 양식 설정과 파싱 결과의 읽기 전용 조회(API-UP-01·02·04·05·06).
 * 적재는 파싱 domain(CELL-64·65)이 맡고, 여기서는 화면에 내보낼 행만 읽는다.
 * SQL은 resources/mapper/upload/ParseViewQueryRepository.xml에 있다(CELL-154).
 */
@Mapper
public interface ParseViewQueryRepository {

    List<TemplateResponse> findTemplates();

    Optional<TemplateResponse> findTemplate(@Param("id") long templateId);

    Optional<TemplateRevisionResponse> findTemplateRevision(@Param("id") long templateRevisionId);

    List<ReferenceCodeResponse> findReferenceCodes(@Param("id") long templateRevisionId);

    /** 처리 상태를 보여 주려고 실패한 실행도 포함해 가장 최근 실행을 고른다. */
    Optional<Long> findLatestParseRunId(@Param("id") long documentVersionId);

    List<SheetResponse> findSheets(@Param("parseRunId") long parseRunId, @Param("sheetId") Long versionSheetId);

    /** data_row_id 순서로 afterDataRowId 다음부터 limit개. limit이 null이면 끝까지 읽는다. */
    List<DataRowResponse> findRows(@Param("parseRunId") long parseRunId, @Param("sheetId") Long versionSheetId,
            @Param("after") Long afterDataRowId, @Param("limit") Integer limit);

    Optional<DataRowResponse> findRow(@Param("id") long dataRowId);

    default List<CellResponse> findCellsOfRows(long parseRunId, List<Long> dataRowIds) {
        if (dataRowIds.isEmpty()) {
            return List.of();
        }
        return selectCellsOfRows(parseRunId, dataRowIds);
    }

    /** 갭 분석·기여 조회가 가리키는 셀들(API-GP-04·05) */
    default List<CellResponse> findCellsByIds(Collection<Long> cellValueIds) {
        if (cellValueIds.isEmpty()) {
            return List.of();
        }
        return selectCellsByIds(cellValueIds);
    }

    default List<DataRowResponse> findRowsByIds(Collection<Long> dataRowIds) {
        if (dataRowIds.isEmpty()) {
            return List.of();
        }
        return selectRowsByIds(dataRowIds);
    }

    Optional<CellResponse> findCell(@Param("id") long cellValueId);

    /** findCellsOfRows가 빈 목록을 걸러 낸 뒤 부른다. 직접 부르지 않는다. */
    List<CellResponse> selectCellsOfRows(@Param("parseRunId") long parseRunId, @Param("rowIds") List<Long> dataRowIds);

    /** findCellsByIds가 빈 목록을 걸러 낸 뒤 부른다. 직접 부르지 않는다. */
    List<CellResponse> selectCellsByIds(@Param("ids") Collection<Long> cellValueIds);

    /** findRowsByIds가 빈 목록을 걸러 낸 뒤 부른다. 직접 부르지 않는다. */
    List<DataRowResponse> selectRowsByIds(@Param("ids") Collection<Long> dataRowIds);
}
