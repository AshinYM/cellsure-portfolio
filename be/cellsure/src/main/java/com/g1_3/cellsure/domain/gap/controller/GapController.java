package com.g1_3.cellsure.domain.gap.controller;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RestController;

import com.g1_3.cellsure.domain.gap.dto.GapsResponse;
import com.g1_3.cellsure.domain.gap.service.GapQueryService;
import com.g1_3.cellsure.domain.version.service.VersionAccessService;
import com.g1_3.cellsure.global.auth.CurrentUserId;
import com.g1_3.cellsure.global.response.ApiResponse;

@RestController
public class GapController {

    private final GapQueryService gapQueryService;
    private final VersionAccessService versionAccessService;

    public GapController(GapQueryService gapQueryService, VersionAccessService versionAccessService) {
        this.gapQueryService = gapQueryService;
        this.versionAccessService = versionAccessService;
    }

    /** API-GP-01 두 종류 갭·계획/고정 비교 기준 */
    @GetMapping("/api/v1/versions/{documentVersionId}/gaps")
    public ApiResponse<GapsResponse> gaps(@PathVariable Long documentVersionId, @CurrentUserId Long userId) {
        versionAccessService.requireVersion(userId, documentVersionId);
        return ApiResponse.ok(gapQueryService.gaps(documentVersionId));
    }
}
