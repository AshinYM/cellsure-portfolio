package com.g1_3.cellsure.domain.gap;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.BDDMockito.given;
import static org.mockito.BDDMockito.willThrow;
import static org.mockito.Mockito.lenient;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;

import java.math.BigDecimal;
import java.time.Clock;
import java.time.Instant;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.time.ZoneId;
import java.util.Optional;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.dao.DuplicateKeyException;

import tools.jackson.databind.json.JsonMapper;

import com.g1_3.cellsure.domain.cycle.service.CycleLockGuard;
import com.g1_3.cellsure.domain.audit.entity.AuditEvent;
import com.g1_3.cellsure.domain.audit.repository.AuditEventRepository;
import com.g1_3.cellsure.domain.cycle.dto.CycleResponse;
import com.g1_3.cellsure.domain.cycle.repository.CycleQueryRepository;
import com.g1_3.cellsure.domain.gap.dto.GapPolicyResponse;
import com.g1_3.cellsure.domain.gap.dto.PolicyRevisionRequest;
import com.g1_3.cellsure.domain.gap.dto.PolicyView;
import com.g1_3.cellsure.domain.gap.repository.GapContextQueryRepository;
import com.g1_3.cellsure.domain.gap.repository.GapPolicyRepository;
import com.g1_3.cellsure.domain.gap.repository.GapPolicyRepository.NewGapPolicy;
import com.g1_3.cellsure.domain.gap.service.GapPolicyService;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

@ExtendWith(MockitoExtension.class)
class GapPolicyServiceTest {

    static final long PLANNER = 8L;
    static final long CYCLE_ID = 4L;
    static final Clock CLOCK = Clock.fixed(Instant.parse("2026-11-16T00:00:00Z"), ZoneId.of("Asia/Seoul"));
    static final OffsetDateTime AT = OffsetDateTime.now(CLOCK);
    static final JsonMapper JSON = JsonMapper.builder().build();

    @Mock CycleLockGuard cycleLockGuard;
    @Mock UserQueryService userQueryService;
    @Mock CycleQueryRepository cycleQueryRepository;
    @Mock GapContextQueryRepository gapContextQueryRepository;
    @Mock GapPolicyRepository gapPolicyRepository;
    @Mock AuditEventRepository auditEventRepository;

    GapPolicyService service;

    @BeforeEach
    void setUp() {
        service = new GapPolicyService(userQueryService, cycleQueryRepository, gapContextQueryRepository,
                gapPolicyRepository, auditEventRepository, CLOCK, cycleLockGuard);
        lenient().when(cycleQueryRepository.findCycle(CYCLE_ID)).thenReturn(Optional.of(
                new CycleResponse(CYCLE_ID, 2026, LocalDate.of(2026, 3, 1), 1L, null, "OPEN", null, null, AT, 1)));
        lenient().when(gapContextQueryRepository.findPolicyForCycle(CYCLE_ID)).thenReturn(Optional.of(policy(1L, 1)));
        lenient().when(gapPolicyRepository.findLatestPolicy()).thenReturn(Optional.of(policy(2L, 2)));
        lenient().when(gapPolicyRepository.insert(any())).thenReturn(3L);
        lenient().when(gapPolicyRepository.findPolicy(3L)).thenReturn(Optional.of(policy(3L, 3)));
    }

    @Test
    void 회차의_현재_기준과_그보다_새_개정을_차기_기준으로_돌려준다() {
        given(gapPolicyRepository.findLatestPolicyAfter(1)).willReturn(Optional.of(policy(2L, 2)));

        PolicyView view = service.policies(PLANNER, CYCLE_ID);

        verify(userQueryService).requirePlanner(PLANNER);
        assertThat(view.currentCycle().collectionCycleId()).isEqualTo(CYCLE_ID);
        assertThat(view.currentPolicy().gapPolicyId()).isEqualTo(1L);
        assertThat(view.plannedPolicy().gapPolicyId()).isEqualTo(2L);
    }

    @Test
    void 새_개정이_없으면_차기_기준은_null이다() {
        given(gapPolicyRepository.findLatestPolicyAfter(1)).willReturn(Optional.empty());

        assertThat(service.policies(PLANNER, CYCLE_ID).plannedPolicy()).isNull();
    }

    @Test
    void 새_기준은_최신_개정의_다음_번호로_저장하고_예외_규칙과_Ping_규칙은_그대로_잇는다() {
        GapPolicyResponse saved = service.revise(PLANNER, CYCLE_ID,
                new PolicyRevisionRequest(new BigDecimal("0.15"), new BigDecimal("50000"), "OR"));

        ArgumentCaptor<NewGapPolicy> inserted = ArgumentCaptor.forClass(NewGapPolicy.class);
        verify(gapPolicyRepository).insert(inserted.capture());
        assertThat(inserted.getValue().revisionNo()).isEqualTo(3);
        assertThat(inserted.getValue().rateThreshold()).isEqualByComparingTo("0.15");
        assertThat(inserted.getValue().amountThreshold()).isEqualByComparingTo("50000");
        assertThat(inserted.getValue().thresholdOperator()).isEqualTo("OR");
        assertThat(inserted.getValue().exceptionRulesJson()).isEqualTo("{\"zero_baseline\":\"NEW\"}");
        assertThat(inserted.getValue().pingRulesJson()).isEqualTo("{\"remind_after_days\":3}");
        assertThat(inserted.getValue().appUserId()).isEqualTo(PLANNER);
        assertThat(saved.gapPolicyId()).isEqualTo(3L);

        ArgumentCaptor<AuditEvent> audit = ArgumentCaptor.forClass(AuditEvent.class);
        verify(auditEventRepository).save(audit.capture());
        assertThat(audit.getValue().getAction()).isEqualTo("GAP_POLICY_REVISED");
        assertThat(audit.getValue().getTargetKey()).isEqualTo("3");
    }

