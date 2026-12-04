package com.g1_3.cellsure.global.auth;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.HexFormat;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.regex.Pattern;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpMethod;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.web.filter.OncePerRequestFilter;

import com.g1_3.cellsure.domain.user.entity.AppUser;
import com.g1_3.cellsure.domain.user.repository.AppUserRepository;
import com.g1_3.cellsure.global.error.ErrorCode;

import tools.jackson.databind.json.JsonMapper;

/**
 * 서비스 계정 대리 인증(CELL-198). 사내 MCP 서버(AX)가 사내 IdP 토큰으로 확인한 사용자 대신 BE를 부른다.
 * - X-Service-Key: 등록된 서비스 키. 설정(cellsure.auth.service-keys)에는 SHA-256 해시만 둔다
 * - X-On-Behalf-Of: 대신할 app_user_id. 활성 사용자여야 하고, 권한은 그 사용자 기준 그대로다
 * - 읽기(GET)만 허용한다. 쓰기는 Agent 제안 만들기(POST /api/v1/agent-proposals, CELL-200) 하나뿐이다.
 *   유사 소명 검색(POST /api/v1/search-documents/search, 12/4)은 질문 벡터를 본문에 싣는 읽기라 POST를 허용한다.
 *   AX의 확정(쓰기)은 사람이 자기 로그인으로 한다(AX 4장)
 * 키가 틀리면 다른 인증으로 넘어가지 않고 401이다. 키를 보냈다는 것은 서비스로 부르겠다는 뜻이기 때문이다.
 *
 * 알림 전용 키(CELL-205, API-NT-04·05, 11/26 PM): cellsure.auth.notification-services에 적힌 이름의 키는
 * 알림 중계 두 경로만 쓴다. 사용자를 대신하지 않으므로 X-On-Behalf-Of를 받지 않는다.
 * 다른 서비스 키는 알림 중계 경로를 쓸 수 없다(403). 사람 세션은 SecurityConfig가 역할로 막는다(403).
 *
 * 확정 이벤트 조회(CELL-200 Q4, 11/26 PM): 알림 전용이 아닌 서비스 키는 GET /api/v1/agent-proposals/events를
 * 사용자 대신 없이 부를 수 있다. AX가 사람이 FE에서 확정한 제안을 알아 A2A 후속을 보내기 위해서다.
 * 같은 키로 A2A 대화 기록(POST /api/v1/agent-messages, CELL-216)도 사용자 대신 없이 남긴다.
 * 내용 없이 ID·종류·결과만 돌려준다. 사람 세션은 SecurityConfig가 역할로 막는다(403).
 *
 * 실행 전용 키(PingPong 계약 C, API-AX-10·11, 11/27 PM): cellsure.auth.agent-run-services에 적힌 이름의 키는
 * Agent 실행 요청 큐 읽기와 결과 기록, 검색 문서 적재(GET pending·PUT, RAG 12/4)만 쓴다. 사용자를 대신하지 않는다. 다른 서비스 키는 이 경로들을 쓸 수 없다(403).
 */
class ServiceDelegationFilter extends OncePerRequestFilter {

    static final String KEY_HEADER = "X-Service-Key";
    static final String USER_HEADER = "X-On-Behalf-Of";
    /** 서비스가 쓸 수 있는 유일한 경로. 제안을 만들 뿐 상태를 바꾸지 않는다(확정은 사람 세션만). */
    static final String PROPOSAL_PATH = "/api/v1/agent-proposals";

    static final String OUTBOX_PATH = "/api/v1/notifications/outbox";
    static final String DELIVERY_PATH = "/api/v1/notifications/{id}/delivery";
    private static final Pattern DELIVERY_PATTERN =
            Pattern.compile("^/api/v1/notifications/[0-9]+/delivery$");
    /** 알림 중계기에게만 주는 권한. 알림 중계 경로는 이 권한만 들어온다(SecurityConfig). */
    static final String RELAY_ROLE = "NOTIFICATION_RELAY";

