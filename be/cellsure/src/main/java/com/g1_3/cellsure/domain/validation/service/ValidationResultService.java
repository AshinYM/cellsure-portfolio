package com.g1_3.cellsure.domain.validation.service;

import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Clock;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.Function;
import java.util.stream.Collectors;
import java.util.stream.Stream;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

import com.g1_3.cellsure.domain.upload.dto.TemplateResponse;
import com.g1_3.cellsure.domain.upload.repository.ParseViewQueryRepository;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.domain.validation.dto.MetricResponse;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * API-QA-01 인식률과 평가 지표 조회(FR-M7-04~06, D-20·D-22). AI/Data가 ai-data/measure_results/ 아래 지표 유형 폴더에
 * 회차별 JSON을 추가하고, BE는 읽기 전용으로 데이터셋·지표별 측정 시각이 가장 늦은 기록을 반환한다. 평가 DB 테이블은 두지 않는다.
 * 응답은 공통 계약의 지표 6개만 내보내고, 그 밖의 지표 코드는 결과 파일의 진단 기록으로만 둔다.
 * 결과 파일에 template_id가 없으면 template_key로 등록된 양식의 ID를 채운다(합성 측정 파일은 template_key만 적는다).
 * 읽을 수 없는 파일은 화면 전체를 막지 않도록 로그를 남기고 건너뛴다.
 */
@Service
public class ValidationResultService {

    private static final Logger log = LoggerFactory.getLogger(ValidationResultService.class);
    private static final String JSON_SUFFIX = ".json";
    private static final String REFERENCE = "reference";
    /** API-QA-01 Metric.metric_name. MVP-1 5개 + MVP-2 gap_recall. */
    private static final Set<String> CONTRACT_METRICS = Set.of("recognition_rate", "read_accuracy",
            "negative_conversion_accuracy", "blank_to_zero_accuracy", "unit_conversion_accuracy", "gap_recall");
    /** 결과 파일의 measured_at은 날짜(YYYY-MM-DD)만 있을 수 있다. */
    private static final int DATE_ONLY_LENGTH = 10;

    private final UserQueryService userQueryService;
    private final ParseViewQueryRepository parseViewQueryRepository;
    private final Path resultsDir;
    private final JsonMapper jsonMapper;
    private final Clock clock;

    public ValidationResultService(UserQueryService userQueryService,
            ParseViewQueryRepository parseViewQueryRepository,
            @Value("${cellsure.validation.results-dir}") String resultsDir, JsonMapper jsonMapper, Clock clock) {
        this.userQueryService = userQueryService;
        this.parseViewQueryRepository = parseViewQueryRepository;
        this.resultsDir = Path.of(resultsDir);
        this.jsonMapper = jsonMapper;
        this.clock = clock;
    }

    public List<MetricResponse> list(long actorId, String datasetId) {
        userQueryService.requirePlanner(actorId);
        Map<String, Long> templateIds = parseViewQueryRepository.findTemplates().stream()
                .collect(Collectors.toMap(TemplateResponse::templateKey, TemplateResponse::templateId));
        Map<String, MetricResponse> latest = readAll(templateIds).stream()
                .filter(metric -> CONTRACT_METRICS.contains(metric.metricName()))
                .filter(metric -> datasetId == null || datasetId.equals(metric.datasetId()))
                .collect(Collectors.toMap(metric -> metric.datasetId() + "\u0000" + metric.metricName(),
                        Function.identity(), ValidationResultService::later));
        return latest.values().stream()
                .sorted(Comparator.comparing(MetricResponse::datasetId).thenComparing(MetricResponse::metricName))
                .toList();
    }

    /**
     * 참고값(reference)은 실측과 구분해야 하므로 다른 기록이 있으면 그 기록을 덮지 않는다(MVP 추천안).
     * 그 밖에는 측정 시각이 늦은 기록을, 같으면 파일 이름 순서상 뒤(나중에 추가된 회차) 기록을 쓴다.
     */
    private static MetricResponse later(MetricResponse earlierFile, MetricResponse laterFile) {
        boolean earlierReference = REFERENCE.equals(earlierFile.status());
        boolean laterReference = REFERENCE.equals(laterFile.status());
        if (earlierReference != laterReference) {
            return laterReference ? earlierFile : laterFile;
        }
        return laterFile.measuredAt().isBefore(earlierFile.measuredAt()) ? earlierFile : laterFile;
    }

    private List<MetricResponse> readAll(Map<String, Long> templateIds) {
        if (!Files.isDirectory(resultsDir)) {
            log.warn("검증 결과 폴더가 없어 빈 목록을 반환: dir={}", resultsDir.toAbsolutePath());
            return List.of();
        }
        try (Stream<Path> files = Files.walk(resultsDir)) {
            return files.filter(file -> file.getFileName().toString().endsWith(JSON_SUFFIX)).sorted()
                    .flatMap(file -> read(file, templateIds).stream()).toList();
        } catch (IOException e) {
            throw new UncheckedIOException("검증 결과 폴더를 읽지 못했습니다: " + resultsDir, e);
        }
    }

    private List<MetricResponse> read(Path file, Map<String, Long> templateIds) {
        try {
            JsonNode metrics = jsonMapper.readTree(file).path("metrics");
            return metrics.valueStream().map(node -> toMetric(node, templateIds)).toList();
        } catch (RuntimeException e) {
            log.error("검증 결과 파일을 읽지 못해 건너뜀: file={}, 원인={}", file, e.getMessage());
            return List.of();
        }
    }

    private MetricResponse toMetric(JsonNode node, Map<String, Long> templateIds) {
        return new MetricResponse(required(node, "dataset_id"), text(node, "mlflow_run_id"),
                required(node, "metric_name"), templateId(node, templateIds), id(node, "document_version_id"),
                integer(node, "numerator"), integer(node, "denominator"), text(node, "ratio"),
                measuredAt(required(node, "measured_at")), required(node, "status"), text(node, "note"));
    }

    private static Long templateId(JsonNode node, Map<String, Long> templateIds) {
        Long templateId = id(node, "template_id");
        String templateKey = text(node, "template_key");
        return templateId != null || templateKey == null ? templateId : templateIds.get(templateKey);
    }

    private OffsetDateTime measuredAt(String value) {
        if (value.length() == DATE_ONLY_LENGTH) {
            return LocalDate.parse(value).atStartOfDay(clock.getZone()).toOffsetDateTime();
        }
        return OffsetDateTime.parse(value);
    }

    private static String required(JsonNode node, String field) {
        String value = text(node, field);
        if (value == null) {
            throw new IllegalArgumentException(field + " 값이 없습니다.");
        }
        return value;
    }

    /** 빈 문자열은 값이 없는 것으로 본다(결과 파일의 note는 설명이 없으면 ""). */
    private static String text(JsonNode node, String field) {
        JsonNode value = node.path(field);
        if (value.isMissingNode() || value.isNull() || value.asString().isEmpty()) {
            return null;
        }
        return value.asString();
    }

    private static Long id(JsonNode node, String field) {
        String value = text(node, field);
        return value == null ? null : Long.valueOf(value);
    }

    private static Integer integer(JsonNode node, String field) {
        String value = text(node, field);
        return value == null ? null : Integer.valueOf(value);
    }
}
