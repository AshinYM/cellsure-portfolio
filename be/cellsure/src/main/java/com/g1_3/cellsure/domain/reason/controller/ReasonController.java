package com.g1_3.cellsure.domain.reason.controller;

import java.util.List;

import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

import com.g1_3.cellsure.domain.reason.dto.PlanningRevisionRequest;
import com.g1_3.cellsure.domain.reason.dto.ReasonRequest;
import com.g1_3.cellsure.domain.reason.dto.ReasonView;
import com.g1_3.cellsure.domain.reason.dto.ReviewSubmitRequest;
import com.g1_3.cellsure.domain.reason.service.ReasonService;
import com.g1_3.cellsure.domain.reason.service.ReviewRequestService;
import com.g1_3.cellsure.domain.version.dto.ReviewDecisionResponse;
import com.g1_3.cellsure.global.auth.CurrentUserId;
import com.g1_3.cellsure.global.response.ApiResponse;

@RestController
@RequestMapping("/api/v1")
public class ReasonController {

    private final ReasonService reasonService;
    private final ReviewRequestService reviewRequestService;

    public ReasonController(ReasonService reasonService, ReviewRequestService reviewRequestService) {
        this.reasonService = reasonService;
        this.reviewRequestService = reviewRequestService;
    }

    /** API-RS-01 소명·연결 셀·자동 요약 조회. 한 버전의 소명은 많지 않아 한 페이지로 돌려준다. */
    @GetMapping("/versions/{documentVersionId}/reasons")
    public ApiResponse<List<ReasonView>> list(@PathVariable Long documentVersionId, @CurrentUserId Long userId) {
        return ApiResponse.page(reasonService.list(documentVersionId, userId), null);
    }

    /** API-RS-02 선택 셀 묶음 소명 저장 */
    @PostMapping("/versions/{documentVersionId}/reasons")
    @ResponseStatus(HttpStatus.CREATED)
    public ApiResponse<ReasonView> create(@PathVariable Long documentVersionId, @RequestBody ReasonRequest request,
            @CurrentUserId Long userId) {
        return ApiResponse.ok(reasonService.create(documentVersionId, userId, request));
    }

    /** API-RS-03 조직 소명 새 개정 저장 */
    @PostMapping("/reasons/{gapReasonId}/revisions")
    @ResponseStatus(HttpStatus.CREATED)
    public ApiResponse<ReasonView> revise(@PathVariable Long gapReasonId, @RequestBody ReasonRequest request,
            @CurrentUserId Long userId) {
        return ApiResponse.ok(reasonService.revise(gapReasonId, userId, request));
    }

    /** API-RS-04 소명 제출·검토 요청 */
    @PostMapping("/versions/{documentVersionId}/review-requests")
    @ResponseStatus(HttpStatus.CREATED)
    public ApiResponse<ReviewDecisionResponse> requestReview(@PathVariable Long documentVersionId,
            @RequestBody ReviewSubmitRequest request, @CurrentUserId Long userId) {
        return ApiResponse.ok(reviewRequestService.submit(documentVersionId, userId, request));
    }

    /** API-RV-01 소명 정리본 분리 저장 */
    @PostMapping("/reasons/{gapReasonId}/planning-revisions")
    @ResponseStatus(HttpStatus.CREATED)
    public ApiResponse<ReasonView> addPlanningRevision(@PathVariable Long gapReasonId,
            @RequestBody PlanningRevisionRequest request, @CurrentUserId Long userId) {
        return ApiResponse.ok(reasonService.addPlanningRevision(gapReasonId, userId, request));
    }
}
