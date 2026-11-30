package com.g1_3.cellsure.domain.version.repository;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.YearMonth;
import java.util.Collection;
import java.util.List;
import java.util.Optional;

import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

import com.g1_3.cellsure.domain.version.dto.CellResponse;
import com.g1_3.cellsure.domain.version.dto.ParseRunResponse;
import com.g1_3.cellsure.domain.version.service.ComparableCell;

/**
 * 파서가 적재한 parse_runs·data_rows·cell_values를 읽기만 한다.
 * 적재·엔티티는 파싱 domain 소관이라 여기서는 필요한 컬럼만 조회한다.
 * SQL은 resources/mapper/version/ParsedDataQueryRepository.xml에 있다(CELL-154).
 */
@Mapper
public interface ParsedDataQueryRepository {

    /** 버전을 다시 파싱했을 수 있어서 가장 최근에 성공한 실행을 쓴다. */
    Optional<Long> findLatestSucceededParseRunId(@Param("documentVersionId") Long documentVersionId);

    /** 여러 버전의 가장 최근 성공 실행. 성공한 실행이 없는 버전은 빠진다. 빈 목록은 넘기지 않는다. */
    List<VersionParseRun> findLatestSucceededParseRunIds(
            @Param("documentVersionIds") Collection<Long> documentVersionIds);

    record VersionParseRun(Long documentVersionId, Long parseRunId) {
    }

    Optional<ParseRunResponse> findParseRun(@Param("parseRunId") Long parseRunId);

    /** 이 실행을 현재로 둔 갭 비교가 저장됐는지(갭 계산이 끝났는지). */
    boolean hasGapComparison(@Param("parseRunId") Long parseRunId);

    /** 이 실행의 갭 비교(계획 대비·추정 변경)에서 기준을 넘은 갭 셀 ID, 오름차순. */
    List<Long> findExceedingGapCellIds(@Param("parseRunId") Long parseRunId);

    /**
     * 한 실행의 셀과 그 행의 의미 키. accountKey·month가 null이면 거르지 않는다.
     * month는 그 달 한 달을 기간으로 갖는 칸만 고른다.
     */
    default List<ComparableCell> findCells(Long parseRunId, String accountKey, YearMonth month) {
        return selectCells(parseRunId, accountKey, month == null ? null : month.atDay(1),
                month == null ? null : month.atEndOfMonth()).stream().map(KeyedCellRow::toComparableCell).toList();
    }

    /**
     * 셀 한 칸과 그 줄 키를 평평하게 받은 행. ComparableCell을 중첩 매핑(nested resultMap)으로 바로 만들면
     * MyBatis가 고유 ID가 없는 바깥 객체를 줄 키로 합쳐 한 줄의 여러 칸 중 하나만 남긴다. 그래서 평평하게 받아 조립한다.
     */
    record KeyedCellRow(String dataRowBusinessKey, Long cellValueId, Long parseRunId, Long dataRowId,
            String cellValueSourceCell, LocalDate cellValuePeriodStart, LocalDate cellValuePeriodEnd,
            String cellValuePeriodKind, String cellValueValueType, String cellValueValueKind, String cellValueUnitCode,
            BigDecimal cellValueNormalizedValue, String cellValueRawValue, BigDecimal cellValueUnitMultiplier,
            String cellValueRecognitionStatus) {

        ComparableCell toComparableCell() {
            return new ComparableCell(dataRowBusinessKey, new CellResponse(cellValueId, parseRunId, dataRowId,
                    cellValueSourceCell, cellValuePeriodStart, cellValuePeriodEnd, cellValuePeriodKind,
                    cellValueValueType, cellValueValueKind, cellValueUnitCode, cellValueNormalizedValue,
                    cellValueRawValue, cellValueUnitMultiplier, cellValueRecognitionStatus));
        }
    }

    /** findCells가 월을 첫날·끝날로 바꿔 부른다. 직접 부르지 않는다. */
    List<KeyedCellRow> selectCells(@Param("parseRunId") Long parseRunId, @Param("accountKey") String accountKey,
            @Param("monthStart") LocalDate monthStart, @Param("monthEnd") LocalDate monthEnd);
}
