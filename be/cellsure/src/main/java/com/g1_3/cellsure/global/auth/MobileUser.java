package com.g1_3.cellsure.global.auth;

/** 앱 토큰으로 로그인한 사람(CELL-216). 사람 로그인과 권한이 같고, 기기 등록·로그아웃에 쓸 앱 세션 ID를 더 안다. */
public record MobileUser(long appUserId, long mobileSessionId) implements AuthenticatedUser {
}
