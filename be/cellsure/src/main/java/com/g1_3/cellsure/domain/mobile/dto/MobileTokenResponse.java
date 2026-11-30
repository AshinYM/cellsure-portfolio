package com.g1_3.cellsure.domain.mobile.dto;

import java.time.OffsetDateTime;

/** 앱 토큰(CELL-216). 이 응답에서 한 번만 보인다. BE에는 해시만 남는다. */
public record MobileTokenResponse(String mobileToken, OffsetDateTime mobileTokenExpiresAt, Long appUserId) {
}
