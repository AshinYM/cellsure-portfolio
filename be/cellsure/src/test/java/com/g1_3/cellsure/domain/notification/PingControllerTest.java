package com.g1_3.cellsure.domain.notification;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.BDDMockito.given;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.math.BigDecimal;
import java.time.OffsetDateTime;
import java.util.List;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.MediaType;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.util.ReflectionTestUtils;
import org.springframework.test.web.servlet.MockMvc;

import com.g1_3.cellsure.domain.audit.dto.AuditEventResponse;
import com.g1_3.cellsure.domain.gap.dto.GapPolicyResponse;
import com.g1_3.cellsure.domain.notification.controller.PingController;
import com.g1_3.cellsure.domain.notification.dto.PingSettingsResponse;
import com.g1_3.cellsure.domain.notification.entity.Notification;
import com.g1_3.cellsure.domain.notification.entity.NotificationKind;
import com.g1_3.cellsure.domain.notification.service.NotificationService.Requested;
import com.g1_3.cellsure.domain.notification.service.PingService;
import com.g1_3.cellsure.domain.notification.service.PingSettingsService;
import com.g1_3.cellsure.domain.user.dto.MembershipResponse;
import com.g1_3.cellsure.domain.user.entity.MemberResponsibility;
import com.g1_3.cellsure.global.auth.ApiControllerTest;

@ApiControllerTest(PingController.class)
class PingControllerTest {

    static final OffsetDateTime AT = OffsetDateTime.parse("2026-11-12T09:00:00+09:00");
    static final String BODY = "{\"document_version_id\": \"23\"}";

    @Autowired
    MockMvc mockMvc;

    @MockitoBean
    PingService pingService;

    @MockitoBean
    PingSettingsService pingSettingsService;

    @Test
    void 새로_요청하면_201이고_키는_내보내지_않는다() throws Exception {
        given(pingService.ping(23L, 8L)).willReturn(new Requested(List.of(notification()), 1));

        mockMvc.perform(post("/api/v1/pings").with(csrf()).header("X-User-Id", "8")
                        .contentType(MediaType.APPLICATION_JSON).content(BODY))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.data[0].notification_id").value("1"))
                .andExpect(jsonPath("$.data[0].organization_member_id").value("61"))
                .andExpect(jsonPath("$.data[0].notification_kind").value("PING"))
                .andExpect(jsonPath("$.data[0].notification_status").value("PENDING"))
                .andExpect(jsonPath("$.data[0].notification_sent_at").isEmpty())
                .andExpect(jsonPath("$.data[0].notification_idempotency_key").doesNotExist());
    }

    @Test
    void 모두_이미_받았으면_기존_알림과_200이다() throws Exception {
        given(pingService.ping(23L, 8L)).willReturn(new Requested(List.of(notification()), 0));

        mockMvc.perform(post("/api/v1/pings").with(csrf()).header("X-User-Id", "8")
                        .contentType(MediaType.APPLICATION_JSON).content(BODY))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data[0].notification_id").value("1"));
    }

    @Test
    void 대상_버전이_없으면_INVALID_REQUEST() throws Exception {
        mockMvc.perform(post("/api/v1/pings").with(csrf()).header("X-User-Id", "8")
                        .contentType(MediaType.APPLICATION_JSON).content("{}"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("INVALID_REQUEST"));
    }

    @Test
    void 설정_조회는_배정_정책_이력을_돌려준다() throws Exception {
        given(pingSettingsService.settings(3L, 8L)).willReturn(new PingSettingsResponse(
                List.of(new MembershipResponse(61L, 5L, 7L, MemberResponsibility.PRIMARY, true, true, AT, AT, 2)),
                new GapPolicyResponse(1L, 1, new BigDecimal("0.05"), new BigDecimal("20000"), "OR", null, null, 8L, AT),
                List.of(new AuditEventResponse(90L, 8L, "USER_ASSIGNMENT_UPDATED", "APP_USER", "7", null, AT))));

        mockMvc.perform(get("/api/v1/ping-settings").param("collection_cycle_id", "3").header("X-User-Id", "8"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.memberships[0].organization_member_receive_ping").value(true))
                .andExpect(jsonPath("$.data.policy.gap_policy_id").value("1"))
                .andExpect(jsonPath("$.data.audit_events[0].audit_event_target_key").value("7"))
                .andExpect(jsonPath("$.data.audit_events[0].audit_event_redacted_detail").isEmpty());
    }

    @Test
    void 설정을_저장하면_새_정책_개정과_배정을_돌려준다() throws Exception {
        given(pingSettingsService.save(eq(3L), eq(8L), any())).willReturn(new PingSettingsResponse(
                List.of(new MembershipResponse(61L, 5L, 7L, MemberResponsibility.PRIMARY, false, true, AT, AT, 3)),
                new GapPolicyResponse(2L, 2, new BigDecimal("0.05"), new BigDecimal("20000"), "OR", null, null, 8L, AT),
                List.of()));

        mockMvc.perform(put("/api/v1/ping-settings").with(csrf()).param("collection_cycle_id", "3")
                        .header("X-User-Id", "8")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"recipients": [{"organization_member_id": "61",
                                                 "organization_member_receive_ping": false,
                                                 "organization_member_row_version": 2}],
                                 "gap_policy_ping_rules": {"remind_after_ping_days": 2}}
                                """))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.memberships[0].organization_member_receive_ping").value(false))
                .andExpect(jsonPath("$.data.policy.gap_policy_revision_no").value(2));
    }

    private static Notification notification() {
        Notification notification = Notification.request(23L, 61L, NotificationKind.PING, "23:7:PING", 8L, null,
                null, AT);
        ReflectionTestUtils.setField(notification, "id", 1L);
        return notification;
    }
}
