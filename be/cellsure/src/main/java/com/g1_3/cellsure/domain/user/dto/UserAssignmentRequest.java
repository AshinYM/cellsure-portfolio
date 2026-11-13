package com.g1_3.cellsure.domain.user.dto;

import java.util.List;

import com.g1_3.cellsure.domain.user.entity.MemberResponsibility;
import com.g1_3.cellsure.domain.user.entity.UserRole;

/**
 * API 명세 UserAssignmentInput(API-AUTH-05 요청 본문).
 * 필수값 누락은 서비스가 INVALID_REQUEST로 막고, 정해진 코드가 아닌 역할·책임 값은 JSON 해석 단계에서 막힌다.
 */
public record UserAssignmentRequest(
        UserRole appUserRole,
        Integer appUserRowVersion,
        List<MembershipAssignment> memberships) {

    /** API 명세 RoleAssignment. 기존 배정이면 row_version 필수, 새 배정이면 생략 */
    public record MembershipAssignment(
            Long organizationId,
            MemberResponsibility organizationMemberResponsibility,
            Boolean organizationMemberActive,
            Integer organizationMemberRowVersion) {
    }
}
