package com.g1_3.cellsure.domain.gap.repository;

import java.time.LocalDate;
import java.util.List;

import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

import com.g1_3.cellsure.domain.gap.dto.ContributionResponse;
import com.g1_3.cellsure.domain.gap.dto.GapAnalysisFilter;
import com.g1_3.cellsure.domain.gap.dto.GapCellResponse;

/**
 * 경영기획용 갭·소명 모아 보기(API-GP-04·05·06).
 * 회차의 제출 대상마다 현재 제출본(최신 버전)의 최근 성공 실행만 본다. 대체·반려된 옛 버전의 갭은 섞지 않는다.
 * 계정·월은 현재 셀(삭제된 줄이면 기준 셀)의 행·기간으로 거른다.
 * SQL은 resources/mapper/gap/GapAnalysisQueryRepository.xml에 있다(CELL-154).
 */
@Mapper
public interface GapAnalysisQueryRepository {

    /** 기준을 넘은 갭 셀을 gap_cell_id 순서로 cursor 다음부터 limit개(null이면 끝까지). */
    default List<GapCellResponse> findExceedingGaps(GapAnalysisFilter filter, Long cursor, Integer limit) {
        return selectExceedingGaps(Conditions.of(filter, true), cursor, limit);
    }

    /**
     * 현재 제출본에 달린 소명 묶음 ID. 계정·월 조건이 있으면 그 조건의 갭 셀에 연결된 원문 개정이 하나라도 있는 소명만.
     * 비교 종류 조건은 쓰지 않는다(소명은 셀 묶음이라 두 비교에 걸칠 수 있다).
     */
    default List<Long> findReasonIds(GapAnalysisFilter filter, Long cursor, Integer limit) {
        return selectReasonIds(Conditions.of(filter, false), cursor, limit);
    }

    List<ContributionResponse> findContributions(@Param("summary") long summaryCellValueId,
            @Param("cursor") Long cursor, @Param("limit") Integer limit);

    /** mapper에 넘기는 조건. 월은 첫날·끝날로, 비교 종류는 이름으로 바꾼다. */
    record Conditions(long cycleId, Long organizationId, String kind, String accountKey, LocalDate monthStart,
            LocalDate monthEnd) {

        static Conditions of(GapAnalysisFilter filter, boolean withKind) {
            String kind = withKind && filter.comparisonKind() != null ? filter.comparisonKind().name() : null;
            LocalDate start = filter.periodMonth() == null ? null : filter.periodMonth().atDay(1);
            LocalDate end = filter.periodMonth() == null ? null : filter.periodMonth().atEndOfMonth();
            return new Conditions(filter.collectionCycleId(), filter.organizationId(), kind, filter.accountKey(),
                    start, end);
        }
    }

    /** findExceedingGaps가 조건을 바꿔 부른다. 직접 부르지 않는다. */
    List<GapCellResponse> selectExceedingGaps(@Param("c") Conditions conditions, @Param("cursor") Long cursor,
            @Param("limit") Integer limit);

    /** findReasonIds가 조건을 바꿔 부른다. 직접 부르지 않는다. */
    List<Long> selectReasonIds(@Param("c") Conditions conditions, @Param("cursor") Long cursor,
            @Param("limit") Integer limit);
}
