package com.g1_3.cellsure.domain.aggregate.repository;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.YearMonth;
import java.util.List;

import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

/**
 * 전사 집계 조회(API-AG-01·06). 첨부1(FULL_REVIEW) 원장만 대상이고, 승인 사건의 수치 실행만 더한다.
 * 미승인 새 제출은 현재 반영 승인을 바꾸지 않으므로 직전 승인값이 그대로 남는다(FR-M3-23).
 * SQL은 resources/mapper/aggregate/AggregateQueryRepository.xml에 있다(CELL-154).
 * 금액 칸은 월별(MONTH)·금액(AMOUNT)·적재 정규 단위(KRW_THOUSAND, NormalizedRows.UNIT_CODE)만 더한다.
 */
@Mapper
public interface AggregateQueryRepository {

    record ApprovedSum(YearMonth periodMonth, String accountKey, String valueType, BigDecimal amount) {
    }

    record LedgerSum(long ledgerId, YearMonth periodMonth, String accountKey, String valueType, BigDecimal amount) {
    }

    record LineSum(YearMonth periodMonth, String line, String valueType, BigDecimal amount) {
    }

    /** 그 해 첨부1 원장 id. 승인 여부와 상관없이 모두. */
    List<Long> findLedgerIds(@Param("year") int planningYear);

    /**
     * 주어진 승인 사건들의 월별 금액을 기간·계정·값 유형별로 더한다. 값을 읽지 못한 칸(정규값 null)은 빠진다.
     * 현재 집계는 원장의 현재 반영 승인을, 시나리오 재현은 저장해 둔 승인 사건을 넘긴다(FR-M4-04).
     */
    default List<ApprovedSum> sumApproved(List<Long> reviewEventIds, String accountKey, YearMonth periodMonth) {
        if (reviewEventIds.isEmpty()) {
            return List.of();
        }
        return selectApprovedSums(reviewEventIds, accountKey, firstDay(periodMonth));
    }

    /** sumApproved와 같은 조건으로 원장별로 나눠 더한다(UI-13 조직별 금액). */
    default List<LedgerSum> sumApprovedByLedger(List<Long> reviewEventIds, String accountKey, YearMonth periodMonth) {
        if (reviewEventIds.isEmpty()) {
            return List.of();
        }
        return selectApprovedSumsByLedger(reviewEventIds, accountKey, firstDay(periodMonth));
    }

    /** 연결 합산의 별도분(API-AG-09). 승인 사건들의 월 금액을 시트·월·값 유형별로 더한다. line은 시트 이름이다. */
    default List<LineSum> sumApprovedBySheet(List<Long> reviewEventIds, YearMonth periodMonth) {
        if (reviewEventIds.isEmpty()) {
            return List.of();
        }
        return selectApprovedSumsBySheet(reviewEventIds, firstDay(periodMonth));
    }

    /**
     * 연결 합산의 자회사분(API-AG-09). 그 해 첨부2 원장마다 최신 버전의 최신 적재 하나에서 법인 블록·계정별로 더한다.
     * 첨부2는 승인 흐름이 없어 최신 적재를 쓴다(선정 기준 기획서 미규정, MVP 추천안).
     */
    default List<LineSum> sumLatestAttachment2(String templateKey, int planningYear, String entity, List<String> lines,
            YearMonth periodMonth) {
        if (lines.isEmpty()) {
            return List.of();
        }
        return selectLatestAttachment2Sums(templateKey, planningYear, entity, lines, firstDay(periodMonth));
    }

    private static LocalDate firstDay(YearMonth month) {
        return month == null ? null : month.atDay(1);
    }

    /** sumApproved가 빈 목록을 걸러 낸 뒤 부른다. 직접 부르지 않는다. */
    List<ApprovedSum> selectApprovedSums(@Param("reviewEventIds") List<Long> reviewEventIds,
            @Param("accountKey") String accountKey, @Param("monthStart") LocalDate monthStart);

    /** sumApprovedByLedger가 빈 목록을 걸러 낸 뒤 부른다. 직접 부르지 않는다. */
    List<LedgerSum> selectApprovedSumsByLedger(@Param("reviewEventIds") List<Long> reviewEventIds,
            @Param("accountKey") String accountKey, @Param("monthStart") LocalDate monthStart);

    /** sumApprovedBySheet가 빈 목록을 걸러 낸 뒤 부른다. 직접 부르지 않는다. */
    List<LineSum> selectApprovedSumsBySheet(@Param("reviewEventIds") List<Long> reviewEventIds,
            @Param("monthStart") LocalDate monthStart);

    /** sumLatestAttachment2가 빈 목록을 걸러 낸 뒤 부른다. 직접 부르지 않는다. */
    List<LineSum> selectLatestAttachment2Sums(@Param("templateKey") String templateKey, @Param("year") int planningYear,
            @Param("entity") String entity, @Param("lines") List<String> lines, @Param("monthStart") LocalDate monthStart);
}
