package com.g1_3.cellsure.domain.insight;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

import java.io.IOException;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.time.LocalDate;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.CopyOnWriteArrayList;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;

import com.g1_3.cellsure.domain.cycle.dto.CycleResponse;
import com.g1_3.cellsure.domain.cycle.repository.CycleQueryRepository;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.response.ApiResponse;
import com.sun.net.httpserver.HttpServer;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/** CELL-227: 인사이트 조회의 분석 서비스 연결. 루프백에 실제 HTTP 서버를 띄워 분석 서비스 역할을 시킨다. */
class AnalysisServiceTest {

    final JsonMapper json = JsonMapper.builder().build();
    final List<String> received = new CopyOnWriteArrayList<>();
    HttpServer server;

    @AfterEach
    void stop() {
        if (server != null) {
            server.stop(0);
        }
    }

    /** path에 status·body로 답하는 분석 서비스. delayMs만큼 늦게 답한다. 받은 본문은 received에 쌓는다. */
    String serve(String path, int status, String body, long delayMs) throws IOException {
        server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext(path, exchange -> {
            String length = exchange.getRequestHeaders().getFirst("Content-Length");
            received.add(length + " " + new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8));
            try {
                Thread.sleep(delayMs);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
            }
            byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
            exchange.getResponseHeaders().add("Content-Type", "application/json");
            exchange.sendResponseHeaders(status, bytes.length);
            exchange.getResponseBody().write(bytes);
            exchange.close();
        });
        server.start();
        return "http://127.0.0.1:" + server.getAddress().getPort() + path;
    }

    AnalysisService service(String url, String path, Duration timeout) {
        return new AnalysisService(url, path, timeout, json, "TEST_UNAVAILABLE", "불러올 수 없습니다.");
    }

    static String errorCode(ResponseEntity<ApiResponse<?>> response) {
        return response.getBody().error().code();
    }

    @Test
    void 주소는_루프백과_클러스터_안_서비스_이름만_받는다() {
        for (String ok : List.of("http://127.0.0.1:8087/monthly-causes", "http://[::1]:8087/monthly-causes",
                "http://cellsure-annual-insights:8087/monthly-causes",
                "http://cellsure-annual-insights.team-g1-3.svc:8087/monthly-causes",
                "http://cellsure-annual-insights.team-g1-3.svc.cluster.local:8087/monthly-causes")) {
            assertThat(AnalysisService.endpoint(ok, "/monthly-causes")).as(ok).isNotNull();
        }
        for (String bad : List.of("https://127.0.0.1:8087/monthly-causes", "http://example.com/monthly-causes",
                "http://10.0.0.5:8087/monthly-causes", "http://evil.example.svc.attacker.io/monthly-causes",
                "http://127.0.0.1:8087/annual-insights", "http://127.0.0.1:8087/monthly-causes?x=1",
                "http://user@127.0.0.1:8087/monthly-causes")) {
            assertThatThrownBy(() -> AnalysisService.endpoint(bad, "/monthly-causes")).as(bad)
                    .isInstanceOf(IllegalArgumentException.class);
        }
    }

    @Test
    void 잘못된_주소_설정은_기동할_때_막는다() {
        assertThatThrownBy(() -> service("http://example.com/monthly-causes", "/monthly-causes", Duration.ofSeconds(1)))
                .isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void 주소가_비어_있으면_부르지_않고_503() {
        ResponseEntity<ApiResponse<?>> response = service("", "/monthly-causes", Duration.ofSeconds(1))
                .ask(Map.of("user_id", "1"));
        assertThat(response.getStatusCode()).isEqualTo(HttpStatus.SERVICE_UNAVAILABLE);
        assertThat(errorCode(response)).isEqualTo("TEST_UNAVAILABLE");
    }

    @Test
    void 분석_응답_객체를_그대로_data로_돌려주고_요청은_길이를_알려_보낸다() throws IOException {
        String url = serve("/monthly-causes", 200, "{\"causes\":[{\"cause_id\":\"C1\",\"profit_impact\":-1200}]}", 0);
        ResponseEntity<ApiResponse<?>> response = service(url, "/monthly-causes", Duration.ofSeconds(5))
                .ask(Map.of("user_id", "1361"));

        assertThat(response.getStatusCode()).isEqualTo(HttpStatus.OK);
        JsonNode data = (JsonNode) response.getBody().data();
        assertThat(data.get("causes").get(0).get("profit_impact").asInt()).isEqualTo(-1200);
        assertThat(received).containsExactly("18 {\"user_id\":\"1361\"}");
    }

    @Test
    void 분석_쪽_404는_404로() throws IOException {
        String url = serve("/explanation-audits", 404, "{}", 0);
        AnalysisService service = service(url, "/explanation-audits", Duration.ofSeconds(5));
        assertThatThrownBy(() -> service.ask(Map.of("user_id", "1")))
                .isInstanceOfSatisfying(BusinessException.class, e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.NOT_FOUND));
    }

    @Test
    void 분석_쪽_실패_객체가_아닌_응답_시간_초과는_503() throws IOException {
        String failing = serve("/a", 500, "{}", 0);
        assertThat(errorCode(service(failing, "/a", Duration.ofSeconds(5)).ask(Map.of()))).isEqualTo("TEST_UNAVAILABLE");
        stop();
        String array = serve("/b", 200, "[1,2]", 0);
        assertThat(errorCode(service(array, "/b", Duration.ofSeconds(5)).ask(Map.of()))).isEqualTo("TEST_UNAVAILABLE");
        stop();
        String slow = serve("/c", 200, "{}", 1500);
        assertThat(errorCode(service(slow, "/c", Duration.ofMillis(300)).ask(Map.of()))).isEqualTo("TEST_UNAVAILABLE");
    }

    @Test
    void 닿지_않는_분석_서비스는_503() {
        ResponseEntity<ApiResponse<?>> response = service("http://127.0.0.1:1/monthly-causes", "/monthly-causes",
                Duration.ofSeconds(1)).ask(Map.of());
        assertThat(response.getStatusCode()).isEqualTo(HttpStatus.SERVICE_UNAVAILABLE);
    }

    @Test
    void 새_조회는_경영기획만_회차를_확인하고_회차_월을_함께_넘긴다() throws IOException {
        String url = serve("/monthly-causes", 200, "{}", 0);
        UserQueryService users = mock(UserQueryService.class);
        CycleQueryRepository cycles = mock(CycleQueryRepository.class);
        when(cycles.findCycle(788L)).thenReturn(Optional.of(new CycleResponse(788L, 2026, LocalDate.of(2026, 2, 1), 625L,
                null, "OPEN", null, null, null, 1)));
        when(cycles.findCycle(999L)).thenReturn(Optional.empty());
        var controller = new InsightAnalysisController(users, cycles, json, "", url, Duration.ofSeconds(5));

        assertThat(controller.monthlyCauses(1361L, 788L).getStatusCode()).isEqualTo(HttpStatus.OK);
        assertThat(received).hasSize(1);
        JsonNode sent = json.readTree(received.getFirst().substring(received.getFirst().indexOf(' ') + 1));
        assertThat(sent.get("user_id").asString()).isEqualTo("1361");
        assertThat(sent.get("cycle_id").asString()).isEqualTo("788");
        assertThat(sent.get("year_month").asString()).isEqualTo("2026-02");

        assertThatThrownBy(() -> controller.monthlyCauses(1361L, 999L))
                .isInstanceOfSatisfying(BusinessException.class, e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.NOT_FOUND));
        // 소명 검증 주소는 비어 있다 → 503(분석 쪽 입구가 아직 없는 환경)
        assertThat(errorCode(controller.explanationAudits(1361L, 788L))).isEqualTo("EXPLANATION_AUDIT_UNAVAILABLE");

        doThrow(new BusinessException(ErrorCode.FORBIDDEN)).when(users).requirePlanner(anyLong());
        assertThatThrownBy(() -> controller.monthlyCauses(1364L, 788L)).isInstanceOf(BusinessException.class);
        assertThat(received).hasSize(1);   // 권한 없으면 분석 쪽을 부르지 않는다
    }
}
