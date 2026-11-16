package com.g1_3.cellsure.domain.upload.dto;

import java.util.List;

/** API-UP-02 응답 */
public record TemplateDetailResponse(TemplateResponse template, TemplateRevisionResponse revision,
        List<ReferenceCodeResponse> referenceCodes) {

    public TemplateDetailResponse {
        referenceCodes = List.copyOf(referenceCodes);
    }
}
