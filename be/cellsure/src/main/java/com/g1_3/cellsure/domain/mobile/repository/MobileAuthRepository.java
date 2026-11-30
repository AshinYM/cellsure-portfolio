package com.g1_3.cellsure.domain.mobile.repository;

import java.time.OffsetDateTime;
import java.util.Collection;
import java.util.List;
import java.util.Optional;

import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

/**
 * 앱 로그인(일회용 코드·앱 토큰)과 푸시 기기(CELL-216). 코드·토큰은 SHA-256 hex만 다룬다.
 * SQL은 resources/mapper/mobile/MobileAuthRepository.xml에 있다.
 */
@Mapper
public interface MobileAuthRepository {

    int insertCode(@Param("hash") String hash, @Param("appUserId") long appUserId,
            @Param("expiresAt") OffsetDateTime expiresAt);

    /** 쓰지 않았고 만료 전인 코드를 쓴 것으로 바꾸고 사용자 ID를 돌려준다. 동시에 두 번 바꿔도 한 번만 성공한다. */
    Optional<Long> useCode(@Param("hash") String hash, @Param("now") OffsetDateTime now);

    long insertSession(@Param("appUserId") long appUserId, @Param("hash") String hash,
            @Param("expiresAt") OffsetDateTime expiresAt);

    /** 살아 있는 세션(만료 전, 끊지 않음, 활성 사용자). 찾으면 마지막 사용 시각을 바꾼다. */
    Optional<ActiveSession> touchSession(@Param("hash") String hash, @Param("now") OffsetDateTime now);

    int revokeSession(@Param("id") long id, @Param("now") OffsetDateTime now);

    int deleteDevicesOfSession(@Param("sessionId") long sessionId);

    /** 같은 푸시 토큰은 마지막으로 등록한 세션 것이다(기기를 다른 계정으로 다시 로그인한 경우). */
    int upsertDevice(@Param("sessionId") long sessionId, @Param("appUserId") long appUserId,
            @Param("pushToken") String pushToken, @Param("platform") String platform, @Param("now") OffsetDateTime now);

    /** 알림 중계(API-NT-04)가 받는 사람마다 보낼 기기 토큰. 살아 있는 세션의 기기만. */
    List<DeviceToken> findPushTokens(@Param("appUserIds") Collection<Long> appUserIds, @Param("now") OffsetDateTime now);

    record ActiveSession(Long mobileSessionId, Long appUserId) {
    }

    record DeviceToken(Long appUserId, String pushToken) {
    }
}
