package com.g1_3.cellsure.global.auth;

import java.lang.annotation.ElementType;
import java.lang.annotation.Retention;
import java.lang.annotation.RetentionPolicy;
import java.lang.annotation.Target;

/**
 * 컨트롤러 파라미터에 인증 사용자의 app_user_id를 넣는다.
 * 사용자 ID는 요청 본문으로 받지 않고 서버가 정한다(API 명세 1.1).
 */
@Target(ElementType.PARAMETER)
@Retention(RetentionPolicy.RUNTIME)
public @interface CurrentUserId {
}
