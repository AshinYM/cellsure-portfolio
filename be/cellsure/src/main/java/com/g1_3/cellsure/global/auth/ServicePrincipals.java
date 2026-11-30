package com.g1_3.cellsure.global.auth;

import java.util.Optional;

import org.springframework.security.core.Authentication;
import org.springframework.security.core.context.SecurityContextHolder;

import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/** 지금 요청이 서비스 대리 인증(CELL-198)인지. 사람만 할 수 있는 일(Agent 제안 확정)을 가를 때 쓴다(CELL-200). */
public final class ServicePrincipals {

    private ServicePrincipals() {
    }

    /**
     * 사람이 자기 로그인으로 해야 하는 일(확정·마감·실행 요청)에서 서비스 대리 요청을 막는다(403).
     * 서비스 필터도 서비스 키의 쓰기를 막지만 컨트롤러에서 한 번 더 막는다.
     */
    public static void requirePerson(String message) {
        if (current().isPresent()) {
            throw new BusinessException(ErrorCode.FORBIDDEN, message);
        }
    }

    /** 서비스 대리 요청이면 서비스 이름, 사람 로그인이면 비어 있다. */
    public static Optional<String> current() {
        Authentication auth = SecurityContextHolder.getContext().getAuthentication();
        if (auth != null && auth.getPrincipal() instanceof ServiceDelegationFilter.DelegatedUser user) {
            return Optional.of(user.service());
        }
        return Optional.empty();
    }

    /** 알림 전용 서비스 키(CELL-205)면 서비스 이름, 아니면 비어 있다. */
    public static Optional<String> notificationRelay() {
        Authentication auth = SecurityContextHolder.getContext().getAuthentication();
        if (auth != null && auth.getPrincipal() instanceof ServiceDelegationFilter.NotificationRelay relay) {
            return Optional.of(relay.service());
        }
        return Optional.empty();
    }

    /** Agent 실행 전용 서비스 키(PingPong 계약 C)면 서비스 이름, 아니면 비어 있다. */
    public static Optional<String> agentRunWorker() {
        Authentication auth = SecurityContextHolder.getContext().getAuthentication();
        if (auth != null && auth.getPrincipal() instanceof ServiceDelegationFilter.AgentRunWorker worker) {
            return Optional.of(worker.service());
        }
        return Optional.empty();
    }

    /** 앱 토큰 로그인(CELL-216)이면 앱 세션 ID, 아니면 비어 있다. */
    public static Optional<Long> mobileSession() {
        Authentication auth = SecurityContextHolder.getContext().getAuthentication();
        if (auth != null && auth.getPrincipal() instanceof MobileUser user) {
            return Optional.of(user.mobileSessionId());
        }
        return Optional.empty();
    }

    /** A2A 대화를 기록하는 서비스(CELL-216)면 서비스 이름, 아니면 비어 있다. */
    public static Optional<String> agentMessageWriter() {
        Authentication auth = SecurityContextHolder.getContext().getAuthentication();
        if (auth != null && auth.getPrincipal() instanceof ServiceDelegationFilter.AgentMessageWriter writer) {
            return Optional.of(writer.service());
        }
        return Optional.empty();
    }

    /** 확정 이벤트를 읽는 서비스(CELL-200 Q4)면 서비스 이름, 아니면 비어 있다. */
    public static Optional<String> proposalEventReader() {
        Authentication auth = SecurityContextHolder.getContext().getAuthentication();
        if (auth != null && auth.getPrincipal() instanceof ServiceDelegationFilter.ProposalEventReader reader) {
            return Optional.of(reader.service());
        }
        return Optional.empty();
    }
}
