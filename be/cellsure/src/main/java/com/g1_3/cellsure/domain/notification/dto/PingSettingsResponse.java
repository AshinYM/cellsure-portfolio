package com.g1_3.cellsure.domain.notification.dto;

import java.util.List;

import com.g1_3.cellsure.domain.audit.dto.AuditEventResponse;
import com.g1_3.cellsure.domain.gap.dto.GapPolicyResponse;
import com.g1_3.cellsure.domain.user.dto.MembershipResponse;

/** API-NT-02 응답 */
public record PingSettingsResponse(
        List<MembershipResponse> memberships,
        GapPolicyResponse policy,
        List<AuditEventResponse> auditEvents) {
}
