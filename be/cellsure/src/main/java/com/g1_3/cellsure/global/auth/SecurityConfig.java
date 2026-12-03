package com.g1_3.cellsure.global.auth;

import java.io.IOException;
import java.util.Map;
import java.util.Set;

import jakarta.servlet.http.HttpServletResponse;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.HttpMethod;
import org.springframework.http.MediaType;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.annotation.web.configurers.AbstractHttpConfigurer;
import org.springframework.security.web.SecurityFilterChain;
import org.springframework.security.oauth2.client.registration.ClientRegistrationRepository;
import org.springframework.security.oauth2.client.web.DefaultOAuth2AuthorizationRequestResolver;
import org.springframework.security.oauth2.client.web.OAuth2AuthorizationRequestRedirectFilter;
import org.springframework.security.oauth2.client.web.OAuth2AuthorizationRequestResolver;
import org.springframework.security.web.authentication.AnonymousAuthenticationFilter;

import com.g1_3.cellsure.domain.mobile.service.MobileAuthService;
import com.g1_3.cellsure.domain.user.repository.AppUserRepository;
import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.response.ApiResponse;

import tools.jackson.databind.json.JsonMapper;

/**
 * 인증(CELL-133, FR-M8-01, API-AUTH-01·02). 같은 도메인 서버 세션 쿠키 + Google OIDC 로그인, CSRF는 쿠키(XSRF-TOKEN)→헤더(X-XSRF-TOKEN).
 * 로그인 시작·콜백만 미인증으로 열고, 나머지 API는 인증이 없으면 로그인 화면으로 보내지 않고 401 JSON을 준다.
 * 세션 쿠키 속성(HttpOnly·Secure·SameSite=Lax)은 application.yml의 server.servlet.session.cookie에 있다.
 */
@Configuration
public class SecurityConfig {

    static final String AUTH_BASE = "/api/v1/auth";
    /** 복귀 경로가 없거나 잘못됐을 때의 FE 기본 경로. */
    static final String AFTER_LOGIN = "/";
    static final String AFTER_LOGIN_FAILURE = "/?login=failed";
    /** 앱 로그인 코드 교환·개발용 토큰(CELL-216). 세션 쿠키를 쓰지 않는다. */
    static final String[] MOBILE_TOKEN_PATHS = {AUTH_BASE + "/mobile/token", AUTH_BASE + "/mobile/dev-token"};
    static final String LOGOUT_PATH = AUTH_BASE + "/logout";
    /** 서블릿 컨테이너 기본 세션 쿠키 이름(application.yaml에서 바꾸지 않음). */
    static final String SESSION_COOKIE = "JSESSIONID";
    static final String[] HEALTH_PROBES = {"/actuator/health/readiness", "/actuator/health/liveness"};
    /** Google이 세션의 계정으로 바로 넘기지 않고 계정 선택 화면을 띄운다(한 브라우저에서 역할 계정 전환, CELL-170). */
    static final String GOOGLE_PROMPT = "select_account";

    private static final Logger log = LoggerFactory.getLogger(SecurityConfig.class);

