package com.g1_3.cellsure.domain.notification.service;

import java.time.Clock;
import java.time.Duration;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.stream.Collectors;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.mobile.repository.MobileAuthRepository;
import com.g1_3.cellsure.domain.mobile.repository.MobileAuthRepository.DeviceToken;
import com.g1_3.cellsure.domain.notification.dto.NotificationDeliveryResponse;
import com.g1_3.cellsure.domain.notification.dto.NotificationDeliveryResultRequest;
import com.g1_3.cellsure.domain.notification.repository.NotificationRelayRepository;
import com.g1_3.cellsure.domain.notification.repository.NotificationRelayRepository.DeliveryRow;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ObjectNode;

/**
 * AX 알림 중계(CELL-205, API-NT-04·05, 11/26 PM 결정). BE는 발송 요청(PENDING)만 쌓고, AX 중계기가 1분마다 가져가
 * 사내 알림 MCP로 보낸 뒤 결과를 기록한다(pull). Gmail은 쓰지 않는다(11/25).
 * - 가져가기: 같은 트랜잭션에서 SENDING으로 잠근다. 잠근 지 5분 안에 결과가 없으면 다시 가져갈 수 있다.
 * - 실패: 3회까지 5분 뒤 다시 보낸다. 받는 사람이 비활성이거나 retryable=false면 바로 FAILED로 끝낸다.
 * - 실패 사유는 감사 기록(audit_events)에만 남긴다.
 */
@Service
public class NotificationRelayService {

    static final int MAX_ATTEMPTS = 3;
    static final Duration RETRY_DELAY = Duration.ofMinutes(5);
    static final Duration LOCK_TIMEOUT = Duration.ofMinutes(5);
    static final int DEFAULT_LIMIT = 50;
    static final int MAX_LIMIT = 100;
    static final int MAX_PROVIDER_ID = 200;
    static final int MAX_REASON = 500;
    static final String AUDIT_FAILED = "NOTIFICATION_DELIVERY_FAILED";
    static final String AUDIT_UNDELIVERABLE = "NOTIFICATION_UNDELIVERABLE";

    private final NotificationRelayRepository repository;
    private final MobileAuthRepository mobileAuthRepository;
    private final JsonMapper jsonMapper;
    private final Clock clock;

    public NotificationRelayService(NotificationRelayRepository repository, MobileAuthRepository mobileAuthRepository,
            JsonMapper jsonMapper, Clock clock) {
        this.repository = repository;
        this.mobileAuthRepository = mobileAuthRepository;
        this.jsonMapper = jsonMapper;
        this.clock = clock;
    }

