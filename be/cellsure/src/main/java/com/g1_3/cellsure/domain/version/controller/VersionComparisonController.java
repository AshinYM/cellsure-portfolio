package com.g1_3.cellsure.domain.version.controller;

import java.util.List;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.g1_3.cellsure.domain.version.dto.DifferenceResponse;
import com.g1_3.cellsure.domain.version.service.Page;
import com.g1_3.cellsure.domain.version.service.VersionAccessService;
import com.g1_3.cellsure.domain.version.service.VersionComparisonService;
import com.g1_3.cellsure.global.auth.CurrentUserId;
import com.g1_3.cellsure.global.response.ApiResponse;

@RestController
@RequestMapping("/api/v1/version-comparisons")
public class VersionComparisonController {

    private final VersionComparisonService versionComparisonService;
    private final VersionAccessService versionAccessService;

    public VersionComparisonController(VersionComparisonService versionComparisonService,
            VersionAccessService versionAccessService) {
        this.versionComparisonService = versionComparisonService;
        this.versionAccessService = versionAccessService;
    }

    /** API-VE-05 임의 두 버전 일반 비교 */
    @GetMapping
    public ApiResponse<List<DifferenceResponse>> compare(
            @RequestParam(name = "left_document_version_id") Long leftVersionId,
            @RequestParam(name = "right_document_version_id") Long rightVersionId,
            @RequestParam(name = "account_key", required = false) String accountKey,
            @RequestParam(name = "period_month", required = false) String periodMonth,
            @RequestParam(name = "cursor", required = false) String cursor,
            @RequestParam(name = "page_size", required = false) Integer pageSize,
            @CurrentUserId Long userId) {
        versionAccessService.requireVersion(userId, leftVersionId);
        versionAccessService.requireVersion(userId, rightVersionId);
        Page<DifferenceResponse> page = versionComparisonService.compare(leftVersionId, rightVersionId, accountKey,
                periodMonth, cursor, pageSize);
        return ApiResponse.page(page.items(), page.nextCursor());
    }
}
