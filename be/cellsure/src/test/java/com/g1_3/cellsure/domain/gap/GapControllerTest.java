package com.g1_3.cellsure.domain.gap;

import static org.mockito.BDDMockito.given;
import static org.mockito.BDDMockito.willThrow;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.math.BigDecimal;
import java.time.OffsetDateTime;
import java.util.List;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.WebMvcTest;
import org.springframework.context.annotation.Import;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

import tools.jackson.databind.json.JsonMapper;

import com.g1_3.cellsure.domain.gap.controller.GapController;
import com.g1_3.cellsure.domain.gap.dto.GapCellResponse;
import com.g1_3.cellsure.domain.gap.dto.GapComparisonResponse;
import com.g1_3.cellsure.domain.gap.dto.GapPolicyResponse;
import com.g1_3.cellsure.domain.gap.dto.GapsResponse;
import com.g1_3.cellsure.domain.gap.entity.ChangeKind;
import com.g1_3.cellsure.domain.gap.entity.ComparisonKind;
import com.g1_3.cellsure.domain.gap.service.GapQueryService;
import com.g1_3.cellsure.domain.version.dto.DocumentVersionResponse;
import com.g1_3.cellsure.domain.version.service.VersionAccessService;
import com.g1_3.cellsure.global.config.JacksonConfig;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

@WebMvcTest(controllers = GapController.class)
@Import(JacksonConfig.class)
class GapControllerTest {

    static final OffsetDateTime AT = OffsetDateTime.parse("2026-11-12T09:00:00+09:00");

    @Autowired
    MockMvc mockMvc;

    @MockitoBean
    VersionAccessService versionAccessService;

    @MockitoBean
    GapQueryService gapQueryService;

    @Test
    void 갭은_비교_종류_셀_단위_차이_정책을_문자열_수치로_돌려준다() throws Exception {
        var rules = JsonMapper.builder().build().readTree("{\"zero_baseline\":{\"rate\":\"skip\"}}");
        given(gapQueryService.gaps(23L)).willReturn(new GapsResponse(
                new DocumentVersionResponse(23L, 10L, 1L, 70L, 3, 501L, "", null, null, 7L, AT, 22L, null, 400L, AT, 2),
                List.of(new GapComparisonResponse(901L, 70L, 43L, 42L, ComparisonKind.PREVIOUS_VS_CURRENT,
                        "gap-engine-0.1", AT)),
                List.of(new GapCellResponse(1L, 901L, 2L, 3L, "T-01|2026-05-01|2026-05-31", ChangeKind.CHANGED,
                        new BigDecimal("25000"), new BigDecimal("0.025"), true)),
                new GapPolicyResponse(1L, 1, new BigDecimal("0.05"), new BigDecimal("20000"), "OR", rules, null, 8L,
                        AT),
                List.of()));

        mockMvc.perform(get("/api/v1/versions/23/gaps").header("X-User-Id", "8"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.comparisons[0].gap_comparison_comparison_kind")
                        .value("PREVIOUS_VS_CURRENT"))
                .andExpect(jsonPath("$.data.gaps[0].gap_cell_delta_value").value("25000"))
                .andExpect(jsonPath("$.data.gaps[0].gap_cell_delta_rate").value("0.025"))
                .andExpect(jsonPath("$.data.gaps[0].gap_cell_exceeds_threshold").value(true))
                .andExpect(jsonPath("$.data.policy.gap_policy_amount_threshold").value("20000"))
                .andExpect(jsonPath("$.data.policy.gap_policy_exception_rules.zero_baseline.rate").value("skip"))
                .andExpect(jsonPath("$.data.issues").isArray());
    }

    @Test
    void 없는_버전이면_NOT_FOUND() throws Exception {
        given(gapQueryService.gaps(999L)).willThrow(new BusinessException(ErrorCode.NOT_FOUND));

        mockMvc.perform(get("/api/v1/versions/999/gaps").header("X-User-Id", "8"))
                .andExpect(status().isNotFound());
    }

    @Test
    void 다른_조직_버전의_갭은_FORBIDDEN이고_조회하지_않는다() throws Exception {
        willThrow(new BusinessException(ErrorCode.FORBIDDEN)).given(versionAccessService).requireVersion(8L, 23L);

        mockMvc.perform(get("/api/v1/versions/23/gaps").header("X-User-Id", "8"))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.error.code").value("FORBIDDEN"));
        verifyNoInteractions(gapQueryService);
    }
}
