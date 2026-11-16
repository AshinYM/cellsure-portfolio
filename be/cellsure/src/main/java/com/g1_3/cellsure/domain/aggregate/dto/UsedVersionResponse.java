package com.g1_3.cellsure.domain.aggregate.dto;

import com.g1_3.cellsure.domain.version.dto.DocumentVersionResponse;
import com.g1_3.cellsure.domain.version.dto.LedgerResponse;
import com.g1_3.cellsure.domain.version.dto.ReviewEventResponse;

/** API 명세 UsedVersion. 승인본이 한 번도 없는 원장은 reviewEvent·version이 null이다(D-11). */
public record UsedVersionResponse(LedgerResponse ledger, ReviewEventResponse reviewEvent,
        DocumentVersionResponse version) {
}
