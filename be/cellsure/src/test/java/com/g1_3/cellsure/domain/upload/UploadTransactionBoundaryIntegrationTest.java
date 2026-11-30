package com.g1_3.cellsure.domain.upload;

import static com.g1_3.cellsure.domain.upload.UploadTestFiles.write;
import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.doAnswer;
import static org.mockito.Mockito.verify;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.time.YearMonth;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.Callable;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.nio.file.Path;

import javax.sql.DataSource;

import com.zaxxer.hikari.HikariDataSource;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.oauth2.client.authentication.OAuth2AuthenticationToken;
import org.springframework.security.oauth2.core.oidc.OidcIdToken;
import org.springframework.test.context.bean.override.mockito.MockitoSpyBean;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.transaction.support.TransactionSynchronizationManager;

import com.g1_3.cellsure.domain.export.service.ExportService;
import com.g1_3.cellsure.domain.parse.TestWorkbook;
import com.g1_3.cellsure.domain.parse.service.WorkbookLoadService;
import com.g1_3.cellsure.domain.upload.dto.UploadCommand;
import com.g1_3.cellsure.domain.upload.dto.UploadResponse;
import com.g1_3.cellsure.domain.upload.service.UploadService;
import com.g1_3.cellsure.domain.version.service.ReviewDecisionService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.auth.CellsureOidcUser;
import com.g1_3.cellsure.global.storage.FileStorage;

/**
 * 업로드 트랜잭션은 원장 행을 잠근다(ERD README 9장). 엑셀 해석과 원본 저장(S3)을 그 안에서 하면 해석·전송 시간 내내
 * 같은 원장의 승인·반려·업로드가 기다리고 DB 연결도 붙잡힌다. 둘 다 트랜잭션 밖에서 하고, 적재는 그대로 한 번에 커밋되는지 본다.
 * 같은 원장에 동시에 들어온 업로드·승인·반려가 원장 잠금으로 차례대로 처리되는지도 본다(동시 요청은 각자 커밋해야 한다).
 * 트랜잭션이 열려 있는지를 봐야 하므로 테스트 트랜잭션으로 감싸지 않고, 만든 행은 끝나면 지운다.
 */
@SpringBootTest
@AutoConfigureMockMvc
class UploadTransactionBoundaryIntegrationTest {

    @TempDir
    Path uploads;

    static final String KEY = "IT-UPLOAD-TX-BOUNDARY";
    /** 잠금을 기다리다 끝나지 않으면 교착으로 보고 실패시킨다. */
    static final int TIMEOUT_SECONDS = 30;

    @Autowired
    JdbcTemplate jdbc;

    @Autowired
    UploadService uploadService;

    @Autowired
    MockMvc mockMvc;

    @Autowired
    ReviewDecisionService reviewDecisionService;

    @Autowired
    ExportService exportService;

    @Autowired
    DataSource dataSource;

    @MockitoSpyBean
    WorkbookLoadService workbookLoadService;

    @MockitoSpyBean
    FileStorage fileStorage;

    long uploader;
    long template;
    long ledger;

    @BeforeEach
    void setUp() {
        cleanUp();
        uploader = jdbc.queryForObject("""
                insert into app_users (app_user_oauth_subject, app_user_email, app_user_display_name, app_user_role)
                values (?, 'it-tx@example.com', 'IT', 'PLANNER') returning app_user_id
                """, Long.class, KEY);
        template = jdbc.queryForObject("""
                insert into templates (template_key, template_name, template_subject_kind, template_workflow_scope)
                values (?, '첨부1', 'TEAM', 'FULL_REVIEW') returning template_id
                """, Long.class, KEY);
        jdbc.update("""
                insert into template_revisions (template_id, template_revision_revision_no, template_revision_mapping_rules,
                    template_revision_status, template_revision_gap_error_rules, created_by_app_user_id)
                values (?, 1, cast(? as jsonb), 'CONFIRMED', '{}'::jsonb, ?)
                """, template, attachment1Layout(), uploader);
        long organization = jdbc.queryForObject("""
                insert into organizations (organization_key, organization_kind, organization_name)
                values (?, 'TEAM', 'IT') returning organization_id
                """, Long.class, KEY);
        ledger = jdbc.queryForObject("""
                insert into ledgers (organization_id, template_id, ledger_planning_year, ledger_name)
                values (?, ?, 2099, 'IT') returning ledger_id
                """, Long.class, organization, template);
    }

