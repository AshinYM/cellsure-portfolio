package com.g1_3.cellsure.domain.insight;

import java.net.URI;
import java.time.Duration;
import java.util.List;
import java.util.Map;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.CacheControl;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;

import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.global.auth.CurrentUserId;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.response.ApiResponse;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/** 경영기획용 조회. 분석 프로세스는 같은 호스트의 루프백에서 실행한다. */
@RestController
public class AnnualInsightsController {
    private final UserQueryService users;
    private final RestClient analysis;
    private final URI endpoint;
    private final JsonMapper json;

    public AnnualInsightsController(UserQueryService users, JsonMapper json,
            @Value("${cellsure.insights.annual-analysis-url:}") String url) {
        this.users = users;
        this.json = json;
        this.endpoint = url.isBlank() ? null : localEndpoint(url);
        var transport = new SimpleClientHttpRequestFactory();
        transport.setConnectTimeout(Duration.ofSeconds(2));
        transport.setReadTimeout(Duration.ofSeconds(30));
        this.analysis = RestClient.builder().requestFactory(transport).build();
    }

    @GetMapping("/api/v1/annual-insights")
    public ResponseEntity<ApiResponse<?>> read(@CurrentUserId Long actor,
            @RequestParam("collection_cycle_id") long cycleId) {
        users.requirePlanner(actor);
        if (endpoint == null) {
            return unavailable();
        }
        byte[] payload = json.writeValueAsBytes(Map.of("user_id", actor.toString(), "cycle_id", Long.toString(cycleId)));
        JsonNode response;
        try {
            response = analysis.post().uri(endpoint).contentType(MediaType.APPLICATION_JSON)
                    .contentLength(payload.length).body(payload)
                    .retrieve().body(JsonNode.class);
        } catch (org.springframework.web.client.HttpClientErrorException.NotFound e) {
            throw new BusinessException(ErrorCode.NOT_FOUND);
        } catch (RestClientException e) {
            return unavailable();
        }
        if (response == null || !response.isObject()) {
            return unavailable();
        }
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(ApiResponse.ok(response));
    }

    private static ResponseEntity<ApiResponse<?>> unavailable() {
        return ResponseEntity.status(HttpStatus.SERVICE_UNAVAILABLE).cacheControl(CacheControl.noStore())
                .body(new ApiResponse<>(false, null,
                        new ApiResponse.ErrorBody("ANNUAL_ANALYSIS_UNAVAILABLE", "연간 분석 데이터를 불러올 수 없습니다.", null), Map.of()));
    }

    private static URI localEndpoint(String url) {
        URI uri = URI.create(url);
        if (!"http".equals(uri.getScheme()) || !List.of("127.0.0.1", "::1", "[::1]").contains(String.valueOf(uri.getHost()))
                || uri.getUserInfo() != null || uri.getQuery() != null || uri.getFragment() != null
                || !"/annual-insights".equals(uri.getPath())) {
            throw new IllegalArgumentException("연간 분석 주소는 루프백의 /annual-insights여야 합니다.");
        }
        return uri;
    }
}
