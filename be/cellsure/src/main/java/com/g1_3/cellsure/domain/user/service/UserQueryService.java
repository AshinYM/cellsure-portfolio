package com.g1_3.cellsure.domain.user.service;

import static java.util.stream.Collectors.groupingBy;
import static java.util.stream.Collectors.toMap;

import java.util.List;
import java.util.Map;
import java.util.function.Function;

import org.springframework.data.domain.Limit;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.user.dto.IdentityResponse;
import com.g1_3.cellsure.domain.user.dto.MembershipResponse;
import com.g1_3.cellsure.domain.user.dto.OrganizationResponse;
import com.g1_3.cellsure.domain.user.dto.UserResponse;
import com.g1_3.cellsure.domain.user.entity.AppUser;
import com.g1_3.cellsure.domain.user.entity.Organization;
import com.g1_3.cellsure.domain.user.entity.OrganizationMember;
import com.g1_3.cellsure.domain.user.repository.AppUserRepository;
import com.g1_3.cellsure.domain.user.repository.OrganizationMemberRepository;
import com.g1_3.cellsure.domain.user.repository.OrganizationRepository;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.response.CursorPage;

/**
 * 현재 사용자(API-AUTH-03), 사용자 목록(API-AUTH-04), 허용 조직 목록(API-AUTH-06) 조회와
 * 역할별 열람 범위(FR-M8-03): 경영기획은 전체, 조직 담당자는 자기·자기 조직.
 */
@Service
@Transactional(readOnly = true)
public class UserQueryService {

    /** 커서를 생략하면 처음부터 읽는다. id는 1부터 매겨진다(identity). */
    private static final long FIRST_CURSOR = 0L;

    private final AppUserRepository appUserRepository;
    private final OrganizationRepository organizationRepository;
    private final OrganizationMemberRepository organizationMemberRepository;

    public UserQueryService(AppUserRepository appUserRepository, OrganizationRepository organizationRepository,
            OrganizationMemberRepository organizationMemberRepository) {
        this.appUserRepository = appUserRepository;
        this.organizationRepository = organizationRepository;
        this.organizationMemberRepository = organizationMemberRepository;
    }

    public IdentityResponse me(long actorId) {
        return identityOf(requireActiveUser(actorId));
    }

    public CursorPage<IdentityResponse> listUsers(long actorId, Long cursor, Integer pageSize) {
        requirePlanner(actorId);
        List<AppUser> fetched = appUserRepository.findByIdGreaterThanOrderByIdAsc(
                startAfter(cursor), CursorPage.fetchLimit(pageSize));
        return CursorPage.of(fetched, pageSize, AppUser::getId).map(this::identitiesOf);
    }

    public CursorPage<OrganizationResponse> listOrganizations(long actorId, Long cursor, Integer pageSize) {
        AppUser actor = requireActiveUser(actorId);
        Limit limit = CursorPage.fetchLimit(pageSize);
        List<Organization> fetched = actor.isPlanner()
                ? organizationRepository.findByIdGreaterThanOrderByIdAsc(startAfter(cursor), limit)
                : ownOrganizations(actor.getId(), startAfter(cursor), limit);
        return CursorPage.of(fetched, pageSize, Organization::getId)
                .map(page -> page.stream().map(OrganizationResponse::from).toList());
    }

    /** 로그인 사용자가 사용자 테이블에 없으면 미인증, 비활성 계정이면 접근 거부. */
    public AppUser requireActiveUser(long actorId) {
        AppUser user = appUserRepository.findById(actorId)
                .orElseThrow(() -> new BusinessException(ErrorCode.UNAUTHENTICATED));
        if (!user.isActive()) {
            throw new BusinessException(ErrorCode.FORBIDDEN, "비활성화된 계정입니다.");
        }
        return user;
    }

    public AppUser requirePlanner(long actorId) {
        AppUser user = requireActiveUser(actorId);
        if (!user.isPlanner()) {
            throw new BusinessException(ErrorCode.FORBIDDEN, "경영기획 담당자만 할 수 있습니다.");
        }
        return user;
    }

    public IdentityResponse identityOf(AppUser user) {
        return identitiesOf(List.of(user)).getFirst();
    }

    /** 사용자 수와 관계없이 배정·조직을 한 번씩만 읽는다(N+1 방지). */
    private List<IdentityResponse> identitiesOf(List<AppUser> users) {
        List<Long> userIds = users.stream().map(AppUser::getId).toList();
        List<OrganizationMember> members = organizationMemberRepository.findByAppUserIdInOrderByIdAsc(userIds);
        Map<Long, List<OrganizationMember>> membersByUser =
                members.stream().collect(groupingBy(OrganizationMember::getAppUserId));
        Map<Long, Organization> organizationsById = organizationsOf(members);
        return users.stream()
                .map(user -> identityOf(user, membersByUser.getOrDefault(user.getId(), List.of()), organizationsById))
                .toList();
    }

    private Map<Long, Organization> organizationsOf(List<OrganizationMember> members) {
        List<Long> organizationIds = members.stream().map(OrganizationMember::getOrganizationId).distinct().toList();
        if (organizationIds.isEmpty()) {
            return Map.of();
        }
        return organizationRepository.findAllById(organizationIds).stream()
                .collect(toMap(Organization::getId, Function.identity()));
    }

    private static IdentityResponse identityOf(AppUser user, List<OrganizationMember> members,
            Map<Long, Organization> organizationsById) {
        return new IdentityResponse(
                UserResponse.from(user),
                members.stream().map(MembershipResponse::from).toList(),
                // 해제된 배정은 다시 활성화할 수 있게 memberships에는 남기되, 담당 조직으로는 보여 주지 않는다.
                members.stream().filter(OrganizationMember::isActive)
                        .map(m -> OrganizationResponse.from(organizationsById.get(m.getOrganizationId())))
                        .toList());
    }

    /** 조직 담당자는 현재(active) 배정된 조직만 본다. 첨부2·3 권한 매핑은 TBD(D-20)라 따로 넓히지 않는다. */
    private List<Organization> ownOrganizations(long userId, long after, Limit limit) {
        List<Long> organizationIds = organizationMemberRepository.findByAppUserIdAndActiveTrue(userId).stream()
                .map(OrganizationMember::getOrganizationId).toList();
        if (organizationIds.isEmpty()) {
            return List.of();
        }
        return organizationRepository.findByIdInAndIdGreaterThanOrderByIdAsc(organizationIds, after, limit);
    }

    private static long startAfter(Long cursor) {
        return cursor == null ? FIRST_CURSOR : cursor;
    }
}
