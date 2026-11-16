package com.g1_3.cellsure.domain.notification.dto;

import java.util.List;

import tools.jackson.databind.JsonNode;

/** API-NT-03 요청. Ping 규칙 하위 키·기본값은 미결(Q-C2, D-10)이라 받은 객체를 그대로 저장한다. */
public record PingSettingsRequest(List<RecipientRequest> recipients, JsonNode gapPolicyPingRules) {

    public record RecipientRequest(Long organizationMemberId, Boolean organizationMemberReceivePing,
            Integer organizationMemberRowVersion) {
    }
}
