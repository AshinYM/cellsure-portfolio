package com.g1_3.cellsure.domain.aggregate;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.assertj.core.api.Assertions.tuple;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.time.LocalDate;
import java.time.YearMonth;
import java.util.List;

import org.apache.poi.ss.usermodel.Sheet;
import org.apache.poi.ss.util.CellReference;
import org.apache.poi.xssf.usermodel.XSSFWorkbook;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.aggregate.dto.AdjustmentRequest;
import com.g1_3.cellsure.domain.aggregate.dto.AdjustmentResponse;
import com.g1_3.cellsure.domain.aggregate.dto.AggregateResponse;
import com.g1_3.cellsure.domain.aggregate.dto.AggregateValueResponse;
import com.g1_3.cellsure.domain.aggregate.dto.UsedVersionResponse;
import com.g1_3.cellsure.domain.aggregate.dto.ConsolidatedResponse;
import com.g1_3.cellsure.domain.aggregate.dto.ConsolidatedValueResponse;
import com.g1_3.cellsure.domain.aggregate.dto.OrganizationValueResponse;
import com.g1_3.cellsure.domain.aggregate.dto.ScenarioDifferenceResponse;
import com.g1_3.cellsure.domain.aggregate.dto.ScenarioRequest;
import com.g1_3.cellsure.domain.aggregate.dto.ScenarioViewResponse;
import com.g1_3.cellsure.domain.aggregate.service.AdjustmentService;
import com.g1_3.cellsure.domain.aggregate.service.AggregateService;
import com.g1_3.cellsure.domain.aggregate.service.ConsolidatedService;
import com.g1_3.cellsure.domain.aggregate.service.ScenarioService;
import com.g1_3.cellsure.domain.parse.model.ParseWarningCode;
import com.g1_3.cellsure.domain.parse.service.WorkbookLoadService;
import com.g1_3.cellsure.domain.parse.service.WorkbookLoadService.LoadResult;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * CELL-93 완료 조건: 승인된 조직만 반영된 합계(FR-M4-01, FR-M3-23).
 * CELL-94 완료 조건: Contingency 개정이 집계에 반영되고, 시점이 다른 시나리오 2개를 저장해 비교·재현한다(FR-M4-02·03·04).
 * CELL-129 완료 조건: 별도 합계에 첨부2 값이 더해지고 내부거래 소거 전으로 나온다(FR-M4-07).
 * 개발 시드와 섞이지 않게 계획 연도를 2099로 둔다. 실제 DB에 넣고 롤백한다.
 */
@SpringBootTest
@Transactional
class AggregateIntegrationTest {

    static final int YEAR = 2099;
    static final String ACCOUNT = "OPEX|B100";
    static final LocalDate MAY = LocalDate.of(YEAR, 5, 1);

    @Autowired
    JdbcTemplate jdbc;

    @Autowired
    AggregateService aggregateService;

    @Autowired
    AdjustmentService adjustmentService;

    @Autowired
    ScenarioService scenarioService;

    @Autowired
    ConsolidatedService consolidatedService;

    @Autowired
    WorkbookLoadService workbookLoadService;

    static final String SALES_SHEET = "매출_세부_IFRS15後";
    static final String OPEX_SHEET = "OpEx_세부_IFRS15後";

    long planner;
    long member;
    long cycle;
    long fullReview;
    long parseOnly;
    int nextKey;

    @BeforeEach
    void setUp() {
        planner = user("PLANNER");
        member = user("ORG_MEMBER");
        long policy = jdbc.queryForObject("""
                insert into gap_policies (gap_policy_revision_no, gap_policy_threshold_operator,
                    gap_policy_exception_rules, gap_policy_ping_rules, app_user_id)
                select coalesce(max(gap_policy_revision_no), 0) + 1, 'OR', '{}'::jsonb, '{}'::jsonb, ?
                from gap_policies returning gap_policy_id
                """, Long.class, planner);
        cycle = jdbc.queryForObject("""
                insert into collection_cycles (collection_cycle_planning_year, collection_cycle_collection_month,
                    gap_policy_id, collection_cycle_status)
                values (?, ?, ?, 'OPEN') returning collection_cycle_id
                """, Long.class, YEAR, LocalDate.of(YEAR, 9, 1), policy);
        fullReview = template("FULL_REVIEW");
        parseOnly = template("PARSE_ONLY");
    }

