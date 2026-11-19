package com.g1_3.cellsure.global;

import static org.hamcrest.Matchers.aMapWithSize;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.availability.AvailabilityChangeEvent;
import org.springframework.boot.availability.ReadinessState;
import org.springframework.boot.health.contributor.Health;
import org.springframework.boot.health.contributor.HealthIndicator;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.context.ApplicationContext;
import org.springframework.context.annotation.Bean;
import org.springframework.test.web.servlet.MockMvc;

/**
 * Kubernetes probe(Infra 요청). readiness는 기동 상태·DB를 보고 실패하면 503, liveness는 DB와 무관하게 앱 상태만 본다.
 * DB 장애는 db 헬스 지표를 바꿔 끼워 흉내 낸다. 실제 DB 연결 확인은 기본 db 지표가 맡는다.
 */
@SpringBootTest
@AutoConfigureMockMvc
class HealthProbeIntegrationTest {

    private static final String READINESS = "/actuator/health/readiness";
    private static final String LIVENESS = "/actuator/health/liveness";

    @Autowired
    MockMvc mockMvc;

    @Autowired
    ApplicationContext context;

    @AfterEach
    void restore() {
        DbHealth.current = Health.up().build();
        AvailabilityChangeEvent.publish(context, ReadinessState.ACCEPTING_TRAFFIC);
    }

    @Test
    void 준비되면_로그인_없이_200과_상태만_준다() throws Exception {
        for (String path : new String[] {READINESS, LIVENESS}) {
            mockMvc.perform(get(path))
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$.status").value("UP"))
                    .andExpect(jsonPath("$", aMapWithSize(1)));
        }
    }

    @Test
    void DB에_연결할_수_없으면_readiness만_503이고_liveness는_200이다() throws Exception {
        DbHealth.current = Health.down().withDetail("error", "connection refused").build();

        mockMvc.perform(get(READINESS))
                .andExpect(status().isServiceUnavailable())
                .andExpect(jsonPath("$.status").value("DOWN"))
                .andExpect(jsonPath("$", aMapWithSize(1)));
        mockMvc.perform(get(LIVENESS))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status").value("UP"));
    }

    @Test
    void 요청을_받지_않는_상태면_readiness가_503이다() throws Exception {
        AvailabilityChangeEvent.publish(context, ReadinessState.REFUSING_TRAFFIC);

        mockMvc.perform(get(READINESS))
                .andExpect(status().isServiceUnavailable())
                .andExpect(jsonPath("$.status").value("OUT_OF_SERVICE"));
        mockMvc.perform(get(LIVENESS))
                .andExpect(status().isOk());
    }

    @Test
    void 전체_헬스와_다른_관리_경로는_로그인_없이_열리지_않는다() throws Exception {
        mockMvc.perform(get("/actuator/health")).andExpect(status().isUnauthorized());
        mockMvc.perform(get("/actuator/env")).andExpect(status().isUnauthorized());
    }

    /** 이 이름의 빈이 있으면 기본 DataSource 지표 대신 쓰인다(ConditionalOnMissingBean). 지표 이름은 "db"다. */
    @TestConfiguration
    static class DbHealth {

        static volatile Health current = Health.up().build();

        @Bean
        HealthIndicator dbHealthIndicator() {
            return () -> current;
        }
    }
}
