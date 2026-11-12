package com.g1_3.cellsure.domain.user.dto;

import java.util.List;

/**
 * API 명세 공통 스키마 Identity: 사용자 + 담당 배정(해제된 배정 포함) + 현재 담당 조직(활성 배정만).
 * 해제된 배정도 내려야 경영기획이 row_version을 들고 다시 활성화할 수 있다.
 */
public record IdentityResponse(
        UserResponse user,
        List<MembershipResponse> memberships,
        List<OrganizationResponse> organizations) {

    public IdentityResponse {
        memberships = List.copyOf(memberships);
        organizations = List.copyOf(organizations);
    }
}