    @Test
    void 승인된_조직만_합산하고_미승인_새_제출과_다른_연도_첨부2_3은_넣지_않는다() {
        // 조직 가: 승인본(계획 100, 추정 140) 뒤에 새로 올린 미승인본(추정 999)
        long a = ledger(fullReview, YEAR);
        approve(a, cells(a, 100, 140));
        cells(a, 0, 999);
        // 조직 나: 승인본(계획 50, 추정 60)
        long b = ledger(fullReview, YEAR);
        approve(b, cells(b, 50, 60));
        // 조직 다: 승인본 없음(D-11). 목록에는 있고 합계에는 없다
        long c = ledger(fullReview, YEAR);
        cells(c, 7, 7);
        // 다른 연도·첨부2·3 원장은 승인돼도 넣지 않는다
        long lastYear = ledger(fullReview, YEAR - 1);
        approve(lastYear, cells(lastYear, 1000, 1000));
        long attachment2 = ledger(parseOnly, YEAR);
        approve(attachment2, cells(attachment2, 1000, 1000));

        AggregateResponse result = aggregateService.aggregate(planner, cycle, null, null);

        assertThat(result.usedVersions()).extracting(u -> u.ledger().ledgerId(),
                u -> u.reviewEvent() == null ? null : u.reviewEvent().reviewEventAction().name(),
                u -> u.version() == null ? null : u.version().documentVersionVersionNo())
                .containsExactly(tuple(a, "APPROVE", 1), tuple(b, "APPROVE", 1), tuple(c, null, null));
        assertThat(result.values()).extracting(AggregateValueResponse::periodMonth, AggregateValueResponse::accountKey,
                AggregateValueResponse::valueType, v -> v.approvedAmount().toPlainString(),
                AggregateValueResponse::adjustmentAmount, v -> v.totalAmount().toPlainString())
                .containsExactly(
                        tuple("2099-05", ACCOUNT, "ESTIMATE", "200", null, "200"),
                        tuple("2099-05", ACCOUNT, "PLAN", "150", null, "150"));
        assertThat(result.adjustmentSet()).isNull();
        // UI-13 조직별 금액: 승인 원장만 원장별로 나오고, 원장별 합은 values 합과 같다
        assertThat(result.organizationValues()).extracting(OrganizationValueResponse::ledgerId,
                OrganizationValueResponse::periodMonth, OrganizationValueResponse::accountKey,
                OrganizationValueResponse::valueType, v -> plain(v.approvedAmount()))
                .containsExactly(
                        tuple(a, "2099-05", ACCOUNT, "ESTIMATE", "140"),
                        tuple(a, "2099-05", ACCOUNT, "PLAN", "100"),
                        tuple(b, "2099-05", ACCOUNT, "ESTIMATE", "60"),
                        tuple(b, "2099-05", ACCOUNT, "PLAN", "50"));
    }

    @Test
    void 계정과_월로_거를_수_있다() {
        long a = ledger(fullReview, YEAR);
        approve(a, cells(a, 100, 140));

        assertThat(aggregateService.aggregate(planner, cycle, ACCOUNT, YearMonth.from(MAY)).values()).hasSize(2);
        assertThat(aggregateService.aggregate(planner, cycle, "OPEX|B999", null).values()).isEmpty();
        assertThat(aggregateService.aggregate(planner, cycle, null, YearMonth.of(YEAR, 6)).values()).isEmpty();
        assertThat(aggregateService.aggregate(planner, cycle, ACCOUNT, YearMonth.from(MAY)).organizationValues())
                .hasSize(2);
        assertThat(aggregateService.aggregate(planner, cycle, "OPEX|B999", null).organizationValues()).isEmpty();
        assertThat(aggregateService.aggregate(planner, cycle, null, YearMonth.of(YEAR, 6)).organizationValues())
                .isEmpty();
    }

