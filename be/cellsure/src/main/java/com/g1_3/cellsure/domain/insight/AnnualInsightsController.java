package com.g1_3.cellsure.domain.insight;

import java.time.Duration;
import java.util.Map;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.global.auth.CurrentUserId;
import com.g1_3.cellsure.global.response.ApiResponse;

import tools.jackson.databind.json.JsonMapper;

/** 경영기획용 연간 인사이트 조회(#606, FR-E4-01). 분석 서비스 연결은 {@link AnalysisService}가 한다. */
@RestController
public class AnnualInsightsController {
    /** 연간 분석은 LLM 없이 CellSure API만 다시 읽으므로 LLM 경로(cellsure.insights.llm-read-timeout)보다 짧게 둔다. */
    static final Duration READ_TIMEOUT = Duration.ofSeconds(30);

    private final UserQueryService users;
    private final AnalysisService analysis;

    public AnnualInsightsController(UserQueryService users, JsonMapper json,
            @Value("${cellsure.insights.annual-analysis-url:}") String url) {
        this.users = users;
        this.analysis = new AnalysisService(url, "/annual-insights", READ_TIMEOUT, json,
                "ANNUAL_ANALYSIS_UNAVAILABLE", "연간 분석 데이터를 불러올 수 없습니다.");
    }

    @GetMapping("/api/v1/annual-insights")
    public ResponseEntity<ApiResponse<?>> read(@CurrentUserId Long actor,
            @RequestParam("collection_cycle_id") long cycleId) {
        users.requirePlanner(actor);
        return analysis.ask(Map.of("user_id", actor.toString(), "cycle_id", Long.toString(cycleId)));
    }
}
