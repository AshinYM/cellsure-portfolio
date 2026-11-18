package com.g1_3.cellsure.global;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.boot.test.system.OutputCaptureExtension;
import org.springframework.mock.web.MockFilterChain;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.mock.web.MockHttpServletResponse;

import com.g1_3.cellsure.global.config.RequestLogFilter;

@ExtendWith(OutputCaptureExtension.class)
class RequestLogFilterTest {

    private final RequestLogFilter filter = new RequestLogFilter();

    @Test
    void API_요청은_성공해도_메서드_경로_상태를_남긴다(CapturedOutput output) throws Exception {
        MockHttpServletRequest request = new MockHttpServletRequest("GET", "/api/v1/ledgers");
        request.setQueryString("template_id=1");
        MockHttpServletResponse response = new MockHttpServletResponse();

        filter.doFilter(request, response, new MockFilterChain());

        assertThat(output).contains("요청: GET /api/v1/ledgers -> 200 (").doesNotContain("template_id");
    }

    @Test
    void 앞에서_막힌_요청도_그_상태로_남긴다(CapturedOutput output) throws Exception {
        MockHttpServletRequest request = new MockHttpServletRequest("POST", "/api/v1/versions/1/approvals");
        MockHttpServletResponse response = new MockHttpServletResponse();

        filter.doFilter(request, response, (req, res) -> ((MockHttpServletResponse) res).setStatus(403));

        assertThat(output).contains("요청: POST /api/v1/versions/1/approvals -> 403 (");
    }

    @Test
    void API가_아닌_경로는_남기지_않는다(CapturedOutput output) throws Exception {
        filter.doFilter(new MockHttpServletRequest("GET", "/favicon.ico"), new MockHttpServletResponse(),
                new MockFilterChain());

        assertThat(output).doesNotContain("요청:");
    }
}