    static final String AGENT_RUN_QUEUE_PATH = "/api/v1/agent-runs/queue";
    static final String AGENT_RUN_RESULT_PATH = "/api/v1/agent-runs/*/result";
    private static final Pattern AGENT_RUN_RESULT_PATTERN = Pattern.compile("^/api/v1/agent-runs/[0-9]+/result$");
    /** 검색 문서 적재(RAG 2단계 12/4, WBS 4.6.1). AX 색인 작업이 run-worker 안에서 실행 전용 키로 부른다. */
    static final String SEARCH_INDEX_PENDING_PATH = "/api/v1/search-documents/pending";
    static final String SEARCH_INDEX_SAVE_PATH = "/api/v1/search-documents";
    /** 유사 소명 검색. 질문 벡터를 본문에 실어야 해 POST지만 읽기 전용이다(대리 키 + 사용자 대신). */
    static final String SEARCH_PATH = "/api/v1/search-documents/search";
    /** Agent 실행기에게만 주는 권한. 큐·결과 경로는 이 권한만 들어온다(SecurityConfig). */
    static final String AGENT_RUN_ROLE = "AGENT_RUN_WORKER";

    static final String EVENTS_PATH = "/api/v1/agent-proposals/events";
    /** 확정 이벤트를 읽는 서비스에게만 주는 권한(SecurityConfig). */
    static final String EVENTS_ROLE = "AGENT_PROPOSAL_EVENTS";

    /** A2A 대화 기록(CELL-216). 대화는 Agent끼리의 것이라 사용자를 대신하지 않는다. */
    static final String AGENT_MESSAGES_PATH = "/api/v1/agent-messages";
    static final String AGENT_MESSAGES_ROLE = "AGENT_MESSAGE_WRITER";

    /** A2A 대화 기록 서비스. 사용자가 아니므로 AuthenticatedUser가 아니다. */
    record AgentMessageWriter(String service) {
    }

    private static final Logger log = LoggerFactory.getLogger(ServiceDelegationFilter.class);

    record DelegatedUser(long appUserId, String service) implements AuthenticatedUser {
    }

    /** 알림 중계기. 사용자가 아니므로 AuthenticatedUser가 아니다(@CurrentUserId를 쓰는 API는 401). */
    record NotificationRelay(String service) {
    }

    /** 확정 이벤트 조회. 사용자가 아니므로 AuthenticatedUser가 아니다. */
    record ProposalEventReader(String service) {
    }

    /** Agent 실행기(PingPong 계약 C). 사용자가 아니므로 AuthenticatedUser가 아니다(@CurrentUserId를 쓰는 API는 401). */
    record AgentRunWorker(String service) {
    }

    private final Map<String, byte[]> keyHashes;
    private final Set<String> notificationServices;
    private final Set<String> agentRunServices;
    private final AppUserRepository users;
    private final JsonMapper jsonMapper;

    ServiceDelegationFilter(Map<String, byte[]> keyHashes, Set<String> notificationServices,
            Set<String> agentRunServices, AppUserRepository users, JsonMapper jsonMapper) {
        this.keyHashes = Map.copyOf(keyHashes);
        this.notificationServices = Set.copyOf(notificationServices);
        this.agentRunServices = Set.copyOf(agentRunServices);
        this.users = users;
        this.jsonMapper = jsonMapper;
    }

    /** "이름:sha256hex,이름:sha256hex". 형식이 틀리면 시작하지 않는다(잘못 넣은 키가 조용히 무시되지 않게). */
    static Map<String, byte[]> parseKeys(String config) {
        Map<String, byte[]> parsed = new LinkedHashMap<>();
        for (String entry : config.split(",")) {
            if (entry.isBlank()) {
                continue;
            }
            String[] parts = entry.strip().split(":", 2);
            if (parts.length != 2 || parts[0].isBlank() || !parts[1].strip().matches("[0-9a-fA-F]{64}")) {
                throw new IllegalStateException("cellsure.auth.service-keys 형식은 '이름:sha256hex'입니다.");
            }
            parsed.put(parts[0].strip(), HexFormat.of().parseHex(parts[1].strip()));
        }
        return parsed;
    }