    /** API-NT-04. 비활성 수신자 알림은 돌려주지 않고 FAILED로 끝내므로 limit보다 적게 올 수 있다. */
    @Transactional
    public List<NotificationDeliveryResponse> outbox(String service, Integer limit) {
        int size = limit == null ? DEFAULT_LIMIT : limit;
        if (size < 1 || size > MAX_LIMIT) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "limit는 1~" + MAX_LIMIT + "입니다.");
        }
        OffsetDateTime now = OffsetDateTime.now(clock);
        List<Long> ids = repository.lockDue(now, now.minus(LOCK_TIMEOUT), size);
        if (ids.isEmpty()) {
            return List.of();
        }
        List<Long> sending = new ArrayList<>();
        Map<Long, String> undeliverable = new LinkedHashMap<>();
        for (DeliveryRow row : repository.findDeliveries(ids)) {
            String reason = undeliverableReason(row);
            if (reason == null) {
                sending.add(row.notificationId());
            } else {
                undeliverable.put(row.notificationId(), reason);
            }
        }
        if (!undeliverable.isEmpty()) {
            repository.markUndeliverable(List.copyOf(undeliverable.keySet()), now);
            undeliverable.forEach((id, reason) ->
                    repository.insertAudit(AUDIT_UNDELIVERABLE, id, detail(service, reason, null, true), now));
        }
        if (sending.isEmpty()) {
            return List.of();
        }
        repository.markSending(sending, now);
        List<DeliveryRow> rows = repository.findDeliveries(sending);
        // 받는 사람의 앱 기기(CELL-216). 중계기가 사내 알림과 함께 푸시로도 보낸다. 앱이 없으면 빈 목록이다.
        List<Long> recipients = rows.stream().map(DeliveryRow::recipientAppUserId).filter(Objects::nonNull)
                .distinct().toList();
        Map<Long, List<String>> tokens = recipients.isEmpty() ? Map.of()
                : mobileAuthRepository.findPushTokens(recipients, now).stream().collect(Collectors.groupingBy(
                        DeviceToken::appUserId, Collectors.mapping(DeviceToken::pushToken, Collectors.toList())));
        return rows.stream()
                .map(row -> NotificationDeliveryResponse.from(row, tokens.getOrDefault(row.recipientAppUserId(), List.of())))
                .toList();
    }

    /**
     * 보내지 않고 끝낼 이유. 받는 사람이 비활성이면 RECIPIENT_INACTIVE, 제안 확인 요청인데 그 제안이 이미 확정·버림이면
     * PROPOSAL_DECIDED다(QA-2, 12/2: 버린 제안의 "확인할 제안이 있다" 알림이 버린 뒤에 나갔다). 보낼 것이면 null.
     */
    private static String undeliverableReason(DeliveryRow row) {
        if (!Boolean.TRUE.equals(row.recipientActive())) {
            return "RECIPIENT_INACTIVE";
        }
        if (row.agentProposalId() != null && !"PENDING".equals(row.agentProposalStatus())) {
            return "PROPOSAL_DECIDED";
        }
        return null;
    }

    /** API-NT-05. SENDING이고 가져갈 때 받은 row_version이어야 기록한다(늦게 온 결과가 새 시도를 덮지 않게). */
    @Transactional
    public NotificationDeliveryResponse record(String service, long notificationId,
            NotificationDeliveryResultRequest request) {
        validate(request);
        DeliveryRow row = repository.findDeliveryForUpdate(notificationId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        if (!"SENDING".equals(row.notificationStatus())
                || !request.notificationRowVersion().equals(row.notificationRowVersion())) {
            throw new BusinessException(ErrorCode.CONFLICT, "발송 중(SENDING)인 알림이 아니거나 row_version이 다릅니다.");
        }
        OffsetDateTime now = OffsetDateTime.now(clock);
        if ("SENT".equals(request.result())) {
            repository.markSent(notificationId, blankToNull(request.providerMessageId()), now);
        } else {
            int attempts = row.notificationAttemptCount() + 1;
            boolean retryable = !Boolean.FALSE.equals(request.retryable())
                    && Boolean.TRUE.equals(row.recipientActive());
            boolean last = !retryable || attempts >= MAX_ATTEMPTS;
            repository.markFailed(notificationId, last ? null : now.plus(RETRY_DELAY), now);
            repository.insertAudit(AUDIT_FAILED, notificationId,
                    detail(service, blankToNull(request.failureReason()), attempts, last), now);
        }
        return repository.findDeliveries(List.of(notificationId)).stream().findFirst()
                .map(NotificationDeliveryResponse::from).orElseThrow();
    }

    private static void validate(NotificationDeliveryResultRequest request) {
        if (request == null || request.notificationRowVersion() == null
                || !("SENT".equals(request.result()) || "FAILED".equals(request.result()))) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "result(SENT·FAILED)와 notification_row_version은 필수입니다.");
        }
        if (request.providerMessageId() != null && request.providerMessageId().length() > MAX_PROVIDER_ID) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "provider_message_id는 " + MAX_PROVIDER_ID + "자 이하입니다.");
        }
        if (request.failureReason() != null && request.failureReason().length() > MAX_REASON) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "failure_reason은 " + MAX_REASON + "자 이하입니다.");
        }
    }

    private ObjectNode detail(String service, String reason, Integer attempts, boolean last) {
        ObjectNode detail = jsonMapper.createObjectNode();
        detail.put("service", service);
        detail.put("failure_reason", reason);
        if (attempts != null) {
            detail.put("attempt_count", attempts);
        }
        detail.put("final", last);
        return detail;
    }

    private static String blankToNull(String value) {
        return value == null || value.isBlank() ? null : value.strip();
    }
}
