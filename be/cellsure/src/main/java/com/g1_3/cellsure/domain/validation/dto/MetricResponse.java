package com.g1_3.cellsure.domain.validation.dto;

import java.time.OffsetDateTime;

/**
 * API-QA-01 Metric. 9개 필드에 측정 상태와 설명을 더한다(11/23 계약 보완).
 * status: measured·no_case·unmeasured·reference. no_case·unmeasured의 ratio는 null이며 0%로 바꾸지 않는다.
 * mlflow_run_id는 MVP 기간 null(D-22), 양식·버전 미연결 집계의 ID는 null이다.
 */
public record MetricResponse(
        String datasetId,
        String mlflowRunId,
        String metricName,
        Long templateId,
        Long documentVersionId,
        Integer numerator,
        Integer denominator,
        String ratio,
        OffsetDateTime measuredAt,
        String status,
        String note) {
}