    @Bean
    SecurityFilterChain securityFilterChain(HttpSecurity http, GoogleOidcUserService googleOidcUserService,
            JsonMapper jsonMapper, ObjectProvider<AppUserRepository> appUserRepository,
            ObjectProvider<MobileAuthService> mobileAuthService, ClientRegistrationRepository clientRegistrations,
            @Value("${cellsure.auth.dev-user-header:false}") boolean devUserHeader,
            @Value("${cellsure.auth.service-keys:}") String serviceKeys,
            @Value("${cellsure.auth.notification-services:}") String notificationServiceNames,
            @Value("${cellsure.auth.agent-run-services:}") String agentRunServiceNames) {
        Map<String, byte[]> keys = ServiceDelegationFilter.parseKeys(serviceKeys);
        Set<String> notificationServices = ServiceDelegationFilter.parseNotificationServices(notificationServiceNames, keys);
        Set<String> agentRunServices = ServiceDelegationFilter.parseAgentRunServices(agentRunServiceNames, keys,
                notificationServices);
        http
                .authorizeHttpRequests(auth -> auth
                        .requestMatchers(AUTH_BASE + "/**").permitAll()
                        // Kubernetes probe는 로그인 없이 부른다. 응답에 상세 정보는 없다(application.yaml management).
                        .requestMatchers(HttpMethod.GET, HEALTH_PROBES).permitAll()
                        // 알림 중계(API-NT-04·05)는 알림 전용 서비스 키만. 사람 세션은 로그인했어도 403(CELL-205).
                        .requestMatchers(ServiceDelegationFilter.OUTBOX_PATH, ServiceDelegationFilter.DELIVERY_PATH)
                        .hasRole(ServiceDelegationFilter.RELAY_ROLE)
                        // Agent 실행 큐·결과(API-AX-10·11)는 실행 전용 서비스 키만. 사람 세션은 403(PingPong 계약 C).
                        .requestMatchers(HttpMethod.GET, ServiceDelegationFilter.AGENT_RUN_QUEUE_PATH)
                        .hasRole(ServiceDelegationFilter.AGENT_RUN_ROLE)
                        .requestMatchers(HttpMethod.POST, ServiceDelegationFilter.AGENT_RUN_RESULT_PATH)
                        .hasRole(ServiceDelegationFilter.AGENT_RUN_ROLE)
                        // 검색 문서 적재(RAG 12/4)도 실행 전용 서비스 키만. 사람 세션은 403
                        .requestMatchers(HttpMethod.GET, ServiceDelegationFilter.SEARCH_INDEX_PENDING_PATH)
                        .hasRole(ServiceDelegationFilter.AGENT_RUN_ROLE)
                        .requestMatchers(HttpMethod.PUT, ServiceDelegationFilter.SEARCH_INDEX_SAVE_PATH)
                        .hasRole(ServiceDelegationFilter.AGENT_RUN_ROLE)
                        // 확정 이벤트(CELL-200 Q4)는 서비스 키만. 사람은 자기 제안을 /agent-proposals로 본다.
                        .requestMatchers(ServiceDelegationFilter.EVENTS_PATH)
                        .hasRole(ServiceDelegationFilter.EVENTS_ROLE)
                        // A2A 대화 기록(CELL-216)은 서비스 키만. 사람은 /agent-threads로 읽는다.
                        .requestMatchers(ServiceDelegationFilter.AGENT_MESSAGES_PATH)
                        .hasRole(ServiceDelegationFilter.AGENT_MESSAGES_ROLE)
                        .anyRequest().authenticated())
                .oauth2Login(login -> login
                        // 명세 경로: GET /api/v1/auth/google, GET /api/v1/auth/google/callback
                        // loginPage를 지정해야 Spring 기본 /login 화면이 생기지 않는다.
                        .loginPage(AUTH_BASE + "/google")
                        .authorizationEndpoint(endpoint -> endpoint.baseUri(AUTH_BASE)
                                .authorizationRequestResolver(selectAccountResolver(clientRegistrations)))
                        .redirectionEndpoint(endpoint -> endpoint.baseUri(AUTH_BASE + "/*/callback"))
                        .userInfoEndpoint(userInfo -> userInfo.oidcUserService(googleOidcUserService))
                        // 앱이 시작한 로그인이면 일회용 코드를 앱 딥링크로, 아니면 웹 FE로(CELL-216)
                        .successHandler(MobileLoginHandlers.success(mobileAuthService, AFTER_LOGIN))
                        .failureHandler(MobileLoginHandlers.failure(AFTER_LOGIN_FAILURE)))
                // 서비스 키 요청은 쿠키가 아니라 헤더로 인증하므로 CSRF 대상이 아니다. 틀린 키는 필터가 401로 막는다(CELL-200).
                .csrf(csrf -> {
                    csrf.spa();
                    if (!keys.isEmpty()) {
                        csrf.ignoringRequestMatchers(request -> request.getHeader(ServiceDelegationFilter.KEY_HEADER) != null);
                    }
                    // 앱 토큰(Authorization: Bearer)도 쿠키가 아니라 헤더로 인증한다. 코드 교환은 코드 자체가 비밀이다(CELL-216).
                    csrf.ignoringRequestMatchers(MobileTokenFilter::isMobileTokenRequest);
                    csrf.ignoringRequestMatchers(MOBILE_TOKEN_PATHS);
                })
                .exceptionHandling(errors -> errors
                        .authenticationEntryPoint((request, response, e) ->
                                writeError(response, jsonMapper, ErrorCode.UNAUTHENTICATED))
                        .accessDeniedHandler((request, response, e) ->
                                writeError(response, jsonMapper, ErrorCode.FORBIDDEN)))
                // 로그아웃(API-AUTH-08)은 POST + CSRF만. 세션을 끊고 세션 쿠키를 지운 뒤 화면 이동 없이 JSON으로 답한다.
                .logout(logout -> logout
                        .logoutUrl(LOGOUT_PATH)
                        .deleteCookies(SESSION_COOKIE)
                        .logoutSuccessHandler((request, response, authentication) ->
                                writeOk(response, jsonMapper)))
                .requestCache(AbstractHttpConfigurer::disable);
        if (!keys.isEmpty()) {
            // 사내 MCP 등 서비스가 사용자 대신 조회한다(CELL-198). 이름만 남기고 키는 남기지 않는다.
            // 저장소는 켤 때만 찾는다. 컨트롤러 조각 시험(@WebMvcTest)에는 저장소가 없다.
            log.info("서비스 대리 인증 켬: {}, 알림 중계: {}, Agent 실행: {}", keys.keySet(), notificationServices,
                    agentRunServices);
            http.addFilterBefore(new ServiceDelegationFilter(keys, notificationServices, agentRunServices,
                            appUserRepository.getObject(), jsonMapper),
                    AnonymousAuthenticationFilter.class);
        }
        MobileAuthService mobile = mobileAuthService.getIfAvailable();
        if (mobile != null) {
            // 앱 토큰(CELL-216). 서비스 키 다음, 개발 헤더 앞. 저장소가 없는 컨트롤러 조각 시험에서는 넣지 않는다.
            http.addFilterBefore(new MobileTokenFilter(mobile, jsonMapper), AnonymousAuthenticationFilter.class);
        }
        if (devUserHeader) {
            log.warn("cellsure.auth.dev-user-header가 켜져 있습니다. X-User-Id 헤더로 아무 사용자나 될 수 있으니 운영에서는 끄세요.");
            http.addFilterBefore(new DevUserHeaderFilter(), AnonymousAuthenticationFilter.class);
        }
        // 삭제된 사용자의 세션을 끊는다(CELL-199). 저장소가 없는 컨트롤러 조각 시험에서는 넣지 않는다.
        AppUserRepository users = appUserRepository.getIfAvailable();
        if (users != null) {
            http.addFilterAfter(new DeletedUserSessionFilter(users, jsonMapper), AnonymousAuthenticationFilter.class);
        }
        http.addFilterBefore(new WebLoginRedirectFilter(), OAuth2AuthorizationRequestRedirectFilter.class);
        return http.build();
    }