    @Test
    void 경영기획만_볼_수_있고_없는_회차는_NOT_FOUND다() {
        assertRejected(() -> aggregateService.aggregate(member, cycle, null, null), ErrorCode.FORBIDDEN);
        assertRejected(() -> aggregateService.aggregate(planner, -1L, null, null), ErrorCode.NOT_FOUND);
    }

    @Test
    void Contingency는_저장마다_새_개정이_되고_최신_개정만_별도_줄로_집계에_더한다() {
        long a = ledger(fullReview, YEAR);
        approve(a, cells(a, 100, 140));

        AdjustmentResponse first = adjustmentService.save(planner, cycle, adjust("2099-05", "30", "환율 대비"));
        AdjustmentResponse second = adjustmentService.save(planner, cycle,
                new AdjustmentRequest(List.of(item("2099-05", "-10.5", "축소"), item("2099-06", "0", "유지"))));

        assertThat(List.of(first.set().adjustmentSetRevisionNo(), second.set().adjustmentSetRevisionNo()))
                .containsExactly(1, 2);
        assertThat(adjustmentService.history(planner, cycle)).extracting(h -> h.set().adjustmentSetRevisionNo(),
                h -> h.items().size()).containsExactly(tuple(1, 1), tuple(2, 2));
        AggregateResponse result = aggregateService.aggregate(planner, cycle, null, null);
        assertThat(result.adjustmentSet().adjustmentSetId()).isEqualTo(second.set().adjustmentSetId());
        assertThat(result.values()).extracting(AggregateValueResponse::periodMonth, AggregateValueResponse::accountKey,
                AggregateValueResponse::valueType, v -> plain(v.approvedAmount()), v -> plain(v.adjustmentAmount()),
                v -> plain(v.totalAmount()))
                .containsExactly(
                        tuple("2099-05", ACCOUNT, "ESTIMATE", "140", null, "140"),
                        tuple("2099-05", ACCOUNT, "PLAN", "100", null, "100"),
                        tuple("2099-05", null, null, null, "-10.5", "-10.5"),
                        tuple("2099-06", null, null, null, "0", "0"));
        // 조직별 금액에는 Contingency를 넣지 않는다
        assertThat(result.organizationValues()).extracting(v -> plain(v.approvedAmount()))
                .containsExactly("140", "100");
        // 계정으로 거르면 전사 총액인 Contingency 줄은 빠진다
        assertThat(aggregateService.aggregate(planner, cycle, ACCOUNT, null).values()).hasSize(2);
        assertThat(aggregateService.aggregate(planner, cycle, null, YearMonth.of(YEAR, 6)).values()).hasSize(1);
    }

    @Test
    void Contingency는_경영기획만_넣고_형식이_틀리면_거부한다() {
        assertRejected(() -> adjustmentService.save(member, cycle, adjust("2099-05", "1", "r")), ErrorCode.FORBIDDEN);
        assertRejected(() -> adjustmentService.save(planner, -1L, adjust("2099-05", "1", "r")), ErrorCode.NOT_FOUND);
        assertRejected(() -> adjustmentService.save(planner, cycle, adjust("2099-5", "1", "r")),
                ErrorCode.INVALID_REQUEST);
        assertRejected(() -> adjustmentService.save(planner, cycle, adjust("2099-05", "1e3", "r")),
                ErrorCode.INVALID_REQUEST);
        assertRejected(() -> adjustmentService.save(planner, cycle, adjust("2099-05", "1", " ")),
                ErrorCode.INVALID_REQUEST);
        assertRejected(() -> adjustmentService.save(planner, cycle,
                new AdjustmentRequest(List.of(item("2099-05", "1", "r"), item("2099-05", "2", "r")))),
                ErrorCode.INVALID_REQUEST);
        assertThat(adjustmentService.history(planner, cycle)).isEmpty();
    }

