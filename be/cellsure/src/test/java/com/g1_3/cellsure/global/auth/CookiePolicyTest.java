package com.g1_3.cellsure.global.auth;

import static org.assertj.core.api.Assertions.assertThat;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.util.List;

import org.junit.jupiter.api.Test;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.SpringBootTest.WebEnvironment;
import org.springframework.boot.test.web.server.LocalServerPort;

/**
 * 실제 HTTP 응답의 쿠키 속성을 본다. MockMvc는 CSRF 쿠키를 응답에 싣지 않아 실제 서버로 확인한다.
 * 세션 쿠키는 HttpOnly·Secure·SameSite=Lax, CSRF 쿠키는 FE가 읽어 헤더로 보내야 하므로 HttpOnly가 아니다.
 */
@SpringBootTest(webEnvironment = WebEnvironment.RANDOM_PORT)
class CookiePolicyTest {

    @LocalServerPort
    int port;

    @Test
    void 로그인_시작_응답의_세션_쿠키와_CSRF_쿠키_속성() throws Exception {
        HttpResponse<Void> response = HttpClient.newHttpClient().send(
                HttpRequest.newBuilder(URI.create("http://localhost:" + port + "/api/v1/auth/google")).build(),
                HttpResponse.BodyHandlers.discarding());

        assertThat(response.statusCode()).isEqualTo(302);
        List<String> cookies = response.headers().allValues("Set-Cookie");
        assertThat(cookies).anySatisfy(cookie -> assertThat(cookie)
                .startsWith("JSESSIONID=").contains("HttpOnly", "Secure", "SameSite=Lax"));
        assertThat(cookies).anySatisfy(cookie -> assertThat(cookie)
                .startsWith("XSRF-TOKEN=").doesNotContain("HttpOnly"));
    }

    @Test
    void 로그인하지_않은_API_응답에도_CSRF_쿠키를_준다() throws Exception {
        HttpResponse<String> response = HttpClient.newHttpClient().send(
                HttpRequest.newBuilder(URI.create("http://localhost:" + port + "/api/v1/me")).build(),
                HttpResponse.BodyHandlers.ofString());

        assertThat(response.statusCode()).isEqualTo(401);
        assertThat(response.headers().allValues("Set-Cookie")).anyMatch(cookie -> cookie.startsWith("XSRF-TOKEN="));
    }
}
