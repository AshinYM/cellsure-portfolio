package com.g1_3.cellsure.domain.notification.service;

import java.time.Clock;
import java.time.OffsetDateTime;
import java.util.List;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.notification.dto.InboxDtos;
import com.g1_3.cellsure.domain.notification.repository.NotificationInboxRepository;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 받는 사람용 알림함(12/1 PM 결정: 조직별 방, 읽기 전용, 로그인 때 모달).
 * 범위는 "내가 받은 알림"뿐이라 따로 권한을 묻지 않는다. 남의 조직을 읽음 처리하면 0건이다.
 */
@Service
public class NotificationInboxService {

    private final NotificationInboxRepository repository;
    private final Clock clock;

    public NotificationInboxService(NotificationInboxRepository repository, Clock clock) {
        this.repository = repository;
        this.clock = clock;
    }

    @Transactional(readOnly = true)
    public List<InboxDtos.Item> inbox(long appUserId, boolean unreadOnly) {
        return repository.findInbox(appUserId, unreadOnly, OffsetDateTime.now(clock)).stream()
                .map(InboxDtos.Item::from)
                .toList();
    }

    @Transactional
    public InboxDtos.ReadResult readRoom(long appUserId, InboxDtos.ReadRequest request) {
        boolean companyWide = request != null && Boolean.TRUE.equals(request.companyWide());
        if (request == null || (request.organizationId() == null) == !companyWide) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "organization_id와 company_wide 중 하나만 보내 주세요.");
        }
        OffsetDateTime now = OffsetDateTime.now(clock);
        return new InboxDtos.ReadResult(companyWide ? repository.markCompanyRoomRead(appUserId, now)
                : repository.markRoomRead(appUserId, request.organizationId(), now));
    }
}
