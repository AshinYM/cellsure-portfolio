package com.g1_3.cellsure.domain.user.dto;

import java.time.OffsetDateTime;

import com.g1_3.cellsure.domain.user.entity.Organization;

/** API 명세 공통 스키마 Organization */
public record OrganizationResponse(
        Long organizationId,
        String organizationKey,
        String organizationKind,
        String organizationName,
        boolean organizationActive,
        OffsetDateTime organizationCreatedAt,
        OffsetDateTime organizationUpdatedAt,
        int organizationRowVersion) {

    public static OrganizationResponse from(Organization organization) {
        return new OrganizationResponse(
                organization.getId(),
                organization.getKey(),
                organization.getKind(),
                organization.getName(),
                organization.isActive(),
                organization.getCreatedAt(),
                organization.getUpdatedAt(),
                organization.getRowVersion());
    }
}
