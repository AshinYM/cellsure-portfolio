package com.g1_3.cellsure.domain.notification.repository;

import java.util.Optional;

import java.time.OffsetDateTime;
import java.util.List;

import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

/**
 * Ping 판단에 필요한 갭·소명·회차를 읽기만 한다.
 * SQL은 resources/mapper/notification/PingQueryRepository.xml에 있다(CELL-154).
 */
@Mapper
public interface PingQueryRepository {

    /** 이 버전의 갭 비교에 기준을 넘은 셀이 있는지 */
    /** 그 버전에서 기준을 넘은 칸이 있는 첫 비교(자동 Ping과 같은 순서). 없으면 비어 있다. */
    Optional<Long> findFirstExceedingComparisonId(@Param("documentVersionId") Long documentVersionId);

    /**
     * 리마인드 후보: Ping을 받았고 아직 검토 대기이며 소명을 제출하지 않은 첨부1 버전.
     * 소명 제출은 개정의 제출 시각으로 본다(검토 요청 API-RS-04 전에는 늘 미제출이다).
     */
    List<ReminderCandidate> findReminderCandidates();

    /** 회차에 속한 원장들의 조직 */
    List<Long> findCycleOrganizationIds(@Param("collectionCycleId") Long collectionCycleId);

    record ReminderCandidate(Long documentVersionId, Long ledgerId, Long organizationId,
            OffsetDateTime firstPingAt, OffsetDateTime dueAt, String pingRules) {
    }
}
