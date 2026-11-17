package com.g1_3.cellsure.domain.parse;

import static org.assertj.core.api.Assertions.assertThat;

import java.io.IOException;
import java.io.InputStream;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.text.Normalizer;
import java.util.List;
import java.util.Map;
import java.util.stream.Collectors;
import java.util.stream.Stream;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.parse.service.WorkbookLoadService;
import com.g1_3.cellsure.domain.parse.service.WorkbookLoadService.LoadResult;

/**
 * CELL-91·129: AI/Data 첨부2 합성 샘플(CELL-80, 자회사 없음·2개)이 원본 양식 그대로 읽히는지 정합 조건으로 확인한다.
 * - 경고 없이 전부 인식, 법인 블록 4개(연결·별도·자회사1·2)
 * - 총액 기준 6줄의 모든 월·값 유형에서 연결 = 별도 + 자회사1 + 자회사2(파싱 가이드 6절 조건 2)
 * - 상세PL 매출·영업비용·영업이익 월별 값 = 연결PL 별도 블록(조건 1)
 * - 2027 계획 연결 매출액 12개월 합 = 1,620억원(자회사 2개) / 1,370억원(자회사 없음, = 별도)
 * 샘플은 현업 양식 사본이라 저장소에 없다. CELLSURE_ATTACHMENT2_SAMPLE_DIR(샘플 xlsx 폴더)이 있을 때만 돈다.
 */
@EnabledIfEnvironmentVariable(named = "CELLSURE_ATTACHMENT2_SAMPLE_DIR", matches = ".+")
@SpringBootTest
@Transactional
class Attachment2SampleLoadTest {

    static final List<String> GROSS_LINES = List.of("매출액", "영업비용", "영업이익", "EBITDA", "영업외손익", "세전이익");
    /** 상세PL 줄 → 같은 값이어야 하는 연결PL 별도 블록 줄(파싱 가이드 6절 조건 1) */
    static final Map<String, String> SAME_LINES = Map.of("매출(A)", "매출액", "영업비용(B)", "영업비용", "영업이익(A-B)", "영업이익");
    /** 1억원 = 100,000천원 */
    static final BigDecimal HUNDRED_MILLION = new BigDecimal("100000");

    final Path sampleDir = Path.of(System.getenv("CELLSURE_ATTACHMENT2_SAMPLE_DIR"));

    @Autowired
    JdbcTemplate jdbc;

    @Autowired
    WorkbookLoadService loadService;

    @Test
    void 합성_첨부2는_경고_없이_읽히고_연결은_별도와_자회사의_합이다() throws IOException {
        long revision = insertTemplateRevision();
        assertLoaded(load("자회사2개", revision), "1620");
        assertLoaded(load("자회사없음", revision), "1370");
    }

    private void assertLoaded(LoadResult result, String consolidatedSales2027Plan) {
        assertThat(result.warnings()).isEmpty();
        assertThat(result.recognizedCellCount()).isEqualTo(result.candidateCellCount()).isGreaterThan(1000);
        Map<String, BigDecimal> amounts = amounts(result, "1.연결PL");
        assertThat(amounts.keySet().stream().map(key -> key.split("\\|")[0]).distinct().sorted())
                .containsExactly("별도", "연결", "자회사1", "자회사2");

        List<String> mismatches = amounts.entrySet().stream()
                .filter(e -> e.getKey().startsWith("연결|") && GROSS_LINES.contains(e.getKey().split("\\|")[1]))
                .filter(e -> {
                    String rest = e.getKey().substring("연결".length());
                    BigDecimal parts = Stream.of("별도", "자회사1", "자회사2")
                            .map(entity -> amounts.getOrDefault(entity + rest, BigDecimal.ZERO))
                            .reduce(BigDecimal.ZERO, BigDecimal::add);
                    return parts.compareTo(e.getValue()) != 0;
                })
                .map(Map.Entry::getKey).toList();
        assertThat(mismatches).isEmpty();

        BigDecimal sales2027Plan = amounts.entrySet().stream()
                .filter(e -> e.getKey().startsWith("연결|매출액|2027-") && e.getKey().endsWith("|PLAN"))
                .map(Map.Entry::getValue).reduce(BigDecimal.ZERO, BigDecimal::add);
        assertThat(sales2027Plan).isEqualByComparingTo(new BigDecimal(consolidatedSales2027Plan).multiply(HUNDRED_MILLION));

        // 정합 조건 1: 상세PL(별도) 주요 줄의 월별 계획 = 연결PL 별도 블록. 실적·추정은 2026 10~12월 성격 표기가 시트마다
        // 달라(가이드 함정 3) 계획만 대조한다.
        Map<String, BigDecimal> detail = amounts(result, "2.상세PL");
        List<String> crossMismatches = detail.entrySet().stream()
                .filter(e -> SAME_LINES.containsKey(e.getKey().split("\\|")[1]) && e.getKey().endsWith("|PLAN"))
                .filter(e -> {
                    String[] key = e.getKey().split("\\|");
                    BigDecimal separate = amounts.get("별도|" + SAME_LINES.get(key[1]) + "|" + key[2] + "|" + key[3]);
                    return separate == null || separate.compareTo(e.getValue()) != 0;
                })
                .map(Map.Entry::getKey).toList();
        assertThat(detail.keySet()).anyMatch(key -> key.startsWith("별도|매출(A)|"));
        assertThat(crossMismatches).isEmpty();
    }

