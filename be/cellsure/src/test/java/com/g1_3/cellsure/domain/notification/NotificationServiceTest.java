package com.g1_3.cellsure.domain.notification;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyCollection;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.lenient;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;

import java.time.OffsetDateTime;
import java.util.List;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.test.util.ReflectionTestUtils;

import com.g1_3.cellsure.domain.agent.repository.AgentProposalRepository;
import com.g1_3.cellsure.domain.notification.entity.Notification;
import com.g1_3.cellsure.domain.notification.entity.NotificationKind;
import com.g1_3.cellsure.domain.notification.entity.NotificationStatus;
import com.g1_3.cellsure.domain.notification.repository.NotificationRepository;
import com.g1_3.cellsure.domain.notification.service.NotificationService;
import com.g1_3.cellsure.domain.notification.service.NotificationService.NotificationTarget;
import com.g1_3.cellsure.domain.notification.service.NotificationService.Requested;
import com.g1_3.cellsure.domain.user.entity.MemberResponsibility;
import com.g1_3.cellsure.domain.user.entity.OrganizationMember;
import com.g1_3.cellsure.domain.user.repository.OrganizationMemberRepository;

@ExtendWith(MockitoExtension.class)
class NotificationServiceTest {

    static final OffsetDateTime NOW = OffsetDateTime.parse("2026-11-12T09:00:00+09:00");
    static final NotificationTarget TARGET = new NotificationTarget(23L, 5L);

    @Mock NotificationRepository notificationRepository;
    @Mock OrganizationMemberRepository organizationMemberRepository;

    NotificationService service;

    @BeforeEach
    void setUp() {
        service = new NotificationService(notificationRepository, organizationMemberRepository,
                mock(AgentProposalRepository.class));
        given(organizationMemberRepository.findByOrganizationIdAndActiveTrueAndReceivePingTrueOrderByIdAsc(5L))
                .willReturn(List.of(member(61L, 7L, MemberResponsibility.PRIMARY),
                        member(62L, 9L, MemberResponsibility.BACKUP)));
        lenient().when(notificationRepository.save(any())).thenAnswer(invocation -> invocation.getArgument(0));
    }

    @Test
    void 책임_정_부마다_발송_요청을_남기고_키는_버전_수신자_종류다() {
        given(notificationRepository.findByIdempotencyKeyIn(anyCollection())).willReturn(List.of());

        Requested requested = service.request(TARGET, NotificationKind.PING, null, null, 900L, NOW);

        assertThat(requested.createdCount()).isEqualTo(2);
        ArgumentCaptor<Notification> saved = ArgumentCaptor.forClass(Notification.class);
        verify(notificationRepository, times(2)).save(saved.capture());
        assertThat(saved.getAllValues()).extracting(Notification::getOrganizationMemberId, Notification::getIdempotencyKey)
                .containsExactly(org.assertj.core.groups.Tuple.tuple(61L, "23:7:PING"),
                        org.assertj.core.groups.Tuple.tuple(62L, "23:9:PING"));
        assertThat(saved.getAllValues()).allSatisfy(n -> {
            assertThat(n.getStatus()).isEqualTo(NotificationStatus.PENDING);
            assertThat(n.getAttemptCount()).isZero();
            assertThat(n.getScheduledAt()).isEqualTo(NOW);
            assertThat(n.getSentAt()).isNull();
            assertThat(n.getAppUserId()).isNull();
            assertThat(n.getGapComparisonId()).isEqualTo(900L);
            assertThat(n.getRowVersion()).isEqualTo(1);
        });
    }

    @Test
    void 이미_같은_키가_있는_수신자에게는_새로_만들지_않고_기존_알림을_돌려준다() {
        Notification existing = Notification.request(23L, 61L, NotificationKind.PING, "23:7:PING", null, null, 900L,
                NOW.minusDays(1));
        ReflectionTestUtils.setField(existing, "id", 1L);
        given(notificationRepository.findByIdempotencyKeyIn(List.of("23:7:PING", "23:9:PING")))
                .willReturn(List.of(existing));

        Requested requested = service.request(TARGET, NotificationKind.PING, 8L, null, null, NOW);

        assertThat(requested.createdCount()).isEqualTo(1);
        assertThat(requested.notifications()).hasSize(2).first().isSameAs(existing);
        verify(notificationRepository, times(1)).save(any());
    }

    @Test
    void 종류가_다르면_다른_알림이다() {
        given(notificationRepository.findByIdempotencyKeyIn(List.of("23:7:REJECTED", "23:9:REJECTED")))
                .willReturn(List.of());

        assertThat(service.request(TARGET, NotificationKind.REJECTED, 8L, 600L, null, NOW).created()).isTrue();
    }

    @Test
    void 키_덧붙임이_다르면_같은_종류라도_다른_알림이다() {
        given(notificationRepository.findByIdempotencyKeyIn(
                List.of("23:7:REMINDER:BEFORE_DUE", "23:9:REMINDER:BEFORE_DUE"))).willReturn(List.of());

        assertThat(service.request(TARGET, NotificationKind.REMINDER, ":BEFORE_DUE", null, null, null, NOW).created())
                .isTrue();
    }

    private static OrganizationMember member(long id, long appUserId, MemberResponsibility responsibility) {
        OrganizationMember member = OrganizationMember.create(5L, appUserId, responsibility, true, NOW);
        ReflectionTestUtils.setField(member, "id", id);
        return member;
    }
}