    private static OAuth2AuthorizationRequestResolver selectAccountResolver(ClientRegistrationRepository clientRegistrations) {
        DefaultOAuth2AuthorizationRequestResolver resolver =
                new DefaultOAuth2AuthorizationRequestResolver(clientRegistrations, AUTH_BASE);
        resolver.setAuthorizationRequestCustomizer(request ->
                request.additionalParameters(params -> params.put("prompt", GOOGLE_PROMPT)));
        return resolver;
    }

    private static void writeOk(HttpServletResponse response, JsonMapper jsonMapper) throws IOException {
        response.setStatus(HttpServletResponse.SC_OK);
        response.setContentType(MediaType.APPLICATION_JSON_VALUE);
        response.setCharacterEncoding("UTF-8");
        jsonMapper.writeValue(response.getOutputStream(), ApiResponse.ok(null));
    }

    private static void writeError(HttpServletResponse response, JsonMapper jsonMapper, ErrorCode code)
            throws IOException {
        writeError(response, jsonMapper, code, code.defaultMessage());
    }

    static void writeError(HttpServletResponse response, JsonMapper jsonMapper, ErrorCode code, String message)
            throws IOException {
        response.setStatus(code.status().value());
        response.setContentType(MediaType.APPLICATION_JSON_VALUE);
        response.setCharacterEncoding("UTF-8");
        jsonMapper.writeValue(response.getOutputStream(), ApiResponse.fail(code, message));
    }
}
