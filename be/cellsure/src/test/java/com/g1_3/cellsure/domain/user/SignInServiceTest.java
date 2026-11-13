package com.g1_3.cellsure.domain.user;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;

import java.time.Clock;
import java.time.ZoneId;
import java.util.List;
import java.util.Optional;

import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;

import com.g1_3.cellsure.domain.audit.entity.AuditEvent;
import com.g1_3.cellsure.domain.audit.repository.AuditEventRepository;
import com.g1_3.cellsure.domain.user.entity.AppUser;
import com.g1_3.cellsure.domain.user.entity.UserRole;
import com.g1_3.cellsure.domain.user.repository.AppUserRepository;
import com.g1_3.cellsure.domain.user.service.SignInService;
import com.g1_3.cellsure.domain.user.service.SignInService.GoogleAccount;

class SignInServiceTest {

    static final Clock CLOCK = Clock.fixed(UserFixtures.AT.toInstant(), ZoneId.of("Asia/Seoul"));

    final AppUserRepository appUserRepository = mock(AppUserRepository.class);
    final AuditEventRepository auditEventRepository = mock(AuditEventRepository.class);
    final SignInService signInService = new SignInService(appUserRepository, auditEventRepository,
            List.of("Planner@Example.com"), CLOCK);

    SignInServiceTest() {
        given(appUserRepository.findByOauthSubject(any())).willReturn(Optional.empty());
        given(appUserRepository.save(any(AppUser.class))).willAnswer(call -> call.getArgument(0));
    }

    @Test
    void 이미_있는_계정은_그대로_돌려주고_새로_만들지_않는다() {
        AppUser existing = UserFixtures.user(7L, UserRole.ORG_MEMBER, true, 3);
        given(appUserRepository.findByOauthSubject("sub-7")).willReturn(Optional.of(existing));

        assertThat(signInService.signIn(new GoogleAccount("sub-7", "user7@example.com", true, "사용자7")))
                .isSameAs(existing);
        verify(appUserRepository, never()).save(any());
    }

    @Test
    void 처음_로그인한_계정은_역할_미지정으로_만든다() {
        AppUser created = signInService.signIn(new GoogleAccount("sub-new", "new@example.com", true, "신규"));

        assertThat(created.getRole()).isEqualTo(UserRole.UNASSIGNED);
        assertThat(created.getEmail()).isEqualTo("new@example.com");
        assertThat(created.getDisplayName()).isEqualTo("신규");
        assertThat(created.isActive()).isTrue();
        verify(auditEventRepository, never()).save(any());
    }

    @Test
    void 첫_경영기획_목록의_확인된_이메일은_대소문자와_관계없이_경영기획으로_만들고_감사_기록을_남긴다() {
        AppUser created = signInService.signIn(new GoogleAccount("sub-p", "planner@example.COM", true, "기획"));

        assertThat(created.getRole()).isEqualTo(UserRole.PLANNER);
        ArgumentCaptor<AuditEvent> audit = ArgumentCaptor.forClass(AuditEvent.class);
        verify(auditEventRepository).save(audit.capture());
        assertThat(audit.getValue().getAction()).isEqualTo(SignInService.INITIAL_PLANNER_AUDIT_ACTION);
    }

    @Test
    void 목록에_있어도_Google이_확인하지_않은_이메일이면_역할_미지정이다() {
        AppUser created = signInService.signIn(new GoogleAccount("sub-u", "planner@example.com", false, "미확인"));

        assertThat(created.getRole()).isEqualTo(UserRole.UNASSIGNED);
    }

    @Test
    void 표시명이_없으면_이메일을_표시명으로_쓴다() {
        AppUser created = signInService.signIn(new GoogleAccount("sub-n", "noname@example.com", true, null));

        assertThat(created.getDisplayName()).isEqualTo("noname@example.com");
    }
}
