package com.g1_3.cellsure.domain.cycle.controller;

import java.util.List;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.g1_3.cellsure.domain.cycle.dto.SubmissionResponse;
import com.g1_3.cellsure.domain.cycle.service.SubmissionService;
import com.g1_3.cellsure.global.auth.CurrentUserId;
import com.g1_3.cellsure.global.response.ApiResponse;
import com.g1_3.cellsure.global.response.CursorPage;

@RestController
@RequestMapping("/api/v1/submissions")
public class SubmissionController {

    private final SubmissionService submissionService;

    public SubmissionController(SubmissionService submissionService) {
        this.submissionService = submissionService;
    }

    /** API-SY-02 제출 대상·소명 요청·반영본·알림 현황 */
    @GetMapping
    public ApiResponse<List<SubmissionResponse>> list(@RequestParam("collection_cycle_id") Long collectionCycleId,
            @RequestParam(name = "organization_id", required = false) Long organizationId,
            @RequestParam(name = "workflow_status", required = false) String workflowStatus,
            @RequestParam(name = "cursor", required = false) Long cursor,
            @RequestParam(name = "page_size", required = false) Integer pageSize,
            @CurrentUserId Long userId) {
        CursorPage<SubmissionResponse> page = submissionService.list(userId, collectionCycleId, organizationId,
                workflowStatus, cursor, pageSize);
        return ApiResponse.page(page.items(), page.nextCursor());
    }
}
