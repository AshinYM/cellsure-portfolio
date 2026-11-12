package com.g1_3.cellsure.domain.version.controller;

import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

import com.g1_3.cellsure.domain.version.dto.ApprovalRequest;
import com.g1_3.cellsure.domain.version.dto.ApprovalResponse;
import com.g1_3.cellsure.domain.version.dto.ReviewHistoryResponse;
import com.g1_3.cellsure.domain.version.service.ApprovalService;
import com.g1_3.cellsure.domain.version.service.ReviewHistoryService;
import com.g1_3.cellsure.global.auth.CurrentUserId;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.response.ApiResponse;

@RestController
@RequestMapping("/api/v1/versions/{documentVersionId}")
public class VersionReviewController {

    private final ApprovalService approvalService;
    private final ReviewHistoryService reviewHistoryService;

    public VersionReviewController(ApprovalService approvalService, ReviewHistoryService reviewHistoryService) {
        this.approvalService = approvalService;
        this.reviewHistoryService = reviewHistoryService;
    }

    /** API-RV-02 파일 전체 승인 = 기준 버전 지정 */
    @PostMapping("/approvals")
    @ResponseStatus(HttpStatus.CREATED)
    public ApiResponse<ApprovalResponse> approve(@PathVariable Long documentVersionId,
            @RequestBody ApprovalRequest request, @CurrentUserId Long userId) {
        if (request.parseRunId() == null || request.documentVersionRowVersion() == null) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST,
                    "parse_run_id와 document_version_row_version은 필수입니다.");
        }
        return ApiResponse.ok(approvalService.approve(documentVersionId, request.parseRunId(),
                request.documentVersionRowVersion(), userId));
    }

    /** API-SY-04 버전 판단 이력·당시 소명 참조 */
    @GetMapping("/review-history")
    public ApiResponse<ReviewHistoryResponse> reviewHistory(@PathVariable Long documentVersionId) {
        return ApiResponse.ok(reviewHistoryService.history(documentVersionId));
    }
}