    @Test
    void 시점이_다른_시나리오_2개를_저장해_비교하고_이후_변경과_무관하게_재현한다() {
        long a = ledger(fullReview, YEAR);
        approve(a, cells(a, 100, 140));
        long b = ledger(fullReview, YEAR);
        adjustmentService.save(planner, cycle, adjust("2099-05", "30", "1차"));
        ScenarioViewResponse first = scenarioService.save(planner, new ScenarioRequest("1차", cycle, fullReview));

        approve(b, cells(b, 50, 60));
        adjustmentService.save(planner, cycle, adjust("2099-05", "-10", "2차"));
        ScenarioViewResponse second = scenarioService.save(planner, new ScenarioRequest("2차", cycle, fullReview));

        // 저장 뒤 승인 포인터와 Contingency가 또 바뀌어도 저장된 시나리오는 그대로다
        approve(a, cells(a, 0, 999));
        adjustmentService.save(planner, cycle, adjust("2099-05", "500", "3차"));

        ScenarioViewResponse replay = scenarioService.get(planner, first.scenario().scenarioId());
        assertThat(replay.versions()).extracting(v -> v.ledgerId()).containsExactly(a);
        assertThat(replay.adjustment().set().adjustmentSetRevisionNo()).isEqualTo(1);
        assertThat(replay.aggregate().values()).extracting(v -> plain(v.totalAmount()))
                .containsExactly("140", "100", "30");
        assertThat(replay.aggregate()).isEqualTo(first.aggregate());
        assertThat(second.versions()).extracting(v -> v.ledgerId()).containsExactly(a, b);
        assertThat(scenarioService.list(planner, cycle)).extracting(s -> s.scenarioName())
                .containsExactly("1차", "2차");

        ScenarioDifferenceResponse diff = scenarioService.compare(planner, first.scenario().scenarioId(),
                second.scenario().scenarioId());
        assertThat(diff.differences()).extracting(AggregateValueResponse::accountKey,
                AggregateValueResponse::valueType, v -> plain(v.approvedAmount()), v -> plain(v.adjustmentAmount()),
                v -> plain(v.totalAmount()))
                .containsExactly(
                        tuple(ACCOUNT, "ESTIMATE", "60", null, "60"),
                        tuple(ACCOUNT, "PLAN", "50", null, "50"),
                        tuple(null, null, null, "-40", "-40"));
    }

    @Test
    void 시나리오는_경영기획이_첨부1_양식으로만_저장한다() {
        assertRejected(() -> scenarioService.save(member, new ScenarioRequest("x", cycle, fullReview)),
                ErrorCode.FORBIDDEN);
        assertRejected(() -> scenarioService.save(planner, new ScenarioRequest("x", cycle, parseOnly)),
                ErrorCode.INVALID_REQUEST);
        assertRejected(() -> scenarioService.save(planner, new ScenarioRequest(" ", cycle, fullReview)),
                ErrorCode.INVALID_REQUEST);
        assertRejected(() -> scenarioService.get(planner, -1L), ErrorCode.NOT_FOUND);
        ScenarioViewResponse empty = scenarioService.save(planner, new ScenarioRequest("빈 회차", cycle, fullReview));
        assertThat(empty.scenario().adjustmentSetId()).isNull();
        assertThat(empty.adjustment()).isNull();
        assertThat(empty.aggregate().values()).isEmpty();
    }

