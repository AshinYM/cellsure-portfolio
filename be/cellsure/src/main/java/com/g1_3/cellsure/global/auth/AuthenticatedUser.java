package com.g1_3.cellsure.global.auth;

/** 인증 컨텍스트의 사용자. Google 로그인과 개발용 헤더가 같은 모양으로 app_user_id를 준다. */
public interface AuthenticatedUser {

    long appUserId();
}
