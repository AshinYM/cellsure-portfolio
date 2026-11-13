package com.g1_3.cellsure.domain.user.dto;

import java.time.OffsetDateTime;

import com.g1_3.cellsure.domain.user.entity.AppUser;
import com.g1_3.cellsure.domain.user.entity.UserRole;

/** API 명세 공통 스키마 User. OAuth subject는 내보내지 않는다. */
public record UserResponse(
        Long appUserId,
        String appUserEmail,
        String appUserDisplayName,
        UserRole appUserRole,
        boolean appUserActive,
        OffsetDateTime appUserCreatedAt,
        OffsetDateTime appUserUpdatedAt,
        int appUserRowVersion) {

    public static UserResponse from(AppUser user) {
        return new UserResponse(
                user.getId(),
                user.getEmail(),
                user.getDisplayName(),
                user.getRole(),
                user.isActive(),
                user.getCreatedAt(),
                user.getUpdatedAt(),
                user.getRowVersion());
    }
}
