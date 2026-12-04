package com.g1_3.cellsure.domain.notification.dto;

import java.time.OffsetDateTime;

import com.g1_3.cellsure.domain.notification.repository.NotificationInboxRepository.InboxRow;

/** 받는 사람용 알림함 요청·응답(FE design-fe/src/api/inbox.ts의 InboxItem과 같은 이름). */
public final class InboxDtos {

    private InboxDtos() {
    }

    public record Item(Long notificationId, String notificationKind, Long organizationId, String organizationName,
            Long documentVersionId, String ledgerName, Integer documentVersionVersionNo, String senderDisplayName,
            String reviewEventReviewComment, Long agentProposalId, OffsetDateTime notificationScheduledAt,
            OffsetDateTime notificationReadAt) {

        public static Item from(InboxRow row) {
            return new Item(row.notificationId(), row.notificationKind(), row.organizationId(),
                    row.organizationName(), row.documentVersionId(), row.ledgerName(),
                    row.documentVersionVersionNo(), row.senderDisplayName(), row.reviewEventReviewComment(),
                    row.agentProposalId(), row.notificationScheduledAt(), row.notificationReadAt());
        }
    }

    /** 조직 방은 organization_id, 조직 없는 전사 방은 company_wide=true(12/4). 둘 중 하나만 */
    public record ReadRequest(Long organizationId, Boolean companyWide) {
    }

    public record ReadResult(int readCount) {
    }
}