    @AfterEach
    void cleanUp() {
        String ledgers = "select template_id from templates where template_key = ?";
        // 승인 사건은 원장 포인터와 파싱 실행을 참조하므로 포인터를 비우고 사건부터 지운다.
        jdbc.update("update ledgers set plan_review_event_id = null, current_review_event_id = null"
                + " where template_id in (" + ledgers + ")", KEY);
        String versions = """
                select v.document_version_id from document_versions v join ledgers l using (ledger_id)
                join templates t using (template_id) where t.template_key = ?""";
        jdbc.update("delete from notifications where document_version_id in (" + versions + ")", KEY);
        jdbc.update("delete from review_events where document_version_id in (" + versions + ")", KEY);
        String runs = """
                select p.parse_run_id from parse_runs p join document_versions v using (document_version_id)
                join ledgers l using (ledger_id) join templates t using (template_id) where t.template_key = ?""";
        jdbc.update("delete from parse_issues where current_parse_run_id in (" + runs + ")", KEY);
        jdbc.update("delete from cell_values where parse_run_id in (" + runs + ")", KEY);
        jdbc.update("delete from data_rows where parse_run_id in (" + runs + ")", KEY);
        jdbc.update("delete from version_sheets where parse_run_id in (" + runs + ")", KEY);
        jdbc.update("delete from parse_runs where parse_run_id in (" + runs + ")", KEY);
        jdbc.update("delete from document_versions where document_version_id in (" + versions + ")", KEY);
        String users = "select app_user_id from app_users where app_user_oauth_subject like ?";
        jdbc.update("delete from file_assets where app_user_id in (" + users + ")", KEY + "%");
        jdbc.update("delete from audit_events where app_user_id in (" + users + ")", KEY + "%");
        jdbc.update("delete from ledgers where template_id in (select template_id from templates where template_key = ?)", KEY);
        jdbc.update("delete from template_revisions where template_id in (select template_id from templates where template_key = ?)", KEY);
        jdbc.update("delete from templates where template_key = ?", KEY);
        jdbc.update("delete from organizations where organization_key = ?", KEY);
        jdbc.update("delete from app_users where app_user_oauth_subject like ?", KEY + "%");
    }

    @Test
    void 엑셀_해석과_원본_저장은_원장을_잠그는_업로드_트랜잭션_밖에서_한다() {
        List<String> insideTransaction = new ArrayList<>();
        doAnswer(invocation -> {
            record("엑셀 해석", insideTransaction);
            return invocation.callRealMethod();
        }).when(workbookLoadService).prepare(anyLong(), any(), any(Path.class));
        doAnswer(invocation -> {
            record("원본 저장", insideTransaction);
            return invocation.callRealMethod();
        }).when(fileStorage).store(anyString(), any(Path.class));

        UploadResponse response = uploadService.upload(uploader,
                new UploadCommand("it-tx.xlsx", write(uploads, workbook()), ledger, template, "", null, null));

        verify(workbookLoadService).prepare(anyLong(), any(), any(Path.class));
        verify(fileStorage).store(anyString(), any(Path.class));
        assertThat(insideTransaction).isEmpty();
        // 버전·파일·파싱 실행·셀 값은 여전히 함께 커밋된다.
        assertThat(jdbc.queryForObject("select count(*) from cell_values where parse_run_id = ?", Integer.class,
                response.parseRun().parseRunId())).isPositive();
        assertThat(jdbc.queryForObject("select count(*) from file_assets where app_user_id = ?", Integer.class,
                uploader)).isOne();
    }