    /** 시트의 금액 칸. 키는 구역|계정 경로|월|값 유형이다(상세PL은 "기타1"처럼 같은 라벨이 여러 부모 아래 있다). */
    private Map<String, BigDecimal> amounts(LoadResult result, String sheet) {
        return jdbc.queryForList("""
                select r.data_row_dimensions ->> 'section' as section, r.data_row_dimensions ->> 'path' as line,
                       c.cell_value_period_start as month, c.cell_value_value_type as type,
                       c.cell_value_normalized_value as amount
                from cell_values c
                join data_rows r on r.data_row_id = c.data_row_id
                join version_sheets s on s.version_sheet_id = r.version_sheet_id
                where c.parse_run_id = ? and s.version_sheet_sheet_name = ? and c.cell_value_value_kind = 'AMOUNT'
                """, result.parseRunId(), sheet).stream()
                .collect(Collectors.toMap(row -> row.get("section") + "|" + row.get("line") + "|" + row.get("month")
                        + "|" + row.get("type"), row -> (BigDecimal) row.get("amount")));
    }

    private LoadResult load(String fileNamePart, long revision) throws IOException {
        Path file;
        try (Stream<Path> files = Files.list(sampleDir)) {
            // macOS 파일 이름은 한글이 자모로 나뉜(NFD) 채 올 수 있다.
            file = files.filter(path -> {
                String name = Normalizer.normalize(path.getFileName().toString(), Normalizer.Form.NFC);
                return name.contains("첨부2") && name.contains(fileNamePart);
            }).findFirst().orElseThrow(() -> new IllegalStateException("샘플이 없습니다: " + fileNamePart));
        }
        long ledger = jdbc.queryForObject("""
                insert into ledgers (organization_id, template_id, ledger_planning_year, ledger_name)
                select ?, template_id, 2099, ? from template_revisions where template_revision_id = ?
                returning ledger_id
                """, Long.class, organization(fileNamePart), fileNamePart, revision);
        long user = jdbc.queryForObject("select created_by_app_user_id from template_revisions where template_revision_id = ?",
                Long.class, revision);
        long fileAsset = jdbc.queryForObject("""
                insert into file_assets (file_asset_storage_key, file_asset_original_name, file_asset_file_format,
                    file_asset_sha256, file_asset_size_bytes, file_asset_data_origin, app_user_id)
                values (?, 'a2.xlsx', 'XLSX', 'sha', 1, 'SYNTHETIC', ?) returning file_asset_id
                """, Long.class, "it/a2-sample-" + fileNamePart, user);
        long version = jdbc.queryForObject("""
                insert into document_versions (ledger_id, file_asset_id, document_version_version_no,
                    document_version_upload_comment, app_user_id)
                values (?, ?, 1, '', ?) returning document_version_id
                """, Long.class, ledger, fileAsset, user);
        try (InputStream in = Files.newInputStream(file)) {
            return loadService.load(version, revision, in);
        }
    }

    private long organization(String name) {
        return jdbc.queryForObject("""
                insert into organizations (organization_key, organization_kind, organization_name)
                values (?, 'COMPANY', ?) returning organization_id
                """, Long.class, "IT-A2-" + name, name);
    }

    private long insertTemplateRevision() throws IOException {
        long template = jdbc.queryForObject("""
                insert into templates (template_key, template_name, template_subject_kind, template_workflow_scope)
                values ('IT-SAMPLE-ATTACHMENT-2', '첨부2', 'COMPANY', 'PARSE_ONLY') returning template_id
                """, Long.class);
        long user = jdbc.queryForObject("""
                insert into app_users (app_user_oauth_subject, app_user_email, app_user_display_name, app_user_role)
                values ('sub-a2-template', 'a2-template@example.com', 'template', 'PLANNER') returning app_user_id
                """, Long.class);
        String rules;
        try (InputStream in = getClass().getClassLoader().getResourceAsStream("template-layouts/attachment2.json")) {
            rules = new String(in.readAllBytes(), StandardCharsets.UTF_8);
        }
        return jdbc.queryForObject("""
                insert into template_revisions (template_id, template_revision_revision_no, template_revision_mapping_rules,
                    template_revision_status, template_revision_gap_error_rules, created_by_app_user_id)
                values (?, 1, cast(? as jsonb), 'DRAFT', '{}'::jsonb, ?) returning template_revision_id
                """, Long.class, template, rules, user);
    }
}
