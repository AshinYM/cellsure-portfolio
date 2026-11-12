package com.g1_3.cellsure.domain.notification.service;

import java.util.List;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.audit.dto.AuditEventResponse;
import com.g1_3.cellsure.domain.audit.repository.AuditEventRepository;
import com.g1_3.cellsure.domain.gap.dto.GapPolicyResponse;
import com.g1_3.cellsure.domain.gap.repository.GapContextQueryRepository;
import com.g1_3.cellsure.domain.notification.dto.PingSettingsResponse;
import com.g1_3.cellsure.domain.notification.repository.PingQueryRepository;
import com.g1_3.cellsure.domain.user.dto.MembershipResponse;
import com.g1_3.cellsure.domain.user.entity.OrganizationMember;
import com.g1_3.cellsure.domain.user.repository.OrganizationMemberRepository;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * Ping 수신자·리마인드 설정·변경 이력 조회(API-NT-02, FR-M3-04).
 * - memberships: 회차 대상 원장 조직들의 배정(책임 정·부, Ping 수신 여부)
 * - policy: 회차 정책. 리마인드 일수는 gap_policy_ping_rules에 있다
 * - audit_events: 그 배정 사용자들의 배정 변경 기록(Ping 수신 여부는 API-AUTH-05로 바뀐다)
 */
@Service
public class PingSettingsService {

    /** CELL-131 UserAssignmentService의 감사 코드 */
    static final String ASSIGNMENT_AUDIT_ACTION = "USER_ASSIGNMENT_UPDATED";
    static final String ASSIGNMENT_AUDIT_TARGET_TYPE = "APP_USER";

    private final UserQueryService userQueryService;
    private final GapContextQueryRepository gapContextQueryRepository;
    private final PingQueryRepository pingQueryRepository;
    private final OrganizationMemberRepository organizationMemberRepository;
    private final AuditEventRepository auditEventRepository;

    public PingSettingsService(UserQueryService userQueryService, GapContextQueryRepository gapContextQueryRepository,
            PingQueryRepository pingQueryRepository, OrganizationMemberRepository organizationMemberRepository,
            AuditEventRepository auditEventRepository) {
        this.userQueryService = userQueryService;
        this.gapContextQueryRepository = gapContextQueryRepository;
        this.pingQueryRepository = pingQueryRepository;
        this.organizationMemberRepository = organizationMemberRepository;
        this.auditEventRepository = auditEventRepository;
    }

    @Transactional(readOnly = true)
    public PingSettingsResponse settings(Long collectionCycleId, long actorId) {
        userQueryService.requirePlanner(actorId);
        GapPolicyResponse policy = gapContextQueryRepository.findPolicyForCycle(collectionCycleId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        List<Long> organizationIds = pingQueryRepository.findCycleOrganizationIds(collectionCycleId);
        List<OrganizationMember> members = organizationIds.isEmpty()
                ? List.of()
                : organizationMemberRepository.findByOrganizationIdInOrderByIdAsc(organizationIds);
        List<String> userKeys = members.stream().map(member -> String.valueOf(member.getAppUserId()))
                .distinct().toList();
        List<AuditEventResponse> audits = userKeys.isEmpty()
                ? List.of()
                : auditEventRepository.findByActionAndTargetTypeAndTargetKeyInOrderByIdAsc(ASSIGNMENT_AUDIT_ACTION,
                        ASSIGNMENT_AUDIT_TARGET_TYPE, userKeys).stream().map(AuditEventResponse::from).toList();
        return new PingSettingsResponse(members.stream().map(MembershipResponse::from).toList(), policy, audits);
    }
}