    /** "이름,이름". 등록된 서비스 키 이름이어야 한다(오타로 알림 중계가 조용히 꺼지지 않게). */
    static Set<String> parseNotificationServices(String config, Map<String, byte[]> keys) {
        return parseServiceNames("cellsure.auth.notification-services", config, keys);
    }

    /** "이름,이름". 실행 전용 키(CELLSURE_AGENT_RUN_SERVICES). 알림 전용 키와 겹치면 시작하지 않는다(한 키는 한 일만). */
    static Set<String> parseAgentRunServices(String config, Map<String, byte[]> keys, Set<String> notificationServices) {
        Set<String> names = parseServiceNames("cellsure.auth.agent-run-services", config, keys);
        names.stream().filter(notificationServices::contains).findFirst().ifPresent(name -> {
            throw new IllegalStateException("'" + name + "'는 알림 전용 키와 실행 전용 키에 함께 있을 수 없습니다.");
        });
        return names;
    }

    private static Set<String> parseServiceNames(String setting, String config, Map<String, byte[]> keys) {
        Set<String> names = new LinkedHashSet<>();
        for (String name : config.split(",")) {
            if (name.isBlank()) {
                continue;
            }
            if (!keys.containsKey(name.strip())) {
                throw new IllegalStateException(setting + "의 '" + name.strip()
                        + "'는 cellsure.auth.service-keys에 없는 이름입니다.");
            }
            names.add(name.strip());
        }
        return names;
    }

    /** 실행기 두 경로(메서드까지 맞아야 한다) */
    static boolean isAgentRunWorkerRequest(HttpServletRequest request) {
        String uri = request.getRequestURI();
        return (HttpMethod.GET.matches(request.getMethod()) && AGENT_RUN_QUEUE_PATH.equals(uri))
                || (HttpMethod.POST.matches(request.getMethod()) && AGENT_RUN_RESULT_PATTERN.matcher(uri).matches())
                || (HttpMethod.GET.matches(request.getMethod()) && SEARCH_INDEX_PENDING_PATH.equals(uri))
                || (HttpMethod.PUT.matches(request.getMethod()) && SEARCH_INDEX_SAVE_PATH.equals(uri));
    }

    /** 경로만 보고 실행기 경로인지(메서드 무관). 다른 키가 메서드를 바꿔 들어오는 것도 막는다. */
    static boolean isAgentRunWorkerPath(String uri) {
        return AGENT_RUN_QUEUE_PATH.equals(uri) || AGENT_RUN_RESULT_PATTERN.matcher(uri).matches()
                || SEARCH_INDEX_PENDING_PATH.equals(uri) || SEARCH_INDEX_SAVE_PATH.equals(uri);
    }

    /** 알림 중계 두 경로(메서드까지 맞아야 한다) */
    static boolean isRelayRequest(HttpServletRequest request) {
        String uri = request.getRequestURI();
        return (HttpMethod.GET.matches(request.getMethod()) && OUTBOX_PATH.equals(uri))
                || (HttpMethod.POST.matches(request.getMethod()) && DELIVERY_PATTERN.matcher(uri).matches());
    }

    /** 경로만 보고 알림 중계 경로인지(메서드 무관). 다른 키가 메서드를 바꿔 들어오는 것도 막는다. */
    static boolean isRelayPath(String uri) {
        return OUTBOX_PATH.equals(uri) || DELIVERY_PATTERN.matcher(uri).matches();
    }

