package com.g1_3.cellsure.global.auth;

import java.lang.annotation.ElementType;
import java.lang.annotation.Retention;
import java.lang.annotation.RetentionPolicy;
import java.lang.annotation.Target;

import org.springframework.boot.webmvc.test.autoconfigure.WebMvcTest;
import org.springframework.context.annotation.Import;
import org.springframework.core.annotation.AliasFor;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.context.bean.override.mockito.MockitoBean;

import com.g1_3.cellsure.global.config.JacksonConfig;

/**
 * 컨트롤러 슬라이스 테스트 공통 설정. 운영과 같은 보안 체인(401 JSON·CSRF)을 켜고, 사용자는 개발용 X-User-Id 헤더로 넣는다.
 * 변경 요청(POST·PUT)은 .with(csrf())가 필요하다.
 */
@Target(ElementType.TYPE)
@Retention(RetentionPolicy.RUNTIME)
@WebMvcTest
@Import({JacksonConfig.class, SecurityConfig.class})
@TestPropertySource(properties = "cellsure.auth.dev-user-header=true")
@MockitoBean(types = GoogleOidcUserService.class)
public @interface ApiControllerTest {

    @AliasFor(annotation = WebMvcTest.class, attribute = "controllers")
    Class<?>[] value() default {};
}
