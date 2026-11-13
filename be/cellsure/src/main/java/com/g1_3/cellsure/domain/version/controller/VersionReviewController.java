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
import com.g1_3.cellsure.domain.version.dto.RejectionRequest;
import com.g1_3.cellsure.domain.version.dto.ReviewDecisionResponse;
import com.g1_3.cellsure.domain.version.dto.ReviewHistoryResponse;
import com.g1_3.cellsure.domain.version.dto.RevocationRequest;
import com.g1_3.cellsure.domain.version.service.ReviewDecisionService;
import com.g1_3.cellsure.domain.version.service.ReviewHistoryService;
import com.g1_3.cellsure.domain.version.service.VersionAccessService;
import com.g1_3.cellsure.global.auth.CurrentUserId;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.response.ApiResponse;

@RestController
@RequestMapping("/api/v1/versions/{documentVersionId}")
public class VersionReviewController {

    private final ReviewDecisionService reviewDecisionService;
    private final ReviewHistoryService reviewHistoryService;
    private final VersionAccessService versionAccessService;

    public VersionReviewController(ReviewDecisionService reviewDecisionService, ReviewHistoryService reviewHistoryService,
            VersionAccessService versionAccessService) {
        this.reviewDecisionService = reviewDecisionService;
        this.reviewHistoryService = reviewHistoryService;
        this.versionAccessService = versionAccessService;
    }

    /** API-RV-02 파일 전체 승인 = 기준 버전 지정 */
    @PostMapping("/approvals")
    @ResponseStatus(HttpStatus.CREATED)
    public ApiResponse<ReviewDecisionResponse> approve(@PathVariable Long documentVersionId,
            @RequestBody ApprovalRequest request, @CurrentUserId Long userId) {
        if (request.parseRunId() == null || request.documentVersionRowVersion() == null) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST,
                    "parse_run_id와 document_version_row_version은 필수입니다.");
        }
        return ApiResponse.ok(reviewDecisionService.approve(documentVersionId, request.parseRunId(),
                request.documentVersionRowVersion(), userId));
    }

    /** API-RV-03 사유 필수 파일 반려 */
    @PostMapping("/rejections")
    @ResponseStatus(HttpStatus.CREATED)
    public ApiResponse<ReviewDecisionResponse> reject(@PathVariable Long documentVersionId,
            @RequestBody RejectionRequest request, @CurrentUserId Long userId) {
        if (request.parseRunId() == null || request.documentVersionRowVersion() == null) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST,
                    "parse_run_id와 document_version_row_version은 필수입니다.");
        }
        return ApiResponse.ok(reviewDecisionService.reject(documentVersionId, request.parseRunId(),
                request.reviewEventReviewComment(), request.documentVersionRowVersion(), userId));
    }

    /** API-RV-04 승인 철회·승인 직전 상태 복귀 */
    @PostMapping("/revocations")
    @ResponseStatus(HttpStatus.CREATED)
    public ApiResponse<ReviewDecisionResponse> revoke(@PathVariable Long documentVersionId,
            @RequestBody RevocationRequest request, @CurrentUserId Long userId) {
        if (request.revokedReviewEventId() == null || request.documentVersionRowVersion() == null) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST,
                    "revoked_review_event_id와 document_version_row_version은 필수입니다.");
        }
        return ApiResponse.ok(reviewDecisionService.revoke(documentVersionId, request.revokedReviewEventId(),
                request.reviewEventReviewComment(), request.documentVersionRowVersion(), userId));
    }

    /** API-SY-04 버전 판단 이력·당시 소명 참조 */
    @GetMapping("/review-history")
    public ApiResponse<ReviewHistoryResponse> reviewHistory(@PathVariable Long documentVersionId,
            @CurrentUserId Long userId) {
        versionAccessService.requireVersion(userId, documentVersionId);
        return ApiResponse.ok(reviewHistoryService.history(documentVersionId));
    }
}
