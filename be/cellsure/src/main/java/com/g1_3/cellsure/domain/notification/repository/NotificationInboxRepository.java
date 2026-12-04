package com.g1_3.cellsure.domain.notification.repository;

import java.time.OffsetDateTime;
import java.util.List;

import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

/**
 * 받는 사람용 알림함. 내 배정(organization_members.app_user_id)으로 받은 알림과, 배정 없이 나에게 직접 온
 * 알림(경영기획: 검토 요청 도착·Agent 제안, 12/4)을 본다.
 * SQL은 resources/mapper/notification/NotificationInboxRepository.xml에 있다.
 */
@Mapper
public interface NotificationInboxRepository {

    /** 예정 시각이 지난 내 알림, 최신순. 비활성 배정으로 이미 받은 알림도 준다. */
    List<InboxRow> findInbox(@Param("appUserId") long appUserId, @Param("unreadOnly") boolean unreadOnly,
            @Param("now") OffsetDateTime now);

    /** 그 조직에서 내가 받은 안 읽은 알림을 읽음으로 바꾸고 바꾼 건수를 돌려준다. 이미 읽은 건 세지 않는다. */
    int markRoomRead(@Param("appUserId") long appUserId, @Param("organizationId") long organizationId,
            @Param("now") OffsetDateTime now);

    /** 조직 없는 전사 방(버전 없이 나에게 직접 온 알림)을 읽음으로 바꾸고 바꾼 건수를 돌려준다. */
    int markCompanyRoomRead(@Param("appUserId") long appUserId, @Param("now") OffsetDateTime now);

    record InboxRow(Long notificationId, String notificationKind, Long organizationId, String organizationName,
            Long documentVersionId, String ledgerName, Integer documentVersionVersionNo, String senderDisplayName,
            String reviewEventReviewComment, Long agentProposalId, OffsetDateTime notificationScheduledAt,
            OffsetDateTime notificationReadAt) {
    }
}
