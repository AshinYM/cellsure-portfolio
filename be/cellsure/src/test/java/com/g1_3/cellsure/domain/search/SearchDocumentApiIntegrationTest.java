package com.g1_3.cellsure.domain.search;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.util.List;
import java.util.Map;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.transaction.annotation.Transactional;

import tools.jackson.databind.json.JsonMapper;

/**
 * 검색 문서 API의 인증 경계(RAG 2단계 12/4).
 * - 적재(pending·저장)는 실행 전용 서비스 키만, 사용자 대신 없이. AX 색인 작업이 run-worker 안에서 돈다
 * - 유사 검색은 대리 서비스 키 + 경영기획(X-On-Behalf-Of). 본문에 질문 벡터를 실어야 해 POST지만 읽기 전용이다
 * 시험 키: ax-mcp = "test-service-key", ax-run = "test-run-key"의 SHA-256(AgentRunIntegrationTest와 같다).
 */
@SpringBootTest(properties = {
        "cellsure.auth.service-keys=ax-mcp:b606c5f8627d02065f5ad082858a7612189f77631976c9a5212f4b5d8aa0466a,"
                + "ax-run:f9a943cf40e03d51b0b75f265bc5243c29b610ce75ee49bc94fcb855ab66eaeb",
        "cellsure.auth.agent-run-services=ax-run"})
@AutoConfigureMockMvc
@Transactional
class SearchDocumentApiIntegrationTest {

    static final String MCP_KEY = "test-service-key";
    static final String RUN_KEY = "test-run-key";
    static final String VERSION = "text-embedding-3-large@1536";

    @Autowired MockMvc mockMvc;
    @Autowired JdbcTemplate jdbc;
    @Autowired JsonMapper jsonMapper;

    @Test
    void 실행_전용_키로_적재할_소명을_읽는다() throws Exception {
        mockMvc.perform(get("/api/v1/search-documents/pending").param("embedding_version", VERSION)
                        .header("X-Service-Key", RUN_KEY))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data").isArray());
    }

