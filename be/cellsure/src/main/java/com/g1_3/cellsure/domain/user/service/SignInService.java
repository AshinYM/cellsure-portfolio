package com.g1_3.cellsure.domain.user.service;

import java.time.Clock;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.stream.Collectors;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.audit.entity.AuditEvent;
import com.g1_3.cellsure.domain.audit.repository.AuditEventRepository;
import com.g1_3.cellsure.domain.user.entity.AppUser;
import com.g1_3.cellsure.domain.user.entity.UserRole;
import com.g1_3.cellsure.domain.user.repository.AppUserRepository;

/**
 * Google 로그인 결과로 app_users를 찾거나 만든다(API-AUTH-02, FR-M8-01).
 * 새 계정은 역할 미지정이고, 첫 경영기획 목록(cellsure.auth.initial-planner-emails)의 확인된 이메일만 경영기획으로 만든다(D-20, 11/13 결정).
 */
@Service
public class SignInService {

    public static final String INITIAL_PLANNER_AUDIT_ACTION = "INITIAL_PLANNER_GRANTED";
    static final String AUDIT_TARGET_TYPE = "APP_USER";

    private final AppUserRepository appUserRepository;
    private final AuditEventRepository auditEventRepository;
    private final Set<String> initialPlannerEmails;
    private final Clock clock;

    public SignInService(AppUserRepository appUserRepository, AuditEventRepository auditEventRepository,
            @Value("${cellsure.auth.initial-planner-emails:}") List<String> initialPlannerEmails, Clock clock) {
        this.appUserRepository = appUserRepository;
        this.auditEventRepository = auditEventRepository;
        this.initialPlannerEmails = initialPlannerEmails.stream()
                .map(String::strip)
                .filter(email -> !email.isEmpty())
                .map(SignInService::normalize)
                .collect(Collectors.toUnmodifiableSet());
        this.clock = clock;
    }

    /** Google ID 토큰에서 꺼낸 값. emailVerified는 Google이 소유를 확인한 이메일인지다. */
    public record GoogleAccount(String subject, String email, boolean emailVerified, String displayName) {
    }

    // shortcut: 같은 계정의 첫 로그인이 동시에 오면 sub UNIQUE 위반으로 한쪽이 실패한다. 다시 로그인하면 된다. 잦아지면 재조회로 바꾼다.
    @Transactional
    public AppUser signIn(GoogleAccount account) {
        return appUserRepository.findByOauthSubject(account.subject())
                .orElseGet(() -> signUp(account));
    }

    private AppUser signUp(GoogleAccount account) {
        OffsetDateTime now = OffsetDateTime.now(clock);
        boolean initialPlanner = account.emailVerified()
                && initialPlannerEmails.contains(normalize(account.email()));
        String displayName = account.displayName() == null || account.displayName().isBlank()
                ? account.email() : account.displayName();
        AppUser user = appUserRepository.save(AppUser.signUp(account.subject(), account.email(), displayName,
                initialPlanner ? UserRole.PLANNER : UserRole.UNASSIGNED, now));
        if (initialPlanner) {
            auditEventRepository.save(AuditEvent.record(user.getId(), INITIAL_PLANNER_AUDIT_ACTION, AUDIT_TARGET_TYPE,
                    String.valueOf(user.getId()), now));
        }
        return user;
    }

    private static String normalize(String email) {
        return email.toLowerCase(Locale.ROOT);
    }
}
