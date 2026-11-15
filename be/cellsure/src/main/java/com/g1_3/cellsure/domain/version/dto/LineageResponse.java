package com.g1_3.cellsure.domain.version.dto;

import java.util.List;

/** API-VE-02 응답. versions는 버전 번호(= 이전 버전 연결) 순서다. */
public record LineageResponse(
        LedgerResponse ledger,
        List<DocumentVersionResponse> versions,
        List<ReviewEventResponse> reviewEvents,
        List<FileAssetResponse> files) {
}
