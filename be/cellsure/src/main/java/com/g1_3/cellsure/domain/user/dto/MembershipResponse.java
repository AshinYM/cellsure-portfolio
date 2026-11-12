package com.g1_3.cellsure.domain.user.dto;

import java.time.OffsetDateTime;

import com.g1_3.cellsure.domain.user.entity.MemberResponsibility;
import com.g1_3.cellsure.domain.user.entity.OrganizationMember;

/** API 명세 공통 스키마 Membership */
public record MembershipResponse(
        Long organizationMemberId,
        Long organizationId,
        Long appUserId,
        MemberResponsibility organizationMemberResponsibility,
        boolean organizationMemberReceivePing,
        boolean organizationMemberActive,
        OffsetDateTime organizationMemberAssignedAt,
        OffsetDateTime organizationMemberUpdatedAt,
        int organizationMemberRowVersion) {

    public static MembershipResponse from(OrganizationMember member) {
        return new MembershipResponse(
                member.getId(),
                member.getOrganizationId(),
                member.getAppUserId(),
                member.getResponsibility(),
                member.isReceivePing(),
                member.isActive(),
                member.getAssignedAt(),
                member.getUpdatedAt(),
                member.getRowVersion());
    }
}