    @Test
    void 실행_전용_키로_저장하고_잘못된_차원은_400이다() throws Exception {
        String body = jsonMapper.writeValueAsString(Map.of("documents", List.of(Map.of(
                "reason_revision_id", 1, "embedding_version", VERSION, "content_sha256", "0".repeat(64),
                "embedding", List.of(0.1, 0.2)))));

        mockMvc.perform(put("/api/v1/search-documents").header("X-Service-Key", RUN_KEY)
                        .contentType("application/json").content(body))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("INVALID_REQUEST"));
    }

    @Test
    void 적재_경로는_다른_서비스_키와_사람_세션에_막힌다() throws Exception {
        long planner = user("it-sd-api-planner", "PLANNER");

        mockMvc.perform(get("/api/v1/search-documents/pending").param("embedding_version", VERSION)
                        .header("X-Service-Key", MCP_KEY).header("X-On-Behalf-Of", planner))
                .andExpect(status().isForbidden());
        mockMvc.perform(get("/api/v1/search-documents/pending").param("embedding_version", VERSION))
                .andExpect(status().isUnauthorized());
    }

    @Test
    void 실행_전용_키는_사용자를_대신해_적재하지_않는다() throws Exception {
        long planner = user("it-sd-api-run-obo", "PLANNER");

        mockMvc.perform(get("/api/v1/search-documents/pending").param("embedding_version", VERSION)
                        .header("X-Service-Key", RUN_KEY).header("X-On-Behalf-Of", planner))
                .andExpect(status().isForbidden());
    }

    @Test
    void 대리_키로_경영기획은_검색하고_조직_담당자는_403이다() throws Exception {
        long planner = user("it-sd-api-search-planner", "PLANNER");
        long member = user("it-sd-api-search-member", "ORG_MEMBER");
        String body = jsonMapper.writeValueAsString(Map.of("embedding", zeros(), "embedding_version", VERSION));

        int plannerStatus = mockMvc.perform(post("/api/v1/search-documents/search")
                        .header("X-Service-Key", MCP_KEY).header("X-On-Behalf-Of", planner)
                        .contentType("application/json").content(body))
                .andReturn().getResponse().getStatus();
        // pgvector가 있는 DB면 200, 없으면 503(키워드 대체 신호). 어느 쪽이든 인증 경계는 통과했다
        assertThat(plannerStatus).isIn(200, 503);

        mockMvc.perform(post("/api/v1/search-documents/search")
                        .header("X-Service-Key", MCP_KEY).header("X-On-Behalf-Of", member)
                        .contentType("application/json").content(body))
                .andExpect(status().isForbidden());
    }

    @Test
    void 대리_키로_다른_POST는_여전히_막힌다() throws Exception {
        long planner = user("it-sd-api-other-post", "PLANNER");

        mockMvc.perform(post("/api/v1/search-documents/searchx").header("X-Service-Key", MCP_KEY)
                        .header("X-On-Behalf-Of", planner).contentType("application/json").content("{}"))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.error.message").value("서비스 계정은 조회만 할 수 있습니다."));
    }

    @Test
    void 임베딩_배열에_null이_있으면_500이_아니라_400_INVALID_REQUEST다() throws Exception {
        long planner = user("it-sd-api-null-embedding", "PLANNER");
        List<Object> embedding = new java.util.ArrayList<>(java.util.Collections.nCopies(1536, 0.1));
        embedding.set(1, null);
        String body = jsonMapper.writeValueAsString(Map.of("embedding", embedding, "embedding_version", VERSION));

        mockMvc.perform(post("/api/v1/search-documents/search")
                        .header("X-Service-Key", MCP_KEY).header("X-On-Behalf-Of", planner)
                        .contentType("application/json").content(body))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("INVALID_REQUEST"));
    }

    @Test
    void 저장_요청의_documents에_null_원소가_있으면_400_INVALID_REQUEST다() throws Exception {
        String body = "{\"documents\": [null]}";

        mockMvc.perform(put("/api/v1/search-documents").header("X-Service-Key", RUN_KEY)
                        .contentType("application/json").content(body))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("INVALID_REQUEST"));
    }

    @Test
    void organization_ids와_account_keys는_snake_case로_파싱되어_검색까지_간다() throws Exception {
        long planner = user("it-sd-api-filter-ok", "PLANNER");
        String body = jsonMapper.writeValueAsString(Map.of("embedding", zeros(), "embedding_version", VERSION,
                "organization_id", 1, "organization_ids", List.of(1, 2), "account_keys", List.of(" 4100 ", "5200")));

        int status = mockMvc.perform(post("/api/v1/search-documents/search")
                        .header("X-Service-Key", MCP_KEY).header("X-On-Behalf-Of", planner)
                        .contentType("application/json").content(body))
                .andReturn().getResponse().getStatus();

        // 필터 파싱·검증을 통과해 검색 단계까지 갔다: pgvector가 있으면 200, 없으면 503
        assertThat(status).isIn(200, 503);
    }

    @Test
    void 필터_필드가_snake_case로_들어오고_잘못된_필터는_400이다() throws Exception {
        long planner = user("it-sd-api-filter-body", "PLANNER");
        List<Float> vector = zeros();
        String nullOrg = jsonMapper.writeValueAsString(Map.of("embedding", vector, "embedding_version", VERSION,
                "organization_ids", java.util.Arrays.asList(1, null)));
        String emptyAccount = jsonMapper.writeValueAsString(Map.of("embedding", vector, "embedding_version", VERSION,
                "account_keys", List.of()));

        for (String body : List.of(nullOrg, emptyAccount)) {
            mockMvc.perform(post("/api/v1/search-documents/search")
                            .header("X-Service-Key", MCP_KEY).header("X-On-Behalf-Of", planner)
                            .contentType("application/json").content(body))
                    .andExpect(status().isBadRequest())
                    .andExpect(jsonPath("$.error.code").value("INVALID_REQUEST"));
        }
    }

    private static List<Float> zeros() {
        List<Float> v = new java.util.ArrayList<>(java.util.Collections.nCopies(1536, 0f));
        v.set(0, 1f);
        return v;
    }

    private long user(String key, String role) {
        return jdbc.queryForObject("""
                insert into app_users (app_user_oauth_subject, app_user_email, app_user_display_name, app_user_role)
                values (?, ?, ?, ?) returning app_user_id
                """, Long.class, key, key + "@example.com", key, role);
    }
}
