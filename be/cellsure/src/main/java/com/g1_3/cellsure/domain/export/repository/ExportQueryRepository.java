package com.g1_3.cellsure.domain.export.repository;

import java.math.BigDecimal;
import java.util.List;
import java.util.Optional;

import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

/**
 * 승인본 내보내기(API-AG-08)에 필요한 원본 파일과 적재된 금액 칸을 읽는다.
 * SQL은 resources/mapper/export/ExportQueryRepository.xml에 있다(CELL-154).
 */
@Mapper
public interface ExportQueryRepository {

    /** 승인 사건이 가리키는 버전의 양식 범위와 업로드 원본. */
    record Source(String workflowScope, String storageKey, String originalName) {
    }

    /** 적재된 금액 한 칸. 원래 단위 값은 normalizedValue / unitMultiplier다. */
    record StoredCell(String sheet, String cell, BigDecimal normalizedValue, BigDecimal unitMultiplier) {
    }

    Optional<Source> findSource(@Param("id") long reviewEventId);

    /** 원본에 값이 있던 금액 칸만. 빈 칸(0으로 읽음)과 못 읽은 칸은 원본 그대로 둔다. */
    List<StoredCell> findCells(@Param("run") long parseRunId);
}
