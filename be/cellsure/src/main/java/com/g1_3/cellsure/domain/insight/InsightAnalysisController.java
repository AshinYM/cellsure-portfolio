package com.g1_3.cellsure.domain.insight;

import java.time.Duration;
import java.time.format.DateTimeFormatter;
import java.util.Map;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.g1_3.cellsure.domain.cycle.dto.CycleResponse;
import com.g1_3.cellsure.domain.cycle.repository.CycleQueryRepository;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.global.auth.CurrentUserId;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.response.ApiResponse;

import tools.jackson.databind.json.JsonMapper;

/**
 * 경영기획 인사이트 조회 2건(CELL-227, AI/Data 분석 B 12/2 요청). 연간 인사이트와 같이 분석 서비스 응답을 그대로 돌려준다.
 * <ul>
 *   <li>소명 검증(R'): 회차의 갭 칸마다 연결된 소명이 갭을 얼마나 설명하는지(reconciliation, 결함, 후속 질문)</li>
 *   <li>변동 원인: 회차 월의 영업이익 차이를 원인 → 조직 → 계정으로 나눈 것(소명 없는 칸 포함)</li>
 * </ul>
 * 회차는 BE가 확인한다(없으면 404). 분석 쪽에는 회차와 그 월(yyyy-MM)을 함께 넘긴다. 두 입구 모두 LLM을 불러 연간 인사이트(30초)보다
 * 오래 걸릴 수 있어 읽기 제한을 따로 둔다(기본 90초). 캠퍼스 인그레스의 기본 대기 시간(60초)도 함께 늘려야 한다.
 */
@RestController
public class InsightAnalysisController {
    private static final DateTimeFormatter YEAR_MONTH = DateTimeFormatter.ofPattern("yyyy-MM");

    private final UserQueryService users;
    private final CycleQueryRepository cycles;
    private final AnalysisService explanationAudits;
    private final AnalysisService monthlyCauses;

    public InsightAnalysisController(UserQueryService users, CycleQueryRepository cycles, JsonMapper json,
            @Value("${cellsure.insights.explanation-audit-url:}") String explanationAuditUrl,
            @Value("${cellsure.insights.monthly-causes-url:}") String monthlyCausesUrl,
            @Value("${cellsure.insights.llm-read-timeout:90s}") Duration readTimeout) {
        this.users = users;
        this.cycles = cycles;
        this.explanationAudits = new AnalysisService(explanationAuditUrl, "/explanation-audits", readTimeout, json,
                "EXPLANATION_AUDIT_UNAVAILABLE", "소명 검증 결과를 불러올 수 없습니다.");
        this.monthlyCauses = new AnalysisService(monthlyCausesUrl, "/monthly-causes", readTimeout, json,
                "MONTHLY_CAUSES_UNAVAILABLE", "변동 원인 분석을 불러올 수 없습니다.");
    }

    /** 소명 검증(R') 조회. 소명 1건당 결과 1개 */
    @GetMapping("/api/v1/explanation-audits")
    public ResponseEntity<ApiResponse<?>> explanationAudits(@CurrentUserId Long actor,
            @RequestParam("collection_cycle_id") long cycleId) {
        return explanationAudits.ask(payload(actor, cycleId));
    }

    /** 변동 원인(원인 → 조직 → 계정) 조회 */
    @GetMapping("/api/v1/monthly-causes")
    public ResponseEntity<ApiResponse<?>> monthlyCauses(@CurrentUserId Long actor,
            @RequestParam("collection_cycle_id") long cycleId) {
        return monthlyCauses.ask(payload(actor, cycleId));
    }

    private Map<String, String> payload(Long actor, long cycleId) {
        users.requirePlanner(actor);
        CycleResponse cycle = cycles.findCycle(cycleId).orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        return Map.of("user_id", actor.toString(), "cycle_id", Long.toString(cycleId),
                "year_month", cycle.collectionCycleCollectionMonth().format(YEAR_MONTH));
    }
}