    static byte[] sha256(String value) {
        try {
            return MessageDigest.getInstance("SHA-256").digest(value.getBytes(StandardCharsets.UTF_8));
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain)
            throws ServletException, IOException {
        String key = request.getHeader(KEY_HEADER);
        if (key == null) {
            chain.doFilter(request, response);
            return;
        }
        Optional<String> service = serviceOf(key);
        if (service.isEmpty()) {
            log.warn("서비스 키가 맞지 않음: {} {}", request.getMethod(), request.getRequestURI());
            reject(response, ErrorCode.UNAUTHENTICATED, "서비스 키가 올바르지 않습니다.");
            return;
        }
        if (notificationServices.contains(service.get())) {
            relay(request, response, chain, service.get());
            return;
        }
        if (isRelayPath(request.getRequestURI())) {
            reject(response, ErrorCode.FORBIDDEN, "알림 전용 서비스 키가 아닙니다.");
            return;
        }
        if (agentRunServices.contains(service.get())) {
            agentRunWorker(request, response, chain, service.get());
            return;
        }
        if (isAgentRunWorkerPath(request.getRequestURI())) {
            reject(response, ErrorCode.FORBIDDEN, "실행 전용 서비스 키가 아닙니다.");
            return;
        }
        if (EVENTS_PATH.equals(request.getRequestURI())) {
            events(request, response, chain, service.get());
            return;
        }
        if (AGENT_MESSAGES_PATH.equals(request.getRequestURI())) {
            agentMessages(request, response, chain, service.get());
            return;
        }
        delegate(request, response, chain, service.get());
    }

    /** 그 밖의 키: 사용자를 대신해 조회만(제안 만들기·소명 검색은 POST 허용) */
    private void delegate(HttpServletRequest request, HttpServletResponse response, FilterChain chain, String service)
            throws ServletException, IOException {
        boolean proposal = HttpMethod.POST.matches(request.getMethod()) && PROPOSAL_PATH.equals(request.getRequestURI());
        boolean search = HttpMethod.POST.matches(request.getMethod()) && SEARCH_PATH.equals(request.getRequestURI());
        if (!HttpMethod.GET.matches(request.getMethod()) && !proposal && !search) {
            reject(response, ErrorCode.FORBIDDEN, "서비스 계정은 조회만 할 수 있습니다.");
            return;
        }
        Optional<AppUser> user = parseUserId(request.getHeader(USER_HEADER)).flatMap(users::findById)
                .filter(AppUser::isActive);
        if (user.isEmpty()) {
            reject(response, ErrorCode.UNAUTHENTICATED, "대신할 사용자가 없거나 비활성입니다.");
            return;
        }
        long userId = user.get().getId();
        // 누가(서비스) 누구를(사용자) 대신해 무엇을 불렀는지. 쿼리 문자열·본문은 남기지 않는다.
        log.info("서비스 대리 {}: service={} user={} {}", proposal ? "제안" : search ? "검색" : "조회", service, userId,
                request.getRequestURI());
        SecurityContextHolder.getContext().setAuthentication(UsernamePasswordAuthenticationToken.authenticated(
                new DelegatedUser(userId, service), null, List.of()));
        chain.doFilter(request, response);
    }

    /** 알림 전용 키: 알림 중계 두 경로만, 사용자 대신 없이 */
    private void relay(HttpServletRequest request, HttpServletResponse response, FilterChain chain, String service)
            throws ServletException, IOException {
        if (!isRelayRequest(request)) {
            reject(response, ErrorCode.FORBIDDEN, "알림 전용 서비스 키는 알림 중계만 할 수 있습니다.");
            return;
        }
        if (request.getHeader(USER_HEADER) != null) {
            reject(response, ErrorCode.FORBIDDEN, "알림 중계는 사용자를 대신하지 않습니다.");
            return;
        }
        log.info("알림 중계: service={} {} {}", service, request.getMethod(), request.getRequestURI());
        SecurityContextHolder.getContext().setAuthentication(UsernamePasswordAuthenticationToken.authenticated(
                new NotificationRelay(service), null, List.of(new SimpleGrantedAuthority("ROLE_" + RELAY_ROLE))));
        chain.doFilter(request, response);
    }

    /** 실행 전용 키: 큐 읽기·결과 기록 두 경로만, 사용자 대신 없이 */
    private void agentRunWorker(HttpServletRequest request, HttpServletResponse response, FilterChain chain,
            String service) throws ServletException, IOException {
        if (!isAgentRunWorkerRequest(request)) {
            reject(response, ErrorCode.FORBIDDEN, "실행 전용 서비스 키는 Agent 실행 큐·결과 기록만 할 수 있습니다.");
            return;
        }
        if (request.getHeader(USER_HEADER) != null) {
            reject(response, ErrorCode.FORBIDDEN, "Agent 실행기는 사용자를 대신하지 않습니다.");
            return;
        }
        log.info("Agent 실행기: service={} {} {}", service, request.getMethod(), request.getRequestURI());
        SecurityContextHolder.getContext().setAuthentication(UsernamePasswordAuthenticationToken.authenticated(
                new AgentRunWorker(service), null, List.of(new SimpleGrantedAuthority("ROLE_" + AGENT_RUN_ROLE))));
        chain.doFilter(request, response);
    }

    /** 확정 이벤트 조회: GET 하나, 사용자 대신 없이 */
    private void events(HttpServletRequest request, HttpServletResponse response, FilterChain chain, String service)
            throws ServletException, IOException {
        if (!HttpMethod.GET.matches(request.getMethod())) {
            reject(response, ErrorCode.FORBIDDEN, "서비스 계정은 조회만 할 수 있습니다.");
            return;
        }
        if (request.getHeader(USER_HEADER) != null) {
            reject(response, ErrorCode.FORBIDDEN, "확정 이벤트 조회는 사용자를 대신하지 않습니다.");
            return;
        }
        log.info("확정 이벤트 조회: service={}", service);
        SecurityContextHolder.getContext().setAuthentication(UsernamePasswordAuthenticationToken.authenticated(
                new ProposalEventReader(service), null, List.of(new SimpleGrantedAuthority("ROLE_" + EVENTS_ROLE))));
        chain.doFilter(request, response);
    }

    /** A2A 대화 기록(CELL-216): POST 하나, 사용자 대신 없이. 사람은 /agent-threads로 읽는다. */
    private void agentMessages(HttpServletRequest request, HttpServletResponse response, FilterChain chain,
            String service) throws ServletException, IOException {
        if (!HttpMethod.POST.matches(request.getMethod())) {
            reject(response, ErrorCode.FORBIDDEN, "서비스 계정은 대화를 기록만 할 수 있습니다.");
            return;
        }
        if (request.getHeader(USER_HEADER) != null) {
            reject(response, ErrorCode.FORBIDDEN, "A2A 대화 기록은 사용자를 대신하지 않습니다.");
            return;
        }
        log.info("A2A 대화 기록: service={}", service);
        SecurityContextHolder.getContext().setAuthentication(UsernamePasswordAuthenticationToken.authenticated(
                new AgentMessageWriter(service), null,
                List.of(new SimpleGrantedAuthority("ROLE_" + AGENT_MESSAGES_ROLE))));
        chain.doFilter(request, response);
    }

    /** 등록된 해시와 상수 시간으로 비교한다. 일찍 끝내지 않아 어느 키와 얼마나 맞는지 시간으로 새지 않는다. */
    private Optional<String> serviceOf(String key) {
        byte[] hash = sha256(key);
        String matched = null;
        for (Map.Entry<String, byte[]> entry : keyHashes.entrySet()) {
            if (MessageDigest.isEqual(hash, entry.getValue()) && matched == null) {
                matched = entry.getKey();
            }
        }
        return Optional.ofNullable(matched);
    }

    private static Optional<Long> parseUserId(String value) {
        try {
            return value == null ? Optional.empty() : Optional.of(Long.parseLong(value.strip()));
        } catch (NumberFormatException e) {
            return Optional.empty();
        }
    }

    private void reject(HttpServletResponse response, ErrorCode code, String message) throws IOException {
        SecurityConfig.writeError(response, jsonMapper, code, message);
    }
}