    @Test
    void 연결_합산은_별도_승인분에_첨부2_최신_적재의_연결_블록을_단순_합산한다() {
        long a = ledger(fullReview, YEAR);
        approve(a, cells(a, SALES_SHEET, 100, 140));
        long b = ledger(fullReview, YEAR);
        approve(b, cells(b, OPEX_SHEET, 40, 60));
        long company = ledger(attachment2Template(), YEAR);
        loadAttachment2(company, attachment2(9, 0.5));
        // 같은 원장에 다시 올리면 최신 적재를 쓴다(매출액 5월 9 → 1억원)
        loadAttachment2(company, attachment2(1, 0.5));

        ConsolidatedResponse result = consolidatedService.consolidated(planner, cycle, null, null);

        assertThat(result.intercompanyEliminationApplied()).isFalse();
        assertThat(result.usedVersions()).extracting(u -> u.ledger().ledgerId()).containsExactly(a, b);
        assertThat(result.values()).extracting(ConsolidatedValueResponse::periodMonth,
                ConsolidatedValueResponse::accountKey, ConsolidatedValueResponse::valueType,
                v -> plain(v.separateAmount()), v -> plain(v.subsidiaryAmount()), v -> plain(v.consolidatedAmount()))
                .containsExactly(
                        tuple("2099-05", "매출액", "ESTIMATE", "140", null, "140"),
                        tuple("2099-05", "매출액", "PLAN", "100", "100000", "100100"),
                        tuple("2099-05", "영업비용", "ESTIMATE", "60", null, "60"),
                        tuple("2099-05", "영업비용", "PLAN", "40", "50000", "50040"),
                        tuple("2099-05", "영업이익", "ESTIMATE", "80", null, "80"),
                        tuple("2099-05", "영업이익", "PLAN", "60", "50000", "50060"),
                        tuple("2099-06", "매출액", "PLAN", null, "200000", "200000"),
                        tuple("2099-06", "영업비용", "PLAN", null, "100000", "100000"),
                        tuple("2099-06", "영업이익", "PLAN", null, "100000", "100000"));
        assertThat(consolidatedService.consolidated(planner, cycle, "매출액", YearMonth.of(YEAR, 6)).values())
                .extracting(v -> plain(v.consolidatedAmount())).containsExactly("200000");
        assertThat(consolidatedService.consolidated(planner, cycle, "영업이익", YearMonth.of(YEAR, 5)).values())
                .extracting(ConsolidatedValueResponse::accountKey, ConsolidatedValueResponse::valueType,
                        v -> plain(v.separateAmount()), v -> plain(v.subsidiaryAmount()),
                        v -> plain(v.consolidatedAmount()))
                .containsExactly(
                        tuple("영업이익", "ESTIMATE", "80", null, "80"),
                        tuple("영업이익", "PLAN", "60", "50000", "50060"));
        assertRejected(() -> consolidatedService.consolidated(member, cycle, null, null), ErrorCode.FORBIDDEN);
    }

    @Test
    void 첨부2는_머리글로_월_칸을_찾고_연간은_월_합계와_대조하며_글자_금액은_확인_필요로_적재한다() {
        long company = ledger(attachment2Template(), YEAR);

        LoadResult result = loadAttachment2(company, attachment2(1, 0.5));

        // 연결 매출액·영업비용·내부거래 매출 각 2칸(5·6월, 연간 제외) + 자회사1 매출액 글자 1칸(빈 6월 제외)
        assertThat(result.candidateCellCount()).isEqualTo(7);
        assertThat(result.recognizedCellCount()).isEqualTo(6);
        assertThat(result.warnings()).extracting(w -> w.code(), w -> w.cell()).containsExactly(
                tuple(ParseWarningCode.SUM_MISMATCH, "G10"),
                tuple(ParseWarningCode.VALUE_NOT_NUMERIC, "H12"),
                tuple(ParseWarningCode.SHEET_MISSING, null));
        assertThat(jdbc.queryForList("""
                select r.data_row_business_key from data_rows r where r.parse_run_id = ? order by r.data_row_source_row
                """, String.class, result.parseRunId())).containsExactly(
                "1.연결PL|연결|매출액", "1.연결PL|연결|영업비용", "1.연결PL|연결|매출", "1.연결PL|자회사1|매출액");

        // 양식 판별(FR-E1-02): 고른 양식의 시트가 하나도 없으면 다른 양식 파일로 보고 거부한다
        assertRejected(() -> loadAttachment2(company, emptyWorkbook()), ErrorCode.UNREADABLE_FILE);
    }

