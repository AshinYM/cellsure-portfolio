package com.g1_3.cellsure.domain.user.service;

import static java.util.stream.Collectors.toMap;

import java.time.Clock;
import java.time.OffsetDateTime;
import java.util.Collection;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.TreeSet;
import java.util.function.Function;
import java.util.stream.Collectors;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.audit.entity.AuditEvent;
import com.g1_3.cellsure.domain.audit.repository.AuditEventRepository;
import com.g1_3.cellsure.domain.user.dto.IdentityResponse;
import com.g1_3.cellsure.domain.user.dto.PrimaryReplacementRequest;
import com.g1_3.cellsure.domain.user.dto.PrimaryReplacementRequest.PreviousPrimaryAfter;
import com.g1_3.cellsure.domain.user.dto.PrimaryReplacementResponse;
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
 * - 경영기획은 자기 역할도 바꿀 수 있다(11/25 PM 결정, D-20). 대신 변경 뒤 어느 조직의 활성 정(PRIMARY)이 0명이
 *   되거나 활성 경영기획이 2명 미만이 되면 CONFLICT로 거부하고 아무것도 바꾸지 않는다(기획서 3장, 12/1 PM 결정).
 *   부(BACKUP)는 선택 배정이므로 0명이 되어도 허용한다.
 *   줄이는 변경만 막으므로, 정이 처음부터 없는 조직이나 경영기획 1명뿐인 초기 상태에서도 배정해 나갈 수 있다.
 * - 정 인원은 활성 사용자이고 역할이 조직 담당자인 사람의 활성 배정만 센다.
 * - 중복 지정 차단(UI-02, FR-M8-02, FN-SY-01): 조직(사업부)마다 활성 정·부는 각각 최대 한 명, 조직 담당자 한 명의
 *   활성 담당 조직은 최대 한 곳이다. 신규 배정·재활성화·조직 이동·역할 변경 모두 저장한 뒤의 상태로 검사하고,
 *   어기면 CONFLICT로 거부해 배정과 감사 기록을 함께 롤백한다. 경영기획 역할의 배정은 정·부 자리로 세지 않는다.
 *   대상자가 새로 만든 중복만 막으므로, 다른 사람들 사이에 이미 있던 중복은 정리 전까지 그대로 둔다.
 * - 같은 조직 자리를 두 요청이 동시에 채우면 경영기획 행과 조직 행 잠금으로 한 줄로 세워 하나만 성공한다.
 * - 책임 정 교체(replacePrimary)는 기존 정 해제와 새 정 지정을 한 트랜잭션으로 한다. 정 단독 해제는 계속 막는다.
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
        lockOrganizations(List.of(target.getId()), request.memberships().stream()
                .map(MembershipAssignment::organizationId).collect(Collectors.toSet()));
        requireMinimumPlanners(planners, target, request.appUserRole());
        requireMinimumMembers(target, request);

        OffsetDateTime now = OffsetDateTime.now(clock);
        target.changeRole(request.appUserRole(), now);
        applyMemberships(target.getId(), request.memberships(), now);
        recordAudit(actorId, target.getId(), now);

        // 응답의 row_version이 증가한 값이 되도록, 또 저장 후 상태를 검사하도록 먼저 DB에 반영한다.
        appUserRepository.flush();
        requireNoDuplicateAssignment(target);
        return userQueryService.identityOf(target);
    }

    /**
     * 조직의 책임 정을 한 번에 교체한다(12/3 확정 정책). 기존 정은 해제(RELEASE, 배정 행과 이력은 남김)하거나
     * 같은 조직의 부(BACKUP)로 내리고, 새 정은 조직 담당자로 지정한다. 새 정이 그 조직의 부였다면 승격하며 맞바꿈도 된다.
     * 화면이 본 기존 정·배정 버전이나 새 정 사용자 버전이 지금과 다르면 CONFLICT다. 기존 정이 있는데 current_primary_*를
     * 빼고 보내도 기존 정과 달라 CONFLICT이므로 덮어쓸 수 없다. 저장 뒤 두 사람 모두 중복 검사를 하고, 어기면
     * 기존 정 처리·새 정 지정·역할 변경·감사 기록을 함께 롤백한다.
     */
    @Transactional
    public PrimaryReplacementResponse replacePrimary(long actorId, long organizationId,
            PrimaryReplacementRequest request) {
        userQueryService.requirePlanner(actorId);
        validate(request);

        List<AppUser> planners = appUserRepository.findByRoleForUpdate(UserRole.PLANNER);
        Map<Long, AppUser> users = lockReplacementUsers(request);
        lockOrganizations(users.keySet(), Set.of(organizationId));
        AppUser newPrimary = users.get(request.appUserId());
        RowVersions.verify(request.appUserRowVersion(), newPrimary.getRowVersion());
        if (!newPrimary.isActive()) {
            throw new BusinessException(ErrorCode.CONFLICT, "비활성 사용자는 책임 정으로 지정할 수 없습니다.");
        }
        requireMinimumPlanners(planners, newPrimary, UserRole.ORG_MEMBER);

        List<OrganizationMember> members =
                organizationMemberRepository.findByOrganizationIdInOrderByIdAsc(List.of(organizationId));
        OrganizationMember current = requireCurrentPrimary(members, request);

        OffsetDateTime now = OffsetDateTime.now(clock);
        if (current != null) {
            if (request.currentPrimaryAfter() == PreviousPrimaryAfter.BACKUP) {
                current.change(MemberResponsibility.BACKUP, true, now);
            } else {
                current.change(MemberResponsibility.PRIMARY, false, now);
            }
            recordAudit(actorId, current.getAppUserId(), now);
        }
        newPrimary.changeRole(UserRole.ORG_MEMBER, now);
        members.stream().filter(member -> member.getAppUserId().equals(newPrimary.getId())).findFirst()
                .ifPresentOrElse(member -> member.change(MemberResponsibility.PRIMARY, true, now),
                        () -> organizationMemberRepository.save(OrganizationMember.create(organizationId,
                                newPrimary.getId(), MemberResponsibility.PRIMARY, true, now)));
        recordAudit(actorId, newPrimary.getId(), now);

        appUserRepository.flush();
        requireNoDuplicateAssignment(newPrimary);
        AppUser previous = current == null ? null : users.get(current.getAppUserId());
        if (previous != null) {
            requireNoDuplicateAssignment(previous);
        }
        return new PrimaryReplacementResponse(userQueryService.identityOf(newPrimary),
                previous == null ? null : userQueryService.identityOf(previous));
    }

    /** 새 정과 기존 정을 ID 순서로 잠근다(교착을 피하려고 순서를 고정한다). */
    private Map<Long, AppUser> lockReplacementUsers(PrimaryReplacementRequest request) {
        Set<Long> userIds = new TreeSet<>();
        userIds.add(request.appUserId());
        if (request.currentPrimaryAppUserId() != null) {
            userIds.add(request.currentPrimaryAppUserId());
        }
        Map<Long, AppUser> users = new LinkedHashMap<>();
        for (Long userId : userIds) {
            users.put(userId, appUserRepository.findByIdForUpdate(userId)
                    .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND)));
        }
        return users;
    }

    /**
     * 지금 세는 활성 정이 화면이 본 기존 정과 같은지 본다. 정이 없는 조직이면 요청의 기존 정도 비어 있어야 한다.
     * 다른 사람들 사이에 정이 이미 여럿이면 어느 쪽을 바꿀지 정할 수 없으므로 먼저 정리하게 한다.
     */
    private OrganizationMember requireCurrentPrimary(List<OrganizationMember> members,
            PrimaryReplacementRequest request) {
        Set<Long> counted = appUserRepository.findAllById(members.stream().map(OrganizationMember::getAppUserId)
                        .collect(Collectors.toSet())).stream()
                .filter(UserAssignmentService::countsAsMember)
                .map(AppUser::getId)
                .collect(Collectors.toSet());
        List<OrganizationMember> primaries = members.stream()
                .filter(member -> isActivePrimary(member) && counted.contains(member.getAppUserId()))
                .toList();
        if (primaries.size() > 1) {
            throw new BusinessException(ErrorCode.CONFLICT,
                    "이 조직에는 활성 정(PRIMARY)이 여러 명 있습니다. 중복 배정을 먼저 정리해 주세요.");
        }
        OrganizationMember current = primaries.isEmpty() ? null : primaries.get(0);
        Long currentUserId = current == null ? null : current.getAppUserId();
        if (!Objects.equals(currentUserId, request.currentPrimaryAppUserId())) {
            throw new BusinessException(ErrorCode.CONFLICT, "책임 정이 그사이 바뀌었습니다. 새로 불러온 뒤 다시 시도하세요.");
        }
        if (current != null) {
            RowVersions.verify(request.currentPrimaryOrganizationMemberRowVersion(), current.getRowVersion());
        }
        return current;
    }

    private void recordAudit(long actorId, long targetUserId, OffsetDateTime now) {
        auditEventRepository.save(
                AuditEvent.record(actorId, AUDIT_ACTION, AUDIT_TARGET_TYPE, String.valueOf(targetUserId), now));
    }

    /**
     * 요청 조직과, 바뀌는 사용자들이 배정된 조직 행을 id 순으로 한 번에 잠근다. 요청 조직이 없으면 NOT_FOUND다.
     * 배정 변경과 정 교체 모두 경영기획 행 → 사용자 행(id 순) → 조직 행(id 순)으로 잠가 순서가 늘 같다.
     */
    private void lockOrganizations(Collection<Long> userIds, Set<Long> requested) {
        Set<Long> organizationIds = new TreeSet<>(requested);
        organizationMemberRepository.findByAppUserIdInOrderByIdAsc(userIds)
                .forEach(member -> organizationIds.add(member.getOrganizationId()));
        if (organizationIds.isEmpty()) {
            return;
        }
        Set<Long> found = organizationRepository.findAllByIdForUpdate(organizationIds).stream()
                .map(Organization::getId)
                .collect(Collectors.toSet());
        if (!found.containsAll(requested)) {
            throw new BusinessException(ErrorCode.NOT_FOUND, "없는 조직이 포함되어 있습니다.");
        }
    }

    /**
     * 저장 뒤 대상자가 활성 조직 담당자라면, 활성 담당 조직이 한 곳 이하이고 그 조직의 같은 책임 자리(정 또는 부)에
     * 다른 활성 조직 담당자가 없어야 한다. 어기면 CONFLICT로 거부해 이 요청의 변경을 모두 롤백한다.
     */
    private void requireNoDuplicateAssignment(AppUser target) {
        if (!countsAsMember(target)) {
            return;
        }
        List<OrganizationMember> active = organizationMemberRepository.findByAppUserIdAndActiveTrue(target.getId());
        if (active.size() > 1) {
            throw new BusinessException(ErrorCode.CONFLICT,
                    "조직 담당자는 활성 담당 조직을 한 곳만 맡을 수 있습니다. 다른 조직 배정을 먼저 해제해 주세요.");
        }
        for (OrganizationMember mine : active) {
            List<OrganizationMember> sameSlot =
                    organizationMemberRepository.findByOrganizationIdInOrderByIdAsc(List.of(mine.getOrganizationId()))
                            .stream()
                            .filter(member -> member.isActive() && member.getResponsibility() == mine.getResponsibility()
                                    && !member.getAppUserId().equals(target.getId()))
                            .toList();
            if (sameSlot.isEmpty()) {
                continue;
            }
            appUserRepository.findAllById(sameSlot.stream().map(OrganizationMember::getAppUserId).toList()).stream()
                    .filter(UserAssignmentService::countsAsMember)
                    .findFirst()
                    .ifPresent(holder -> {
                        throw new BusinessException(ErrorCode.CONFLICT, "조직 '" + organizationName(mine.getOrganizationId())
                                + "'의 책임 " + slotName(mine.getResponsibility()) + " 이미 " + holder.getDisplayName()
                                + "님이 맡고 있습니다. 기존 담당자를 먼저 해제하거나 교체해 주세요.");
                    });
        }
    }

    private static String slotName(MemberResponsibility responsibility) {
        return responsibility == MemberResponsibility.PRIMARY ? "정(PRIMARY)은" : "부(BACKUP)는";
    }

    /** 정·부 자리로 세는 사람: 활성 사용자이고 역할이 조직 담당자다. 경영기획은 정·부 구분을 요구하지 않는다. */
    private static boolean countsAsMember(AppUser user) {
        return user.isActive() && user.getRole() == UserRole.ORG_MEMBER;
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

    /** 대상자가 지금 배정됐거나 새로 배정될 조직마다, 변경 전에 있던 활성 정(PRIMARY)이 0명이 되는지 본다. */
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
                .filter(UserAssignmentService::countsAsMember)
                .map(AppUser::getId)
                .collect(Collectors.toSet());
        Set<Long> before = members.stream()
                .filter(member -> isActivePrimary(member) && countedUsers.contains(member.getAppUserId()))
                .map(OrganizationMember::getOrganizationId)
                .collect(Collectors.toSet());
        Set<Long> after = primaryOrganizationsAfter(target, request, members, countedUsers);
        for (Long organizationId : organizationIds) {
            if (before.contains(organizationId) && !after.contains(organizationId)) {
                throw new BusinessException(ErrorCode.CONFLICT, "변경하면 조직 '" + organizationName(organizationId)
                        + "'의 활성 정(PRIMARY) 담당자가 0명이 됩니다. 새 정 담당자를 먼저 지정해 주세요.");
            }
        }
    }

    /** 대상자를 뺀 다른 사람의 활성 정(PRIMARY) 조직에, 요청이 반영된 대상자의 활성 정 조직을 더한다. */
    private static Set<Long> primaryOrganizationsAfter(AppUser target, UserAssignmentRequest request,
            List<OrganizationMember> members, Set<Long> countedUsers) {
        Set<Long> organizations = members.stream()
                .filter(member -> isActivePrimary(member) && !member.getAppUserId().equals(target.getId())
                        && countedUsers.contains(member.getAppUserId()))
                .map(OrganizationMember::getOrganizationId)
                .collect(Collectors.toCollection(HashSet::new));
        if (!target.isActive() || request.appUserRole() != UserRole.ORG_MEMBER) {
            return organizations;
        }
        Map<Long, MembershipAssignment> requested = request.memberships().stream()
                .collect(toMap(MembershipAssignment::organizationId, Function.identity()));
        members.stream()
                .filter(member -> member.getAppUserId().equals(target.getId()) && isActivePrimary(member)
                        && !requested.containsKey(member.getOrganizationId()))
                .forEach(member -> organizations.add(member.getOrganizationId()));
        requested.values().stream()
                .filter(assignment -> assignment.organizationMemberActive()
                        && assignment.organizationMemberResponsibility() == MemberResponsibility.PRIMARY)
                .forEach(assignment -> organizations.add(assignment.organizationId()));
        return organizations;
    }

    private static boolean isActivePrimary(OrganizationMember member) {
        return member.isActive() && member.getResponsibility() == MemberResponsibility.PRIMARY;
    }

    private String organizationName(Long organizationId) {
        return organizationRepository.findById(organizationId).map(Organization::getName)
                .orElse(String.valueOf(organizationId));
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

    private static void validate(PrimaryReplacementRequest request) {
        if (request.appUserId() == null || request.appUserRowVersion() == null) {
            throw invalid("새 정 사용자와 row_version은 필수입니다.");
        }
        boolean hasCurrent = request.currentPrimaryAppUserId() != null;
        if (hasCurrent != (request.currentPrimaryOrganizationMemberRowVersion() != null)
                || hasCurrent != (request.currentPrimaryAfter() != null)) {
            throw invalid("기존 정의 사용자, 배정 row_version, 처리 방식은 함께 보내거나 함께 비워야 합니다.");
        }
        if (request.appUserId().equals(request.currentPrimaryAppUserId())) {
            throw invalid("새 정과 기존 정이 같은 사람입니다.");
        }
    }

    private static BusinessException invalid(String message) {
        return new BusinessException(ErrorCode.INVALID_REQUEST, message);
    }
}