    /**
     * 원본 내려받기는 권한 확인(DB) 뒤 S3에서 파일을 읽는다. 요청 끝까지 DB 연결을 붙잡으면(open-in-view)
     * S3가 느릴 때 동시 내려받기 몇 건만으로 연결 풀(기본 10개)이 바닥나 다른 API까지 멈춘다.
     */
    @Test
    void 원본을_읽는_동안에는_DB_연결을_붙잡지_않는다() throws Exception {
        long version = uploadService.upload(uploader,
                new UploadCommand("it-tx.xlsx", write(uploads, workbook()), ledger, template, "", null, null))
                .version().documentVersionId();
        List<Integer> activeWhileReading = new ArrayList<>();
        doAnswer(invocation -> {
            activeWhileReading.add(((HikariDataSource) dataSource).getHikariPoolMXBean().getActiveConnections());
            return invocation.callRealMethod();
        }).when(fileStorage).open(anyString());

        mockMvc.perform(get("/api/v1/versions/" + version + "/source").with(loggedIn(uploader)))
                .andExpect(status().isOk());

        assertThat(activeWhileReading).containsExactly(0);
    }

    /** FR-M3-20: 같은 원장에 새 파일이 오면 앞 검토 대기본은 대체된다. 동시에 와도 번호가 겹치거나 둘 다 검토 대기로 남지 않는다. */
    @Test
    void 같은_원장에_동시에_올린_두_파일은_번호가_겹치지_않고_하나만_검토_대기로_남는다() throws Exception {
        List<Outcome> outcomes = runTogether(
                () -> uploadService.upload(uploader, new UploadCommand("a.xlsx", write(uploads, workbook()), ledger, template, "", null, null)),
                () -> uploadService.upload(uploader, new UploadCommand("b.xlsx", write(uploads, workbook()), ledger, template, "", null, null)));

        assertThat(outcomes).allSatisfy(o -> assertThat(o.error()).isNull());
        assertThat(jdbc.queryForList("""
                select document_version_version_no from document_versions where ledger_id = ? order by 1
                """, Integer.class, ledger)).containsExactly(1, 2);
        assertThat(jdbc.queryForList("""
                select document_version_workflow_status from document_versions where ledger_id = ?
                order by document_version_version_no
                """, String.class, ledger)).containsExactly("SUPERSEDED", "PENDING_REVIEW");
    }

