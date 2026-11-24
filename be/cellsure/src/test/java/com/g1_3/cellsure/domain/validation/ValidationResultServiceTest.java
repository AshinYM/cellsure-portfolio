package com.g1_3.cellsure.domain.validation;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.assertj.core.api.Assertions.tuple;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.mock;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Clock;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.time.ZoneId;
import java.util.List;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import com.g1_3.cellsure.domain.upload.dto.TemplateResponse;
import com.g1_3.cellsure.domain.upload.repository.ParseViewQueryRepository;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.domain.validation.dto.MetricResponse;
import com.g1_3.cellsure.domain.validation.service.ValidationResultService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

import tools.jackson.databind.json.JsonMapper;

class ValidationResultServiceTest {

    static final long PLANNER = 1L;
    static final Clock SEOUL = Clock.fixed(Instant.parse("2026-11-23T00:00:00Z"), ZoneId.of("Asia/Seoul"));

    @TempDir
    Path dir;

    UserQueryService userQueryService = mock(UserQueryService.class);

    ParseViewQueryRepository parseViewQueryRepository = mock(ParseViewQueryRepository.class);

    ValidationResultService service;

    @BeforeEach
    void setUp() {
        service = new ValidationResultService(userQueryService, parseViewQueryRepository, dir.toString(),
                JsonMapper.builder().build(), SEOUL);
    }

    @Test
    void 데이터셋_지표별로_측정_시각이_가장_늦은_기록을_상태와_함께_반환한다() throws IOException {
        write("read_conversion/20261118_1차_S02.json", metric("S02", "read_accuracy", "2026-11-18", "measured",
                "90", "100", "\"0.900000\"", "\"\""));
        write("read_conversion/20261120_2차_S02.json", metric("S02", "read_accuracy", "2026-11-20T10:00:00+09:00",
                "measured", "99", "100", "\"0.990000\"", "\"재측정\""));
        write("gap/20261118_1차_S02.json", metric("S02", "negative_conversion_accuracy", "2026-11-18", "no_case", "null", "null",
                "null", "\"해당 사례 없음\""));

        List<MetricResponse> result = service.list(PLANNER, null);

        assertThat(result).extracting(MetricResponse::metricName).containsExactly("negative_conversion_accuracy", "read_accuracy");
        MetricResponse read = result.get(1);
        assertThat(read.ratio()).isEqualTo("0.990000");
        assertThat(read.numerator()).isEqualTo(99);
        assertThat(read.note()).isEqualTo("재측정");
        MetricResponse gap = result.get(0);
        assertThat(gap.status()).isEqualTo("no_case");
        assertThat(gap.ratio()).isNull();
        assertThat(gap.numerator()).isNull();
    }

    @Test
    void 참고값은_실측_기록이_있으면_더_늦어도_실측을_덮지_않는다() throws IOException {
        write("gap/20261118_1차_S02.json", metric("S02", "negative_conversion_accuracy", "2026-11-18", "measured", "85", "184",
                "\"0.461957\"", "\"\""));
        write("gap/20261119_참고예상치_S02.json", metric("S02", "negative_conversion_accuracy", "2026-11-19", "reference", "184",
                "184", "\"1.000000\"", "\"예상치\""));

        MetricResponse only = service.list(PLANNER, null).getFirst();

        assertThat(only.status()).isEqualTo("measured");
        assertThat(only.ratio()).isEqualTo("0.461957");
    }

    @Test
    void 참고값만_있으면_참고값을_반환한다() throws IOException {
        write("gap/a.json", metric("S02", "negative_conversion_accuracy", "2026-11-18", "reference", "1", "1", "\"1.000000\"",
                "\"예상치\""));

        assertThat(service.list(PLANNER, null)).extracting(MetricResponse::status).containsExactly("reference");
    }

    @Test
    void 날짜만_있는_측정_시각은_서버_시간대의_그날_0시로_본다() throws IOException {
        write("gap/a.json", metric("S02", "negative_conversion_accuracy", "2026-11-18", "measured", "1", "1", "\"1.000000\"", "\"\""));

        MetricResponse only = service.list(PLANNER, null).getFirst();

        assertThat(only.measuredAt()).isEqualTo(OffsetDateTime.parse("2026-11-18T00:00:00+09:00"));
    }

    @Test
    void 빈_설명은_null로_내보낸다() throws IOException {
        write("gap/a.json", metric("S02", "negative_conversion_accuracy", "2026-11-18", "measured", "1", "1", "\"1.000000\"", "\"\""));

        assertThat(service.list(PLANNER, null).getFirst().note()).isNull();
    }

    @Test
    void 데이터셋을_지정하면_그_데이터셋만_반환한다() throws IOException {
        write("gap/a.json", metric("S02", "negative_conversion_accuracy", "2026-11-18", "measured", "1", "1", "\"1.000000\"", "\"\""));
        write("gap/b.json", metric("E01", "negative_conversion_accuracy", "2026-11-18", "measured", "1", "2", "\"0.500000\"", "\"\""));

        assertThat(service.list(PLANNER, "E01")).extracting(MetricResponse::datasetId).containsExactly("E01");
    }

