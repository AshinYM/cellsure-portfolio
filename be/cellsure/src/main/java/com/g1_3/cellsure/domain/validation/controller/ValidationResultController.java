package com.g1_3.cellsure.domain.validation.controller;

import java.util.List;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.g1_3.cellsure.domain.validation.dto.MetricResponse;
import com.g1_3.cellsure.domain.validation.service.ValidationResultService;
import com.g1_3.cellsure.global.auth.CurrentUserId;
import com.g1_3.cellsure.global.response.ApiResponse;

@RestController
public class ValidationResultController {

    private final ValidationResultService validationResultService;

    public ValidationResultController(ValidationResultService validationResultService) {
        this.validationResultService = validationResultService;
    }

    /** API-QA-01 인식률과 평가 지표 조회. mlflow_run_id는 MVP 기간 필터를 생략한다(D-22). */
    @GetMapping("/api/v1/validation-results")
    public ApiResponse<List<MetricResponse>> list(
            @RequestParam(name = "dataset_id", required = false) String datasetId,
            @CurrentUserId Long userId) {
        return ApiResponse.page(validationResultService.list(userId, datasetId), null);
    }
}
