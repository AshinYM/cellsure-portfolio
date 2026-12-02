package com.g1_3.cellsure.domain.insight;

import java.net.URI;
import java.time.Duration;
import java.util.List;
import java.util.Map;
import java.util.regex.Pattern;

import org.springframework.http.CacheControl;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.web.client.HttpClientErrorException;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;

import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.response.ApiResponse;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * 경영기획 인사이트 조회의 공통 연결(#606 연간 인사이트, CELL-227 소명 검증·변동 원인). BE는 계산하지 않고, 분석 서비스 입구 하나에
 * POST로 묻고 받은 JSON 객체를 그대로 data로 돌려준다.
 * <ul>
 *   <li>주소는 설정으로 받는다. 비어 있으면 503이다(분석 서비스가 아직 없는 환경)</li>
 *   <li>받는 주소는 같은 호스트의 루프백이나 클러스터 안 서비스 이름(예: {@code cellsure-annual-insights},
 *       {@code x.<네임스페이스>.svc.cluster.local})뿐이다. 분석 서비스는 요청 본문의 user_id로 행동하므로 밖의 주소로 보내지 않는다.
 *       12/2 Infra 결정으로 분석 서비스는 BE와 다른 Pod에 있다(#619)</li>
 *   <li>분석 쪽 404는 404(없는 회차 등), 그 밖의 실패·시간 초과·객체가 아닌 응답은 503이다. BE는 계속 동작한다</li>
 * </ul>
 */
final class AnalysisService {

    private static final List<String> LOOPBACK = List.of("127.0.0.1", "::1", "[::1]");
    /** 같은 네임스페이스의 서비스 이름(DNS 라벨 하나) 또는 이름.네임스페이스.svc[.cluster.local] */
    private static final Pattern CLUSTER_SERVICE = Pattern.compile(
            "[a-z0-9]([-a-z0-9]{0,61}[a-z0-9])?(\\.[a-z0-9]([-a-z0-9]{0,61}[a-z0-9])?\\.svc(\\.cluster\\.local)?)?");
    private static final Duration CONNECT_TIMEOUT = Duration.ofSeconds(2);

    private final URI endpoint;
    private final RestClient client;
    private final JsonMapper json;
    private final String unavailableCode;
    private final String unavailableMessage;

    /**
     * @param url  설정값. 비어 있으면 연결하지 않고 늘 503
     * @param path 이 입구의 경로. 설정 주소의 경로가 이것과 다르면 시작하지 않는다(설정 실수를 기동 때 잡는다)
     */
    AnalysisService(String url, String path, Duration readTimeout, JsonMapper json, String unavailableCode,
            String unavailableMessage) {
        this.endpoint = url == null || url.isBlank() ? null : endpoint(url, path);
        this.json = json;
        this.unavailableCode = unavailableCode;
        this.unavailableMessage = unavailableMessage;
        var transport = new SimpleClientHttpRequestFactory();
        transport.setConnectTimeout(CONNECT_TIMEOUT);
        transport.setReadTimeout(readTimeout);
        this.client = RestClient.builder().requestFactory(transport).build();
    }

    /** 분석 서비스에 묻는다. payload 값은 모두 문자열로 보낸다(bigint ID를 문자열로 주고받는 API 규칙과 같다). */
    ResponseEntity<ApiResponse<?>> ask(Map<String, String> payload) {
        if (endpoint == null) {
            return unavailable();
        }
        byte[] body = json.writeValueAsBytes(payload);
        JsonNode response;
        try {
            // 분석 서비스(파이썬 http.server)가 청크 전송을 읽지 않아 길이를 알려 준다(#606).
            response = client.post().uri(endpoint).contentType(MediaType.APPLICATION_JSON)
                    .contentLength(body.length).body(body)
                    .retrieve().body(JsonNode.class);
        } catch (HttpClientErrorException.NotFound e) {
            throw new BusinessException(ErrorCode.NOT_FOUND);
        } catch (RestClientException e) {
            return unavailable();
        }
        if (response == null || !response.isObject()) {
            return unavailable();
        }
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(ApiResponse.ok(response));
    }

    private ResponseEntity<ApiResponse<?>> unavailable() {
        return ResponseEntity.status(HttpStatus.SERVICE_UNAVAILABLE).cacheControl(CacheControl.noStore())
                .body(new ApiResponse<>(false, null, new ApiResponse.ErrorBody(unavailableCode, unavailableMessage, null),
                        Map.of()));
    }

    /** 설정 주소 검사. http, 루프백이나 클러스터 안 서비스 이름, 정해진 경로만. 계정·쿼리·조각은 받지 않는다. */
    static URI endpoint(String url, String path) {
        URI uri = URI.create(url);
        String host = String.valueOf(uri.getHost());
        boolean internal = LOOPBACK.contains(host) || CLUSTER_SERVICE.matcher(host).matches();
        if (!"http".equals(uri.getScheme()) || !internal || uri.getUserInfo() != null || uri.getQuery() != null
                || uri.getFragment() != null || !path.equals(uri.getPath())) {
            throw new IllegalArgumentException("분석 서비스 주소는 루프백이나 클러스터 안 서비스의 http://…" + path + "여야 합니다.");
        }
        return uri;
    }
}
