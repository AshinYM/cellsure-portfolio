package com.g1_3.cellsure.domain.aggregate.dto;

import java.util.List;

/**
 * API 명세 Aggregate. adjustmentSet은 반영한 Contingency 개정이고, 없으면 null이다.
 * organizationValues는 values의 승인분을 원장별로 나눈 것이다(UI-13).
 */
public record AggregateResponse(List<UsedVersionResponse> usedVersions, List<AggregateValueResponse> values,
        AdjustmentSetResponse adjustmentSet, List<OrganizationValueResponse> organizationValues) {

    public AggregateResponse {
        usedVersions = List.copyOf(usedVersions);
        values = List.copyOf(values);
        organizationValues = List.copyOf(organizationValues);
    }
}
