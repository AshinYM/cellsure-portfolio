package com.g1_3.cellsure.domain.aggregate.repository;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.time.YearMonth;
import java.util.List;
import java.util.Optional;

import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

import com.g1_3.cellsure.domain.aggregate.dto.AdjustmentItemResponse;
import com.g1_3.cellsure.domain.aggregate.dto.AdjustmentSetResponse;

/**
 * 월별 Contingency 개정(ERD adjustment_sets·adjustment_items). 고치지 않고 새 개정만 추가해 이력을 남긴다(FR-M4-02·03).
 * SQL은 resources/mapper/aggregate/AdjustmentRepository.xml에 있다(CELL-154).
 */
@Mapper
public interface AdjustmentRepository {

    /** 회차의 다음 개정 번호로 추가한다. 동시에 같은 번호가 나오면 UNIQUE 제약이 막는다(동시 개정 D-12). */
    AdjustmentSetResponse insertSet(@Param("cycle") long collectionCycleId, @Param("actor") long actorId,
            @Param("now") OffsetDateTime now);

    default AdjustmentItemResponse insertItem(long adjustmentSetId, YearMonth month, BigDecimal amount, String reason) {
        return insertItemRow(adjustmentSetId, month.atDay(1), amount, reason);
    }

    /** 회차의 개정 이력. 오래된 개정부터 */
    List<AdjustmentSetResponse> findSets(@Param("cycle") long collectionCycleId);

    Optional<AdjustmentSetResponse> findLatestSet(@Param("cycle") long collectionCycleId);

    Optional<AdjustmentSetResponse> findSet(@Param("id") long adjustmentSetId);

    default List<AdjustmentItemResponse> findItems(List<Long> adjustmentSetIds) {
        if (adjustmentSetIds.isEmpty()) {
            return List.of();
        }
        return selectItems(adjustmentSetIds);
    }

    /** insertItem이 월을 첫날로 바꿔 부른다. 직접 부르지 않는다. */
    AdjustmentItemResponse insertItemRow(@Param("set") long adjustmentSetId, @Param("month") LocalDate month,
            @Param("amount") BigDecimal amount, @Param("reason") String reason);

    /** findItems가 빈 목록을 걸러 낸 뒤 부른다. 직접 부르지 않는다. */
    List<AdjustmentItemResponse> selectItems(@Param("sets") List<Long> adjustmentSetIds);
}