    private long attachment2Template() {
        return jdbc.queryForObject("""
                insert into templates (template_key, template_name, template_subject_kind, template_workflow_scope)
                values ('ATTACHMENT_2', '첨부2', 'COMPANY', 'PARSE_ONLY')
                on conflict (template_key) do update set template_name = templates.template_name
                returning template_id
                """, Long.class);
    }

    /** 첨부2 설정으로 새 버전을 만들고 업로드와 같은 적재를 돌린다. */
    private LoadResult loadAttachment2(long ledger, byte[] file) {
        long template = jdbc.queryForObject("select template_id from ledgers where ledger_id = ?", Long.class, ledger);
        long revision = jdbc.queryForObject("""
                insert into template_revisions (template_id, template_revision_revision_no,
                    template_revision_mapping_rules, template_revision_status, template_revision_gap_error_rules,
                    created_by_app_user_id)
                select ?, coalesce(max(template_revision_revision_no), 0) + 1, ?::jsonb, 'CONFIRMED', '{}'::jsonb, ?
                from template_revisions where template_id = ? returning template_revision_id
                """, Long.class, template, attachment2Rules(), planner, template);
        long fileAsset = jdbc.queryForObject("""
                insert into file_assets (file_asset_storage_key, file_asset_original_name, file_asset_file_format,
                    file_asset_sha256, file_asset_size_bytes, file_asset_data_origin, app_user_id)
                values (?, 'a2.xlsx', 'XLSX', 'sha', 1, 'SYNTHETIC', ?) returning file_asset_id
                """, Long.class, "it/a2-" + (++nextKey) + ".xlsx", planner);
        long version = jdbc.queryForObject("""
                insert into document_versions (ledger_id, file_asset_id, document_version_version_no,
                    document_version_upload_comment, app_user_id)
                select ?, ?, count(*) + 1, '', ? from document_versions where ledger_id = ?
                returning document_version_id
                """, Long.class, ledger, fileAsset, planner, ledger);
        return workbookLoadService.load(version, revision, new ByteArrayInputStream(file));
    }

