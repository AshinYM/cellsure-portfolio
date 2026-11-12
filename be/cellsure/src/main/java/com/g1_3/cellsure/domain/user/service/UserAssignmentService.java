package com.g1_3.cellsure.domain.user.service;

import static java.util.stream.Collectors.toMap;

import java.time.Clock;
import java.time.OffsetDateTime;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.Function;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.audit.entity.AuditEvent;
import com.g1_3.cellsure.domain.audit.repository.AuditEventRepository;
import com.g1_3.cellsure.domain.user.dto.IdentityResponse;
import com.g1_3.cellsure.domain.user.dto.UserAssignmentRequest;
import com.g1_3.cellsure.domain.user.dto.UserAssignmentRequest.MembershipAssignment;
import com.g1_3.cellsure.domain.user.entity.AppUser;
import com.g1_3.cellsure.domain.user.entity.OrganizationMember;
import com.g1_3.cellsure.domain.user.repository.AppUserRepository;
import com.g1_3.cellsure.domain.user.repository.OrganizationMemberRepository;
import com.g1_3.cellsure.domain.user.repository.OrganizationRepository;
import com.g1_3.cellsure.global.entity.RowVersions;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 경영기획 담당자가 사용자에게 역할·담당 조직·책임 정·부를 지정한다(API-AUTH-05, FR-M8-02·06).
 * - 화면이 읽은 row_version과 다르면 CONFLICT로 거부한다.
 * - 입력에 없는 기존 배정은 지우지 않고 그대로 둔다. 해제는 active=false로 한다.
 * - 변경마다 감사 기록을 남긴다.
 * 최초 경영기획 지정·자기 역할 변경 제한은 TBD(D-20)라 막지 않는다.
 */
@Service
public class UserAssignmentService {

    /** 감사 사건 코드는 확정 enum 아님 TBD(D-04) */
    static final String AUDIT_ACTION = "USER_ASSIGNMENT_UPDATED";
    static final String AUDIT_TARGET_TYPE = "APP_USER";

    private final UserQueryService userQueryService;
    private final AppUserRepository appUserRepository;
    private final OrganizationRepository organizationRepository;
    private final OrganizationMemberRepository organizationMemberRepository;
    private final AuditEventRepository auditEventRepository;
    private final Clock clock;

    public UserAssignmentService(UserQueryService userQueryService, AppUserRepository appUserRepository,
            OrganizationRepository organizationRepository, OrganizationMemberRepository organizationMemberRepository,
            AuditEventRepository auditEventRepository, Clock clock) {
        this.userQueryService = userQueryService;
        this.appUserRepository = appUserRepository;
        this.organizationRepository = organizationRepository;
        this.organizationMemberRepository = organizationMemberRepository;
        this.auditEventRepository = auditEventRepository;
        this.clock = clock;
    }

    @Transactional
    public IdentityResponse assign(long actorId, long targetUserId, UserAssignmentRequest request) {
        userQueryService.requirePlanner(actorId);
        validate(request);

        AppUser target = appUserRepository.findByIdForUpdate(targetUserId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        RowVersions.verify(request.appUserRowVersion(), target.getRowVersion());

        OffsetDateTime now = OffsetDateTime.now(clock);
        target.changeRole(request.appUserRole(), now);
        applyMemberships(target.getId(), request.memberships(), now);
        auditEventRepository.save(
                AuditEvent.record(actorId, AUDIT_ACTION, AUDIT_TARGET_TYPE, String.valueOf(target.getId()), now));

        // 응답의 row_version이 증가한 값이 되도록 먼저 DB에 반영한다.
        appUserRepository.flush();
        return userQueryService.identityOf(target);
    }

    private void applyMemberships(Long userId, List<MembershipAssignment> assignments, OffsetDateTime now) {
        if (assignments.isEmpty()) {
            return;
        }
        requireOrganizationsExist(assignments);
        Map<Long, OrganizationMember> existingByOrganization =
                organizationMemberRepository.findByAppUserIdOrderByIdAsc(userId).stream()
                        .collect(toMap(OrganizationMember::getOrganizationId, Function.identity()));

        for (MembershipAssignment assignment : assignments) {
            OrganizationMember existing = existingByOrganization.get(assignment.organizationId());
            if (existing == null) {
                organizationMemberRepository.save(OrganizationMember.create(assignment.organizationId(), userId,
                        assignment.organizationMemberResponsibility(), assignment.organizationMemberActive(), now));
                continue;
            }
            // 이미 있는 배정을 row_version 없이 보냈다면 화면이 오래된 상태를 보고 있는 것이다.
            if (assignment.organizationMemberRowVersion() == null) {
                throw new BusinessException(ErrorCode.CONFLICT);
            }
            RowVersions.verify(assignment.organizationMemberRowVersion(), existing.getRowVersion());
            existing.change(assignment.organizationMemberResponsibility(), assignment.organizationMemberActive(), now);
        }
    }

    private void requireOrganizationsExist(List<MembershipAssignment> assignments) {
        List<Long> organizationIds = assignments.stream().map(MembershipAssignment::organizationId).toList();
        if (organizationRepository.findAllById(organizationIds).size() != organizationIds.size()) {
            throw new BusinessException(ErrorCode.NOT_FOUND, "없는 조직이 포함되어 있습니다.");
        }
    }

    private static void validate(UserAssignmentRequest request) {
        if (request.appUserRole() == null || request.appUserRowVersion() == null || request.memberships() == null) {
            throw invalid("역할, row_version, 배정 목록은 필수입니다.");
        }
        Set<Long> seen = new HashSet<>();
        for (MembershipAssignment assignment : request.memberships()) {
            if (assignment == null || assignment.organizationId() == null
                    || assignment.organizationMemberResponsibility() == null
                    || assignment.organizationMemberActive() == null) {
                throw invalid("배정마다 조직, 책임 구분, 활성 여부는 필수입니다.");
            }
            if (!seen.add(assignment.organizationId())) {
                throw invalid("같은 조직을 두 번 배정할 수 없습니다.");
            }
        }
    }

    private static BusinessException invalid(String message) {
        return new BusinessException(ErrorCode.INVALID_REQUEST, message);
    }
}
