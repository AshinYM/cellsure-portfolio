package com.g1_3.cellsure.domain.notification.service;

import com.g1_3.cellsure.domain.notification.entity.Notification;
import com.g1_3.cellsure.domain.notification.entity.NotificationKind;
import com.g1_3.cellsure.domain.notification.repository.NotificationRepository;
import com.g1_3.cellsure.domain.user.entity.AppUser;
import com.g1_3.cellsure.domain.user.entity.OrganizationMember;
import com.g1_3.cellsure.domain.user.entity.UserRole;
import com.g1_3.cellsure.domain.user.repository.AppUserRepository;
import com.g1_3.cellsure.domain.user.repository.OrganizationMemberRepository;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.Function;
import java.util.stream.Collectors;

/**
 * 조직 책임 정·부에게 알림 발송을 요청한다(FR-M3-01~03·13, FR-M8-04).
 * 중복 방지(11/9 결정): 버전 + 수신자 + 알림 종류로 키를 만들고, 같은 키가 있으면 새 행을 만들지 않는다.
 * 반려는 검토 사건별, 리마인드는 종류·일수별(CELL-204·206)로 키를 나눈다.
 * 같은 버전에 다시 보낼 수 있게 키에 날짜를 넣을지는 D-10 미결이다.
 * 호출하는 쪽이 원장을 잠근 트랜잭션 안에서 부른다. 같은 원장의 요청이 겹쳐 UNIQUE에 걸리지 않게 하려는 것이다.
 */
@Service
public class NotificationService {

    private final NotificationRepository notificationRepository;
    private final OrganizationMemberRepository organizationMemberRepository;
    private final AppUserRepository appUserRepository;

    public NotificationService(NotificationRepository notificationRepository,
            OrganizationMemberRepository organizationMemberRepository, AppUserRepository appUserRepository) {
        this.notificationRepository = notificationRepository;
        this.organizationMemberRepository = organizationMemberRepository;
        this.appUserRepository = appUserRepository;
    }

    /**
     * 검토 요청 도착(12/4): 조직이 검토를 요청하면 활성 경영기획 전원에게 직접 알린다. Ping 수신 설정과 관계없다.
     * 멱등키 review_requested:{검토 사건}:{사용자}라 같은 사건으로 다시 불러도 늘지 않는다. 새로 만든 건수를 돌려준다.
     */
    @Transactional(propagation = Propagation.MANDATORY)
    public int requestReviewRequested(long documentVersionId, long reviewEventId, long senderId, OffsetDateTime now) {
        Map<String, Long> byKey = appUserRepository.findByRoleAndActiveTrueOrderByIdAsc(UserRole.PLANNER).stream()
                .collect(Collectors.toMap(user -> "review_requested:" + reviewEventId + ":" + user.getId(),
                        AppUser::getId, (a, b) -> a, LinkedHashMap::new));
        Set<String> existing = notificationRepository.findByIdempotencyKeyIn(byKey.keySet()).stream()
                .map(Notification::getIdempotencyKey).collect(Collectors.toSet());
        List<Notification> created = byKey.entrySet().stream().filter(e -> !existing.contains(e.getKey()))
                .map(e -> Notification.requestReviewRequested(documentVersionId, reviewEventId, senderId,
                        e.getValue(), e.getKey(), now))
                .toList();
        notificationRepository.saveAll(created);
        return created.size();
    }

    /** Agent 제안 알림 수신자. 부서 확정자는 조직 배정 ID도 있고, 경영기획은 없다. */
    public record ProposalRecipient(Long appUserId, Long organizationMemberId) {
    }

    /**
     * Agent 제안이 생기면 확정할 수 있는 사람 전원에게 알린다(PingPong 계약 D). 누가 확정할 수 있는지는 제안 쪽이 정해 넘긴다.
     * Ping 수신 설정과 관계없이 보낸다(확정할 사람이 알아야 한다).
     * 멱등키 agent_proposal:{제안}:{사용자}라 같은 제안으로 다시 불러도 늘지 않는다. 새로 만든 건수를 돌려준다.
     */
    @Transactional(propagation = Propagation.MANDATORY)
    public int requestAgentProposal(long agentProposalId, Long documentVersionId, List<ProposalRecipient> recipients,
            OffsetDateTime now) {
        Map<String, ProposalRecipient> byKey = recipients.stream().collect(Collectors.toMap(
                d -> "agent_proposal:" + agentProposalId + ":" + d.appUserId(), Function.identity(), (a, b) -> a));
        Set<String> existing = notificationRepository.findByIdempotencyKeyIn(byKey.keySet()).stream()
                .map(Notification::getIdempotencyKey).collect(Collectors.toSet());
        List<Notification> created = byKey.entrySet().stream().filter(e -> !existing.contains(e.getKey()))
                .map(e -> Notification.requestAgentProposal(agentProposalId, documentVersionId,
                        e.getValue().organizationMemberId(), e.getValue().appUserId(), e.getKey(), now))
                .toList();
        notificationRepository.saveAll(created);
        return created.size();
    }

    /** 수신자는 그 조직의 활성 배정 중 Ping 수신을 켠 사람이다. 수신자 순서대로 돌려준다. */
    @Transactional(propagation = Propagation.MANDATORY)
    public Requested request(NotificationTarget target, NotificationKind kind, Long actorId, Long reviewEventId,
            Long gapComparisonId, OffsetDateTime now) {
        String keySuffix = kind == NotificationKind.REJECTED ? ":" + reviewEventId : "";
        return request(target, kind, keySuffix, actorId, reviewEventId, gapComparisonId, now);
    }

    @Transactional(propagation = Propagation.MANDATORY)
    public Requested request(NotificationTarget target, NotificationKind kind, String keySuffix, Long actorId,
            Long reviewEventId, Long gapComparisonId, OffsetDateTime now) {
        List<OrganizationMember> recipients = organizationMemberRepository
                .findByOrganizationIdAndActiveTrueAndReceivePingTrueOrderByIdAsc(target.organizationId());
        Map<String, Notification> existing = notificationRepository.findByIdempotencyKeyIn(recipients.stream()
                        .map(member -> idempotencyKey(target.documentVersionId(), member, kind) + keySuffix).toList())
                .stream().collect(Collectors.toMap(Notification::getIdempotencyKey, Function.identity()));

        int createdCount = 0;
        List<Notification> notifications = new ArrayList<>();
        for (OrganizationMember member : recipients) {
            String key = idempotencyKey(target.documentVersionId(), member, kind) + keySuffix;
            Notification notification = existing.get(key);
            if (notification == null) {
                notification = notificationRepository.save(Notification.request(target.documentVersionId(),
                        member.getId(), kind, key, actorId, reviewEventId, gapComparisonId, now));
                createdCount++;
            }
            notifications.add(notification);
        }
        return new Requested(notifications, createdCount);
    }

    static String idempotencyKey(Long documentVersionId, OrganizationMember member, NotificationKind kind) {
        return documentVersionId + ":" + member.getAppUserId() + ":" + kind;
    }

    /** 알림 대상 버전과 그 버전 원장의 조직 */
    public record NotificationTarget(Long documentVersionId, Long organizationId) {
    }

    /** createdCount가 0이면 모든 수신자에게 이미 같은 알림이 있었다. */
    public record Requested(List<Notification> notifications, int createdCount) {

        public boolean created() {
            return createdCount > 0;
        }
    }
}
