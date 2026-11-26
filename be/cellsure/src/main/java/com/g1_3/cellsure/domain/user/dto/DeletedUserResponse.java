package com.g1_3.cellsure.domain.user.dto;

/** API-AUTH-07 사용자 삭제 응답. 삭제한 사용자 ID만 돌려준다. */
public record DeletedUserResponse(Long appUserId) {
}