    /** QA #9 후속: Ping 저장은 PING_SETTINGS_UPDATED만 남겨 변경 이력에 "갭 기준" 줄이 같이 보이지 않게 한다. */
    @Test
    void Ping_규칙만_바꾼_개정은_갭_기준_변경_기록을_남기지_않는다() {
        GapPolicyResponse saved = service.revisePingRules(PLANNER, JSON.readTree("{\"remind_after_days\":2}"));

        ArgumentCaptor<NewGapPolicy> inserted = ArgumentCaptor.forClass(NewGapPolicy.class);
        verify(gapPolicyRepository).insert(inserted.capture());
        assertThat(inserted.getValue().pingRulesJson()).isEqualTo("{\"remind_after_days\":2}");
        assertThat(saved.gapPolicyId()).isEqualTo(3L);
        verify(auditEventRepository, never()).save(any());
    }

    @Test
    void 연산자를_생략하면_최신_개정의_연산자를_쓴다() {
        service.revise(PLANNER, CYCLE_ID, new PolicyRevisionRequest(new BigDecimal("0.1"), null, null));

        ArgumentCaptor<NewGapPolicy> inserted = ArgumentCaptor.forClass(NewGapPolicy.class);
        verify(gapPolicyRepository).insert(inserted.capture());
        assertThat(inserted.getValue().thresholdOperator()).isEqualTo("AND");
        assertThat(inserted.getValue().amountThreshold()).isNull();
    }

    @Test
    void 기준이_둘_다_없거나_음수이거나_연산자가_틀리면_잘못된_요청이다() {
        assertRejected(new PolicyRevisionRequest(null, null, "OR"), ErrorCode.INVALID_REQUEST);
        assertRejected(new PolicyRevisionRequest(new BigDecimal("-0.1"), null, "OR"), ErrorCode.INVALID_REQUEST);
        assertRejected(new PolicyRevisionRequest(new BigDecimal("0.1"), null, "XOR"), ErrorCode.INVALID_REQUEST);
    }

    /** QA #7: 금액 0이면 1천원만 바뀌어도 모두 갭이 된다(판정이 초과). 화면을 거치지 않는 호출도 0 이하는 막는다(D-05 추천안). */
    @ParameterizedTest
    @CsvSource(nullValues = "null", value = {"null, 0", "0, null", "0.0, null", "null, 0.0", "0, 0", "-0.1, null",
            "null, -1"})
    void 기준값이_0_이하이면_잘못된_요청이고_안내문을_준다(BigDecimal rate, BigDecimal amount) {
        assertThatThrownBy(() -> service.revise(PLANNER, CYCLE_ID, new PolicyRevisionRequest(rate, amount, "OR")))
                .isInstanceOfSatisfying(BusinessException.class, e -> {
                    assertThat(e.getErrorCode()).isEqualTo(ErrorCode.INVALID_REQUEST);
                    assertThat(e.getMessage()).isEqualTo("갭 기준은 0보다 큰 값으로 적어 주세요.");
                });
        verify(gapPolicyRepository, never()).insert(any());
    }

    @Test
    void 증감률은_0보다_크면_작아도_저장한다() {
        service.revise(PLANNER, CYCLE_ID, new PolicyRevisionRequest(new BigDecimal("0.005"), null, "OR"));

        ArgumentCaptor<NewGapPolicy> inserted = ArgumentCaptor.forClass(NewGapPolicy.class);
        verify(gapPolicyRepository).insert(inserted.capture());
        assertThat(inserted.getValue().rateThreshold()).isEqualByComparingTo("0.005");
    }

    @Test
    void 없는_회차면_404다() {
        given(cycleQueryRepository.findCycle(CYCLE_ID)).willReturn(Optional.empty());

        assertRejected(new PolicyRevisionRequest(new BigDecimal("0.1"), null, "OR"), ErrorCode.NOT_FOUND);
    }

    @Test
    void 동시에_같은_번호로_저장하면_충돌이다() {
        given(gapPolicyRepository.insert(any())).willThrow(new DuplicateKeyException("gap_policy_revision_no"));

        assertThatThrownBy(() -> service.revise(PLANNER, CYCLE_ID,
                new PolicyRevisionRequest(new BigDecimal("0.1"), null, "OR")))
                .isInstanceOfSatisfying(BusinessException.class,
                        e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.CONFLICT));
    }

    @Test
    void 경영기획이_아니면_저장하지_못한다() {
        willThrow(new BusinessException(ErrorCode.FORBIDDEN)).given(userQueryService).requirePlanner(7L);

        assertThatThrownBy(() -> service.revise(7L, CYCLE_ID,
                new PolicyRevisionRequest(new BigDecimal("0.1"), null, "OR")))
                .isInstanceOfSatisfying(BusinessException.class,
                        e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.FORBIDDEN));
        verify(gapPolicyRepository, never()).insert(any());
    }

    private void assertRejected(PolicyRevisionRequest request, ErrorCode code) {
        assertThatThrownBy(() -> service.revise(PLANNER, CYCLE_ID, request))
                .isInstanceOfSatisfying(BusinessException.class, e -> assertThat(e.getErrorCode()).isEqualTo(code));
        verify(gapPolicyRepository, never()).insert(any());
    }

    static GapPolicyResponse policy(long id, int revisionNo) {
        return new GapPolicyResponse(id, revisionNo, new BigDecimal("0.1"), new BigDecimal("10000"), "AND",
                JSON.readTree("{\"zero_baseline\":\"NEW\"}"), JSON.readTree("{\"remind_after_days\":3}"), 8L, AT);
    }
}