    /** 검토 큐의 같은 버전에 승인과 반려가 동시에 오면 먼저 잠근 쪽만 반영되고 다른 쪽은 409 CONFLICT다. */
    @Test
    void 같은_버전에_승인과_반려가_동시에_오면_하나만_반영되고_나머지는_409다() throws Exception {
        long approver = jdbc.queryForObject("""
                insert into app_users (app_user_oauth_subject, app_user_email, app_user_display_name, app_user_role)
                values (?, 'it-tx-approver@example.com', 'IT2', 'PLANNER') returning app_user_id
                """, Long.class, KEY + "-approver");
        UploadResponse uploaded = uploadService.upload(uploader,
                new UploadCommand("a.xlsx", write(uploads, workbook()), ledger, template, "", null, null));
        long version = uploaded.version().documentVersionId();
        long run = uploaded.parseRun().parseRunId();
        int rowVersion = uploaded.version().documentVersionRowVersion();

        List<Outcome> outcomes = runTogether(
                () -> reviewDecisionService.approve(version, run, rowVersion, approver),
                () -> reviewDecisionService.reject(version, run, "다시 올려 주세요", rowVersion, approver));

        assertThat(outcomes).filteredOn(o -> o.error() == null).hasSize(1);
        assertThat(outcomes).filteredOn(o -> o.error() != null).singleElement()
                .satisfies(o -> assertThat(o.error()).isInstanceOfSatisfying(BusinessException.class,
                        e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.CONFLICT)));
        assertThat(jdbc.queryForObject("""
                select count(*) from review_events where document_version_id = ?
                and review_event_action in ('APPROVE', 'REJECT')
                """, Integer.class, version)).isOne();
    }

    /**
     * 승인본 내려받기(API-AG-08)도 S3에서 원본을 읽고 엑셀을 다시 만든다. 그동안 DB 연결을 붙잡으면
     * 원본 내려받기와 같은 이유로 연결 풀이 바닥난다. 쓰는 것은 마지막 감사 기록 하나뿐이다.
     */
    @Test
    void 승인본을_내려받는_동안에는_DB_연결을_붙잡지_않는다() {
        long approver = jdbc.queryForObject("""
                insert into app_users (app_user_oauth_subject, app_user_email, app_user_display_name, app_user_role)
                values (?, 'it-tx-exporter@example.com', 'IT3', 'PLANNER') returning app_user_id
                """, Long.class, KEY + "-exporter");
        UploadResponse uploaded = uploadService.upload(uploader,
                new UploadCommand("a.xlsx", write(uploads, workbook()), ledger, template, "", null, null));
        long approval = reviewDecisionService.approve(uploaded.version().documentVersionId(),
                uploaded.parseRun().parseRunId(), uploaded.version().documentVersionRowVersion(), approver)
                .event().reviewEventId();
        List<Integer> activeWhileReading = new ArrayList<>();
        doAnswer(invocation -> {
            activeWhileReading.add(((HikariDataSource) dataSource).getHikariPoolMXBean().getActiveConnections());
            return invocation.callRealMethod();
        }).when(fileStorage).open(anyString());

        exportService.export(approver, List.of(approval));

        assertThat(activeWhileReading).containsExactly(0);
    }

    private record Outcome(Throwable error) {
    }

    /** 두 작업을 같은 순간에 출발시켜 끝날 때까지 기다린다. */
    private static List<Outcome> runTogether(Callable<?> first, Callable<?> second) throws Exception {
        ExecutorService pool = Executors.newFixedThreadPool(2);
        try {
            CountDownLatch start = new CountDownLatch(1);
            List<Future<Outcome>> futures = new ArrayList<>();
            for (Callable<?> task : List.of(first, second)) {
                futures.add(pool.submit(() -> {
                    start.await();
                    try {
                        task.call();
                        return new Outcome(null);
                    } catch (Exception e) {
                        return new Outcome(e);
                    }
                }));
            }
            start.countDown();
            List<Outcome> outcomes = new ArrayList<>();
            for (Future<Outcome> future : futures) {
                outcomes.add(future.get(TIMEOUT_SECONDS, TimeUnit.SECONDS));
            }
            return outcomes;
        } finally {
            pool.shutdownNow();
        }
    }

    private static org.springframework.test.web.servlet.request.RequestPostProcessor loggedIn(long appUserId) {
        OidcIdToken idToken = new OidcIdToken("token", Instant.now(), Instant.now().plusSeconds(60),
                Map.of("sub", "sub-" + appUserId));
        CellsureOidcUser user = new CellsureOidcUser(appUserId, List.of(), idToken, null);
        return authentication(new OAuth2AuthenticationToken(user, List.of(), "google"));
    }

    private static void record(String step, List<String> insideTransaction) {
        if (TransactionSynchronizationManager.isActualTransactionActive()) {
            insideTransaction.add(step);
        }
    }

    private static byte[] workbook() {
        return TestWorkbook.withCodeSheets().answerBoundary(YearMonth.of(2026, 9))
                .block(TestWorkbook.OPEX, 4, 5, "AS", "'26년 실적", "연간 추정").opexLabels()
                .set(TestWorkbook.OPEX, "F6", "T01").set(TestWorkbook.OPEX, "J6", "B100")
                .set(TestWorkbook.OPEX, "BB6", 1000)
                .block(TestWorkbook.SALES, 3, 4, "H", "'26년 실적", "연간 추정")
                .set(TestWorkbook.SALES, "A5", "사업부가").set(TestWorkbook.SALES, "B5", "제품매출")
                .set(TestWorkbook.SALES, "I5", 500)
                .bytes();
    }

    private static String attachment1Layout() {
        try (InputStream in = UploadTransactionBoundaryIntegrationTest.class.getClassLoader()
                .getResourceAsStream("template-layouts/attachment1.json")) {
            return new String(in.readAllBytes(), StandardCharsets.UTF_8);
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }
}
