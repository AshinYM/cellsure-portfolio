package com.g1_3.cellsure.global;

import static org.assertj.core.api.Assertions.assertThat;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.stream.IntStream;
import java.util.zip.GZIPInputStream;

import org.junit.jupiter.api.Test;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.SpringBootTest.WebEnvironment;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.context.annotation.Import;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

import com.g1_3.cellsure.global.response.ApiResponse;

/**
 * CELL-163: 큰 JSON 응답(갭 격자 1.1MB)은 gzip으로 보낸다. 압축은 Tomcat 커넥터가 하므로 실제 서버를 띄워 HTTP로 확인한다.
 * 시험용 컨트롤러는 로그인 없이 열린 /api/v1/auth 아래에 둔다(사용자 데이터 없이 응답 크기만 본다).
 */
@SpringBootTest(webEnvironment = WebEnvironment.RANDOM_PORT)
@Import(ResponseCompressionTest.CompressionTestController.class)
class ResponseCompressionTest {

    static final String LARGE = "/api/v1/auth/__compression-test/large";
    static final String SMALL = "/api/v1/auth/__compression-test/small";
    static final int LARGE_ITEMS = 2_000;

    @LocalServerPort
    int port;

    @Test
    void 큰_JSON은_gzip으로_보내고_풀면_원래_내용이다() throws Exception {
        HttpResponse<byte[]> response = get(LARGE, true);

        assertThat(response.statusCode()).isEqualTo(200);
        assertThat(response.headers().firstValue("Content-Encoding")).contains("gzip");
        String body = gunzip(response.body());
        assertThat(body).startsWith("{\"success\":true").contains("\"gap-cell-" + (LARGE_ITEMS - 1) + "\"");
        assertThat(response.body().length).isLessThan(body.length() / 5);
    }

    @Test
    void 작은_JSON은_압축하지_않는다() throws Exception {
        HttpResponse<byte[]> response = get(SMALL, true);

        assertThat(response.headers().firstValue("Content-Encoding")).isEmpty();
        assertThat(new String(response.body(), StandardCharsets.UTF_8)).contains("\"ok\"");
    }

    @Test
    void gzip을_받겠다고_하지_않은_요청에는_압축하지_않는다() throws Exception {
        HttpResponse<byte[]> response = get(LARGE, false);

        assertThat(response.headers().firstValue("Content-Encoding")).isEmpty();
        assertThat(new String(response.body(), StandardCharsets.UTF_8)).startsWith("{\"success\":true");
    }

    private HttpResponse<byte[]> get(String path, boolean acceptGzip) throws IOException, InterruptedException {
        HttpRequest.Builder request = HttpRequest.newBuilder(URI.create("http://localhost:" + port + path));
        if (acceptGzip) {
            request.header("Accept-Encoding", "gzip");
        }
        return HttpClient.newHttpClient().send(request.build(), HttpResponse.BodyHandlers.ofByteArray());
    }

    private static String gunzip(byte[] body) throws IOException {
        try (GZIPInputStream in = new GZIPInputStream(new ByteArrayInputStream(body))) {
            return new String(in.readAllBytes(), StandardCharsets.UTF_8);
        }
    }

    @TestConfiguration
    @RestController
    static class CompressionTestController {

        @GetMapping(LARGE)
        ApiResponse<List<String>> large() {
            return ApiResponse.ok(IntStream.range(0, LARGE_ITEMS).mapToObj(i -> "gap-cell-" + i).toList());
        }

        @GetMapping(SMALL)
        ApiResponse<String> small() {
            return ApiResponse.ok("ok");
        }
    }
}