    @Test
    void 양식과_버전_ID가_있으면_그대로_두고_목록에_없는_필드는_버린다() throws IOException {
        write("gap/a.json", """
                {"run": {}, "metrics": [{"dataset_id": "S02", "mlflow_run_id": null, "metric_name": "negative_conversion_accuracy",
                  "template_id": "7", "template_key": "ATTACHMENT_1", "document_version_id": 31,
                  "numerator": 1, "denominator": 1, "ratio": "1.000000", "measured_at": "2026-11-18",
                  "status": "measured", "note": null}]}
                """);

        MetricResponse only = service.list(PLANNER, null).getFirst();

        assertThat(only.templateId()).isEqualTo(7L);
        assertThat(only.documentVersionId()).isEqualTo(31L);
    }

    @Test
    void 화면에_보일_지표_4개만_반환하고_나머지_검증_지표는_내보내지_않는다() throws IOException {
        write("read_conversion/a.json", metric("S02", "unit_conversion_accuracy", "2026-11-18", "measured", "1",
                "1", "\"1.000000\"", "\"\""));
        write("read_conversion/b.json", metric("S02", "blank_to_zero_accuracy", "2026-11-18", "measured", "1",
                "1", "\"1.000000\"", "\"\""));
        write("gap/c.json", metric("S02", "gap_recall", "2026-11-18", "measured", "1", "1", "\"1.000000\"",
                "\"\""));
        write("error_detection/d.json", metric("E01", "file_block_applied", "2026-11-18", "measured", "0", "1",
                "\"0.000000\"", "\"\""));

        assertThat(service.list(PLANNER, null)).extracting(MetricResponse::metricName)
                .containsExactly("unit_conversion_accuracy");
    }

    @Test
    void 양식_ID가_없으면_양식_키로_등록된_양식의_ID를_채운다() throws IOException {
        given(parseViewQueryRepository.findTemplates()).willReturn(List.of(template(3L, "ATTACHMENT_1")));
        write("gap/a.json", withTemplateKey("ATTACHMENT_1"));
        write("gap/b.json", withTemplateKey("ATTACHMENT_9").replace("\"S02\"", "\"E01\""));

        List<MetricResponse> result = service.list(PLANNER, null);

        assertThat(result).extracting(MetricResponse::datasetId, MetricResponse::templateId)
                .containsExactly(tuple("E01", null),
                        tuple("S02", 3L));
    }

    @Test
    void 결과_폴더가_없으면_빈_목록이다() {
        ValidationResultService missing = new ValidationResultService(userQueryService, parseViewQueryRepository,
                dir.resolve("none").toString(), JsonMapper.builder().build(), SEOUL);

        assertThat(missing.list(PLANNER, null)).isEmpty();
    }

    @Test
    void JSON이_아닌_파일과_읽을_수_없는_파일은_건너뛴다() throws IOException {
        write("README.md", "# 측정 결과");
        write("gap/broken.json", "{not json");
        write("gap/a.json", metric("S02", "negative_conversion_accuracy", "2026-11-18", "measured", "1", "1", "\"1.000000\"", "\"\""));

        assertThat(service.list(PLANNER, null)).hasSize(1);
    }

    @Test
    void 경영기획이_아니면_거부한다() {
        given(userQueryService.requirePlanner(9L)).willThrow(new BusinessException(ErrorCode.FORBIDDEN));

        assertThatThrownBy(() -> service.list(9L, null)).isInstanceOf(BusinessException.class);
    }

    private static TemplateResponse template(long id, String key) {
        return new TemplateResponse(id, key, key, "TEAM", true, "FULL_REVIEW", null, 1);
    }

    private static String withTemplateKey(String templateKey) {
        return """
                {"run": {}, "metrics": [{"dataset_id": "S02", "mlflow_run_id": null, "metric_name": "negative_conversion_accuracy",
                  "template_id": null, "template_key": "%s", "document_version_id": null,
                  "numerator": 1, "denominator": 1, "ratio": "1.000000", "measured_at": "2026-11-18",
                  "status": "measured", "note": ""}]}
                """.formatted(templateKey);
    }

    private void write(String relative, String content) throws IOException {
        Path file = dir.resolve(relative);
        Files.createDirectories(file.getParent());
        Files.writeString(file, content, StandardCharsets.UTF_8);
    }

    private static String metric(String dataset, String name, String measuredAt, String status, String numerator,
            String denominator, String ratio, String note) {
        return """
                {"run": {"dataset_id": "%1$s"}, "metrics": [{"dataset_id": "%1$s", "mlflow_run_id": null,
                  "metric_name": "%2$s", "template_id": null, "document_version_id": null,
                  "numerator": %5$s, "denominator": %6$s, "ratio": %7$s, "measured_at": "%3$s",
                  "status": "%4$s", "note": %8$s}]}
                """.formatted(dataset, name, measuredAt, status, numerator, denominator, ratio, note);
    }
}
