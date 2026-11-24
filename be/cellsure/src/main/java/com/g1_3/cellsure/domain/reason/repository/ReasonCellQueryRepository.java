package com.g1_3.cellsure.domain.reason.repository;

import java.util.Collection;
import java.util.List;

import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

import com.g1_3.cellsure.domain.reason.service.ReasonCell;

/**
 * gap_cells와 파싱 결과(parse_runs·cell_values·data_rows)를 읽기만 한다.
 * SQL은 resources/mapper/reason/ReasonCellQueryRepository.xml에 있다(CELL-154).
 */
@Mapper
public interface ReasonCellQueryRepository {

    /** 없는 ID는 결과에서 빠진다. */
    default List<ReasonCell> findCells(Collection<Long> gapCellIds) {
        if (gapCellIds.isEmpty()) {
            return List.of();
        }
        return selectCells(gapCellIds);
    }

    /** findCells가 빈 목록을 걸러 낸 뒤 부른다. 직접 부르지 않는다. */
    List<ReasonCell> selectCells(@Param("gapCellIds") Collection<Long> gapCellIds);
}