    private static String attachment2Rules() {
        try (InputStream in = AggregateIntegrationTest.class.getClassLoader()
                .getResourceAsStream("template-layouts/attachment2.json")) {
            return new String(in.readAllBytes(), StandardCharsets.UTF_8);
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }

    /**
     * 첨부2 1.연결PL 축소판(억원). G열 연간, H·I열 2099년 계획 5·6월. 연결 블록 매출액(5월 salesMay, 6월 2),
     * 영업비용(5월 opexMay, 6월 1), 내부거래 매출(연간 15 ≠ 7+7), 자회사1 블록 매출액(5월 글자 "△12", 6월 빈칸).
     * 2.상세PL 시트는 없다.
     */
    private static byte[] attachment2(double salesMay, double opexMay) {
        try (XSSFWorkbook workbook = new XSSFWorkbook(); ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            workbook.createSheet("작성방법");
            Sheet sheet = workbook.createSheet("1.연결PL");
            for (String column : List.of("G", "H", "I")) {
                put(sheet, column + "2", YEAR + "년");
                put(sheet, column + "3", "계획");
            }
            put(sheet, "G4", "연간");
            put(sheet, "H4", "5월");
            put(sheet, "I4", "6월");
            put(sheet, "A5", "연결");
            put(sheet, "B6", "  총액 기준");
            put(sheet, "C7", "매출액");
            put(sheet, "G7", salesMay + 2);
            put(sheet, "H7", salesMay);
            put(sheet, "I7", 2);
            put(sheet, "C8", "영업비용");
            put(sheet, "G8", opexMay + 1);
            put(sheet, "H8", opexMay);
            put(sheet, "I8", 1);
            put(sheet, "B9", "  내부 거래");
            put(sheet, "C10", "매출");
            put(sheet, "G10", 15);
            put(sheet, "H10", 7);
            put(sheet, "I10", 7);
            put(sheet, "A11", "자회사1");
            put(sheet, "C12", "매출액");
            put(sheet, "H12", "△12");
            workbook.write(out);
            return out.toByteArray();
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }

    private static byte[] emptyWorkbook() {
        try (XSSFWorkbook workbook = new XSSFWorkbook(); ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            workbook.createSheet("다른 시트");
            workbook.write(out);
            return out.toByteArray();
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }

    private static void put(Sheet sheet, String ref, Object value) {
        CellReference at = new CellReference(ref);
        var row = sheet.getRow(at.getRow()) == null ? sheet.createRow(at.getRow()) : sheet.getRow(at.getRow());
        var cell = row.createCell(at.getCol());
        if (value instanceof Number number) {
            cell.setCellValue(number.doubleValue());
        } else {
            cell.setCellValue((String) value);
        }
    }

    private static AdjustmentRequest adjust(String month, String amount, String reason) {
        return new AdjustmentRequest(List.of(item(month, amount, reason)));
    }

    private static AdjustmentRequest.Item item(String month, String amount, String reason) {
        return new AdjustmentRequest.Item(month, amount, reason);
    }

    private static String plain(BigDecimal value) {
        return value == null ? null : value.stripTrailingZeros().toPlainString();
    }

    private long user(String role) {
        String key = "it-aggregate-" + role + "-" + System.nanoTime();
        return jdbc.queryForObject("""
                insert into app_users (app_user_oauth_subject, app_user_email, app_user_display_name, app_user_role)
                values (?, ?, ?, ?) returning app_user_id
                """, Long.class, key, key + "@example.com", key, role);
    }

    private long template(String scope) {
        return jdbc.queryForObject("""
                insert into templates (template_key, template_name, template_subject_kind, template_workflow_scope)
                values (?, ?, 'TEAM', ?) returning template_id
                """, Long.class, "IT-AGGREGATE-" + scope, scope, scope);
    }

    private long ledger(long template, int year) {
        String key = "IT-AGG-ORG-" + (++nextKey);
        long organization = jdbc.queryForObject("""
                insert into organizations (organization_key, organization_kind, organization_name)
                values (?, 'TEAM', ?) returning organization_id
                """, Long.class, key, key);
        return jdbc.queryForObject("""
                insert into ledgers (organization_id, template_id, ledger_planning_year, ledger_name)
                values (?, ?, ?, ?) returning ledger_id
                """, Long.class, organization, template, year, key);
    }

    /** 원장에 새 버전을 올리고 5월 계획·추정 두 칸을 적재한다. 돌려주는 값은 [버전, 파싱 실행]. */
    private long[] cells(long ledger, int plan, int estimate) {
        return cells(ledger, "OpEx", plan, estimate);
    }

    private long[] cells(long ledger, String sheetName, int plan, int estimate) {
        long template = jdbc.queryForObject("select template_id from ledgers where ledger_id = ?", Long.class, ledger);
        long revision = jdbc.queryForObject("""
                insert into template_revisions (template_id, template_revision_revision_no,
                    template_revision_mapping_rules, template_revision_status, template_revision_gap_error_rules,
                    created_by_app_user_id)
                select ?, coalesce(max(template_revision_revision_no), 0) + 1, '{}'::jsonb, 'DRAFT', '{}'::jsonb, ?
                from template_revisions where template_id = ? returning template_revision_id
                """, Long.class, template, planner, template);
        long file = jdbc.queryForObject("""
                insert into file_assets (file_asset_storage_key, file_asset_original_name, file_asset_file_format,
                    file_asset_sha256, file_asset_size_bytes, file_asset_data_origin, app_user_id)
                values (?, 'agg.xlsx', 'XLSX', 'sha', 1, 'SYNTHETIC', ?) returning file_asset_id
                """, Long.class, "it/agg-" + (++nextKey) + ".xlsx", planner);
        long version = jdbc.queryForObject("""
                insert into document_versions (ledger_id, file_asset_id, document_version_version_no,
                    document_version_upload_comment, app_user_id)
                select ?, ?, count(*) + 1, '', ? from document_versions where ledger_id = ?
                returning document_version_id
                """, Long.class, ledger, file, planner, ledger);
        long run = jdbc.queryForObject("""
                insert into parse_runs (document_version_id, template_revision_id, parse_run_parser_version,
                    parse_run_status, parse_run_candidate_cell_count, parse_run_recognized_cell_count,
                    parse_run_started_at, parse_run_completed_at)
                values (?, ?, 'it', 'SUCCEEDED', 2, 2, now(), now()) returning parse_run_id
                """, Long.class, version, revision);
        long sheet = jdbc.queryForObject("""
                insert into version_sheets (parse_run_id, version_sheet_sheet_name, version_sheet_sheet_order,
                    version_sheet_sheet_role, version_sheet_layout_snapshot)
                values (?, ?, 0, 'DETAIL', '{}'::jsonb) returning version_sheet_id
                """, Long.class, run, sheetName);
        long row = jdbc.queryForObject("""
                insert into data_rows (parse_run_id, version_sheet_id, data_row_source_row, data_row_business_key,
                    data_row_account_key, data_row_row_role, data_row_dimensions)
                values (?, ?, 6, 'OPEX|T01|B100', ?, 'DETAIL', '{}'::jsonb) returning data_row_id
                """, Long.class, run, sheet, ACCOUNT);
        cell(run, row, "R6", "PLAN", plan);
        cell(run, row, "AT6", "ESTIMATE", estimate);
        return new long[] {version, run};
    }

    private void cell(long run, long row, String source, String valueType, int value) {
        jdbc.update("""
                insert into cell_values (parse_run_id, data_row_id, cell_value_source_cell, cell_value_period_start,
                    cell_value_period_end, cell_value_period_kind, cell_value_value_type, cell_value_value_kind,
                    cell_value_unit_code, cell_value_normalized_value, cell_value_raw_value,
                    cell_value_unit_multiplier, cell_value_recognition_status)
                values (?, ?, ?, ?, ?, 'MONTH', ?, 'AMOUNT', 'KRW_THOUSAND', ?, ?, 1, 'RECOGNIZED')
                """, run, row, source, MAY, MAY.withDayOfMonth(31), valueType, BigDecimal.valueOf(value),
                String.valueOf(value));
    }

    /** 승인 사건을 남기고 원장의 현재 반영 승인으로 둔다. */
    private void approve(long ledger, long[] versionAndRun) {
        long event = jdbc.queryForObject("""
                insert into review_events (document_version_id, parse_run_id, review_event_action,
                    review_event_from_status, review_event_to_status, app_user_id)
                values (?, ?, 'APPROVE', 'PENDING_REVIEW', 'APPROVED', ?) returning review_event_id
                """, Long.class, versionAndRun[0], versionAndRun[1], planner);
        jdbc.update("update ledgers set current_review_event_id = ? where ledger_id = ?", event, ledger);
    }

    private static void assertRejected(Runnable call, ErrorCode expected) {
        assertThatThrownBy(call::run).isInstanceOfSatisfying(BusinessException.class,
                e -> assertThat(e.getErrorCode()).isEqualTo(expected));
    }
}
