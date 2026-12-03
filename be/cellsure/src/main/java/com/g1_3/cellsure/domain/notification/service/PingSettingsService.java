package com.g1_3.cellsure.domain.notification.service;

import java.time.Clock;
import java.time.OffsetDateTime;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.function.Function;
import java.util.stream.Collectors;
import java.util.stream.Stream;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.cycle.service.CycleLockGuard;
import com.g1_3.cellsure.domain.audit.dto.AuditEventResponse;
import com.g1_3.cellsure.domain.audit.entity.AuditEvent;
import com.g1_3.cellsure.domain.audit.repository.AuditEventRepository;
import com.g1_3.cellsure.domain.gap.dto.GapPolicyResponse;
import com.g1_3.cellsure.domain.gap.repository.GapContextQueryRepository;
import com.g1_3.cellsure.domain.gap.service.GapPolicyService;
import com.g1_3.cellsure.domain.notification.dto.PingSettingsRequest;
import com.g1_3.cellsure.domain.notification.dto.PingSettingsRequest.RecipientRequest;
import com.g1_3.cellsure.domain.notification.dto.PingSettingsResponse;
import com.g1_3.cellsure.domain.notification.repository.PingQueryRepository;
import com.g1_3.cellsure.domain.user.dto.MembershipResponse;
import com.g1_3.cellsure.domain.user.entity.OrganizationMember;
import com.g1_3.cellsure.domain.user.repository.OrganizationMemberRepository;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.global.entity.RowVersions;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * Ping 수신자·리마인드 설정·변경 이력 조회(API-NT-02, FR-M3-04).
 * - memberships: 회차 대상 원장 조직들의 활성 배정(책임 정·부, Ping 수신 여부). 해제된 배정은 빼고 이력에만 남긴다
 * - policy: 회차 정책. 리마인드 일수는 gap_policy_ping_rules에 있다
 * - audit_events: 그 배정 사용자들의 배정 변경 기록(Ping 수신 여부는 API-AUTH-05로 바뀐다)과
 *   갭 기준·Ping 설정 저장 기록(회차와 관계없이 전부, UI-15 (D) 변경 이력, QA #9)
 * 저장(API-NT-03): 활성 담당자가 있는 조직은 저장 뒤 최소 1명이 Ping을 받아야 한다(QA #11, PM 허락. 11/30 PR #512의
 * "수신 0명은 경고만"을 바꿈). 활성 담당자가 없는 조직(미지정)은 보지 않는다.
 */
@Service
public class PingSettingsService {

    /** CELL-131 UserAssignmentService의 감사 코드 */
    static final String ASSIGNMENT_AUDIT_ACTION = "USER_ASSIGNMENT_UPDATED";
    static final String ASSIGNMENT_AUDIT_TARGET_TYPE = "APP_USER";
    /** 감사 사건 코드는 확정 enum 아님 TBD(D-04) */
    static final String AUDIT_PING_SETTINGS_UPDATED = "PING_SETTINGS_UPDATED";
    static final String AUDIT_CYCLE_TARGET_TYPE = "COLLECTION_CYCLE";
    /** 설정 화면 변경 이력에 함께 보일 저장 기록. 갭 기준 저장은 GAP_POLICY_REVISED, Ping 저장은 PING_SETTINGS_UPDATED만 남는다 */
    static final List<String> SETTINGS_AUDIT_ACTIONS = List.of(GapPolicyService.AUDIT_REVISED,
            AUDIT_PING_SETTINGS_UPDATED);

    private final UserQueryService userQueryService;
    private final GapContextQueryRepository gapContextQueryRepository;
    private final PingQueryRepository pingQueryRepository;
    private final OrganizationMemberRepository organizationMemberRepository;
    private final AuditEventRepository auditEventRepository;
    private final GapPolicyService gapPolicyService;
    private final Clock clock;
    private final CycleLockGuard cycleLockGuard;

    public PingSettingsService(UserQueryService userQueryService, GapContextQueryRepository gapContextQueryRepository,
            PingQueryRepository pingQueryRepository, OrganizationMemberRepository organizationMemberRepository,
            AuditEventRepository auditEventRepository, GapPolicyService gapPolicyService, Clock clock, CycleLockGuard cycleLockGuard) {
        this.userQueryService = userQueryService;
        this.gapContextQueryRepository = gapContextQueryRepository;
        this.pingQueryRepository = pingQueryRepository;
        this.organizationMemberRepository = organizationMemberRepository;
        this.auditEventRepository = auditEventRepository;
        this.gapPolicyService = gapPolicyService;
        this.clock = clock;
        this.cycleLockGuard = cycleLockGuard;
    }

    @Transactional(readOnly = true)
    public PingSettingsResponse settings(Long collectionCycleId, long actorId) {
        userQueryService.requirePlanner(actorId);
        GapPolicyResponse policy = gapContextQueryRepository.findPolicyForCycle(collectionCycleId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        return view(cycleMembers(collectionCycleId), policy);
    }

    /**
     * API-NT-03. 수신 여부는 화면이 읽은 row_version을 검사해 바꾸고, Ping 규칙은 새 정책 개정으로 남긴다.
     * 새 개정을 어느 회차에 적용할지(D-14)는 미결이라 회차 연결은 바꾸지 않는다. 응답 policy는 새 개정이다.
     */
    @Transactional
    public PingSettingsResponse save(Long collectionCycleId, long actorId, PingSettingsRequest request) {
        userQueryService.requirePlanner(actorId);
        cycleLockGuard.requireOpen(collectionCycleId);
        if (request.recipients() == null || request.gapPolicyPingRules() == null
                || !request.gapPolicyPingRules().isObject()) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "recipients와 gap_policy_ping_rules 객체는 필수입니다.");
        }
        validateRecipients(request.recipients());
        ReminderRule.validate(request.gapPolicyPingRules());
        gapContextQueryRepository.findPolicyForCycle(collectionCycleId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        List<OrganizationMember> members = cycleMembers(collectionCycleId);
        Map<Long, OrganizationMember> byId = members.stream()
                .collect(Collectors.toMap(OrganizationMember::getId, Function.identity()));

        requireRecipientPerOrganization(members, request.recipients());
        OffsetDateTime now = OffsetDateTime.now(clock);
        for (RecipientRequest recipient : request.recipients()) {
            OrganizationMember member = byId.get(recipient.organizationMemberId());
            if (member == null) {
                throw new BusinessException(ErrorCode.INVALID_REQUEST,
                        "이 회차 조직의 담당자가 아닙니다: " + recipient.organizationMemberId());
            }
            RowVersions.verify(recipient.organizationMemberRowVersion(), member.getRowVersion());
            member.changeReceivePing(recipient.organizationMemberReceivePing(), now);
        }
        GapPolicyResponse policy = gapPolicyService.revisePingRules(actorId, request.gapPolicyPingRules());
        auditEventRepository.save(AuditEvent.record(actorId, AUDIT_PING_SETTINGS_UPDATED, AUDIT_CYCLE_TARGET_TYPE,
                String.valueOf(collectionCycleId), now));
        // 응답에 올라간 row_version을 내보내려고 먼저 반영한다.
        organizationMemberRepository.flush();
        return view(members, policy);
    }

    /** 요청의 수신 여부를 반영한 최종 상태로 본다. 바꾸기 전에 막아 담당자 행은 그대로 둔다. */
    private static void requireRecipientPerOrganization(List<OrganizationMember> members,
            List<RecipientRequest> recipients) {
        Map<Long, Boolean> requested = recipients.stream().collect(Collectors.toMap(
                RecipientRequest::organizationMemberId, RecipientRequest::organizationMemberReceivePing));
        Map<Long, Boolean> receivesByOrganization = members.stream().filter(OrganizationMember::isActive)
                .collect(Collectors.toMap(OrganizationMember::getOrganizationId,
                        member -> requested.getOrDefault(member.getId(), member.isReceivePing()), Boolean::logicalOr));
        if (receivesByOrganization.containsValue(false)) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST,
                    "Ping을 받을 사람이 없는 조직이 있습니다. 조직마다 한 명 이상 수신을 켜 주세요.");
        }
    }

    private static void validateRecipients(List<RecipientRequest> recipients) {
        boolean incomplete = recipients.stream().anyMatch(r -> r == null || r.organizationMemberId() == null
                || r.organizationMemberReceivePing() == null || r.organizationMemberRowVersion() == null);
        if (incomplete) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST,
                    "수신자마다 organization_member_id, receive_ping, row_version이 필요합니다.");
        }
        if (new HashSet<>(recipients.stream().map(RecipientRequest::organizationMemberId).toList()).size()
                != recipients.size()) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "같은 담당자를 두 번 보냈습니다.");
        }
    }

    private List<OrganizationMember> cycleMembers(Long collectionCycleId) {
        List<Long> organizationIds = pingQueryRepository.findCycleOrganizationIds(collectionCycleId);
        return organizationIds.isEmpty()
                ? List.of()
                : organizationMemberRepository.findByOrganizationIdInOrderByIdAsc(organizationIds);
    }

    private PingSettingsResponse view(List<OrganizationMember> members, GapPolicyResponse policy) {
        List<String> userKeys = members.stream().map(member -> String.valueOf(member.getAppUserId()))
                .distinct().toList();
        List<AuditEvent> assignments = userKeys.isEmpty()
                ? List.of()
                : auditEventRepository.findByActionAndTargetTypeAndTargetKeyInOrderByIdAsc(ASSIGNMENT_AUDIT_ACTION,
                        ASSIGNMENT_AUDIT_TARGET_TYPE, userKeys);
        List<AuditEventResponse> audits = Stream.concat(assignments.stream(),
                        auditEventRepository.findByActionInOrderByIdAsc(SETTINGS_AUDIT_ACTIONS).stream())
                .map(AuditEventResponse::from).toList();
        // 수신자 목록은 지금 배정된 정·부만(서버 QA #10). 해제된 배정의 변경 이력은 위 audits에 남는다.
        return new PingSettingsResponse(members.stream().filter(OrganizationMember::isActive)
                .map(MembershipResponse::from).toList(), policy, audits);
    }
}
