package com.g1_3.cellsure.domain.user.service;

import static java.util.stream.Collectors.toMap;

import java.time.Clock;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeSet;
import java.util.function.Function;
import java.util.stream.Collectors;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.audit.entity.AuditEvent;
import com.g1_3.cellsure.domain.audit.repository.AuditEventRepository;
import com.g1_3.cellsure.domain.user.dto.IdentityResponse;
import com.g1_3.cellsure.domain.user.dto.UserAssignmentRequest;
import com.g1_3.cellsure.domain.user.dto.UserAssignmentRequest.MembershipAssignment;
import com.g1_3.cellsure.domain.user.entity.AppUser;
import com.g1_3.cellsure.domain.user.entity.MemberResponsibility;
import com.g1_3.cellsure.domain.user.entity.Organization;
import com.g1_3.cellsure.domain.user.entity.OrganizationMember;
import com.g1_3.cellsure.domain.user.entity.UserRole;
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
 * - 경영기획은 자기 역할도 바꿀 수 있다(11/25 PM 결정, D-20). 대신 변경 뒤 어느 조직의 활성 정 또는 부가 0명이
 *   되거나 활성 경영기획이 2명 미만이 되면 CONFLICT로 거부하고 아무것도 바꾸지 않는다(기획서 3장).
 *   줄이는 변경만 막으므로, 정·부가 처음부터 없는 조직이나 경영기획 1명뿐인 초기 상태에서도 배정해 나갈 수 있다.
 * - 정·부 인원은 활성 사용자이고 역할이 조직 담당자인 사람의 활성 배정만 센다.
 */
@Service
public class UserAssignmentService {

    /** 감사 사건 코드는 확정 enum 아님 TBD(D-04) */
    static final String AUDIT_ACTION = "USER_ASSIGNMENT_UPDATED";
    static final String AUDIT_TARGET_TYPE = "APP_USER";
    /** 자기가 올린 파일은 다른 경영기획이 승인하므로(FR-M3-10) 경영기획은 2명 이상 둔다. */
    static final int MIN_PLANNERS = 2;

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

        List<AppUser> planners = appUserRepository.findByRoleForUpdate(UserRole.PLANNER);
        AppUser target = appUserRepository.findByIdForUpdate(targetUserId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        RowVersions.verify(request.appUserRowVersion(), target.getRowVersion());
        if (!request.memberships().isEmpty()) {
            requireOrganizationsExist(request.memberships());
        }
        requireMinimumPlanners(planners, target, request.appUserRole());
        requireMinimumMembers(target, request);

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

    private static void requireMinimumPlanners(List<AppUser> planners, AppUser target, UserRole newRole) {
        long before = planners.stream().filter(AppUser::isActive).count();
        long after = before - (isActivePlanner(target) ? 1 : 0)
                + (target.isActive() && newRole == UserRole.PLANNER ? 1 : 0);
        if (after < MIN_PLANNERS && after < before) {
            throw new BusinessException(ErrorCode.CONFLICT, "변경하면 활성 경영기획이 " + after + "명이 됩니다. 경영기획은 "
                    + MIN_PLANNERS + "명 이상이어야 합니다. 다른 사용자를 먼저 경영기획으로 지정해 주세요.");
        }
    }

    private static boolean isActivePlanner(AppUser user) {
        return user.isActive() && user.getRole() == UserRole.PLANNER;
    }

    /** 대상자가 지금 배정됐거나 새로 배정될 조직마다, 변경 전에 있던 활성 정·부가 0명이 되는지 본다. */
    private void requireMinimumMembers(AppUser target, UserAssignmentRequest request) {
        Set<Long> organizationIds = new TreeSet<>();
        organizationMemberRepository.findByAppUserIdOrderByIdAsc(target.getId())
                .forEach(member -> organizationIds.add(member.getOrganizationId()));
        request.memberships().forEach(assignment -> organizationIds.add(assignment.organizationId()));
        if (organizationIds.isEmpty()) {
            return;
        }
        List<OrganizationMember> members = organizationMemberRepository.findByOrganizationIdInOrderByIdAsc(organizationIds);
        Set<Long> countedUsers = appUserRepository.findAllById(members.stream().map(OrganizationMember::getAppUserId)
                        .collect(Collectors.toSet())).stream()
                .filter(user -> user.isActive() && user.getRole() == UserRole.ORG_MEMBER)
                .map(AppUser::getId)
                .collect(Collectors.toSet());
        List<Seat> before = members.stream()
                .filter(member -> member.isActive() && countedUsers.contains(member.getAppUserId()))
                .map(member -> new Seat(member.getOrganizationId(), member.getResponsibility()))
                .toList();
        List<Seat> after = seatsAfter(target, request, members, countedUsers);
        for (Long organizationId : organizationIds) {
            for (MemberResponsibility responsibility : MemberResponsibility.values()) {
                Seat seat = new Seat(organizationId, responsibility);
                if (before.contains(seat) && !after.contains(seat)) {
                    throw new BusinessException(ErrorCode.CONFLICT, "변경하면 조직 '" + organizationName(organizationId)
                            + "'의 활성 " + label(responsibility) + " 담당자가 0명이 됩니다. "
                            + "새 담당자를 먼저 지정해 주세요.");
                }
            }
        }
    }

    /** 대상자를 뺀 다른 사람의 자리에, 요청이 반영된 대상자의 자리를 더한다. */
    private static List<Seat> seatsAfter(AppUser target, UserAssignmentRequest request,
            List<OrganizationMember> members, Set<Long> countedUsers) {
        List<Seat> seats = new ArrayList<>(members.stream()
                .filter(member -> member.isActive() && !member.getAppUserId().equals(target.getId())
                        && countedUsers.contains(member.getAppUserId()))
                .map(member -> new Seat(member.getOrganizationId(), member.getResponsibility()))
                .toList());
        if (!target.isActive() || request.appUserRole() != UserRole.ORG_MEMBER) {
            return seats;
        }
        Map<Long, MembershipAssignment> requested = request.memberships().stream()
                .collect(toMap(MembershipAssignment::organizationId, Function.identity()));
        members.stream()
                .filter(member -> member.getAppUserId().equals(target.getId()) && member.isActive()
                        && !requested.containsKey(member.getOrganizationId()))
                .forEach(member -> seats.add(new Seat(member.getOrganizationId(), member.getResponsibility())));
        requested.values().stream()
                .filter(MembershipAssignment::organizationMemberActive)
                .forEach(assignment -> seats.add(
                        new Seat(assignment.organizationId(), assignment.organizationMemberResponsibility())));
        return seats;
    }

    private String organizationName(Long organizationId) {
        return organizationRepository.findById(organizationId).map(Organization::getName)
                .orElse(String.valueOf(organizationId));
    }

    private static String label(MemberResponsibility responsibility) {
        return responsibility == MemberResponsibility.PRIMARY ? "정(PRIMARY)" : "부(BACKUP)";
    }

    /** 조직 하나의 정 또는 부 한 자리. 같은 자리가 여럿이어도 있는지만 본다. */
    private record Seat(Long organizationId, MemberResponsibility responsibility) {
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
