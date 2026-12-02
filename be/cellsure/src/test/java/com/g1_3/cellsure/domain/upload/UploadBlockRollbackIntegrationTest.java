package com.g1_3.cellsure.domain.upload;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.multipart;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.time.YearMonth;
import java.util.List;
import java.util.Map;
import java.util.stream.Stream;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.mock.web.MockMultipartFile;
import org.springframework.security.oauth2.client.authentication.OAuth2AuthenticationToken;
import org.springframework.security.oauth2.core.oidc.OidcIdToken;
import org.springframework.test.web.servlet.MockMvc;

import com.g1_3.cellsure.domain.parse.TestWorkbook;
import com.g1_3.cellsure.global.auth.CellsureOidcUser;

/**
 * FN-UP-05: 형식 오류로 막힌 업로드는 버전·파일·파싱 기록과 저장 원본을 하나도 남기지 않는다(CELL-155).
 * 업로드 트랜잭션이 실제로 되돌려지는지 보려고 테스트 트랜잭션으로 감싸지 않는다. 만든 행은 끝나면 지운다.
 */
@SpringBootTest
@AutoConfigureMockMvc
class UploadBlockRollbackIntegrationTest {

    static final String KEY = "IT-BLOCK-ROLLBACK";

    @Autowired
    JdbcTemplate jdbc;

    @Autowired
    MockMvc mockMvc;

    @Value("${cellsure.storage.local-dir}")
    String storageDir;

    long uploader;
    long template;
    long ledger;

    @BeforeEach
    void setUp() {
        cleanUp();
        uploader = jdbc.queryForObject("""
                insert into app_users (app_user_oauth_subject, app_user_email, app_user_display_name, app_user_role)
                values (?, 'it-block@example.com', 'IT', 'PLANNER') returning app_user_id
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
        jdbc.update("""
                delete from parse_issues where current_parse_run_id in (select p.parse_run_id from parse_runs p
                    join document_versions v using (document_version_id) join ledgers l using (ledger_id)
                    join templates t using (template_id) where t.template_key = ?)""", KEY);
        jdbc.update("delete from audit_events where app_user_id in (select app_user_id from app_users where app_user_oauth_subject = ?)", KEY);
        jdbc.update("delete from ledgers where template_id in (select template_id from templates where template_key = ?)", KEY);
        jdbc.update("delete from template_revisions where template_id in (select template_id from templates where template_key = ?)", KEY);
        jdbc.update("delete from templates where template_key = ?", KEY);
        jdbc.update("delete from organizations where organization_key = ?", KEY);
        jdbc.update("delete from app_users where app_user_oauth_subject = ?", KEY);
    }

    @Test
    void 형식_오류로_막힌_업로드는_오류_위치를_알리고_아무것도_적재하지_않는다() throws Exception {
        long storedBefore = storedFiles();
        // 코드표에 없는 팀코드(T99)는 차단 유형이다.
        byte[] blocked = TestWorkbook.withCodeSheets().answerBoundary(YearMonth.of(2026, 9))
                .block(TestWorkbook.OPEX, 4, 5, "AS", "'26년 실적", "연간 추정").opexLabels()
                .set(TestWorkbook.OPEX, "F6", "T99").set(TestWorkbook.OPEX, "J6", "B100").set(TestWorkbook.OPEX, "BB6", 1)
                .block(TestWorkbook.SALES, 3, 4, "H", "'26년 계획", "연간 계획")
                .set(TestWorkbook.SALES, "A5", "사업부가").set(TestWorkbook.SALES, "B5", "제품매출")
                .set(TestWorkbook.SALES, "I5", 500)
                .bytes();

        var file = new MockMultipartFile("file", "it-block.xlsx",
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", blocked);
        Instant now = Instant.now();
        var idToken = new OidcIdToken("token", now, now.plusSeconds(60), Map.of("sub", KEY));
        var user = new CellsureOidcUser(uploader, List.of(), idToken, null);
        mockMvc.perform(multipart("/api/v1/uploads").file(file).with(csrf())
                        .with(authentication(new OAuth2AuthenticationToken(user, List.of(), "google")))
                        .param("ledger_id", String.valueOf(ledger))
                        .param("template_id", String.valueOf(template)))
                .andExpect(status().isUnprocessableContent())
                .andExpect(jsonPath("$.error.code").value("UPLOAD_BLOCKED"))
                .andExpect(jsonPath("$.error.details[?(@.sheet == '%s' && @.cell == 'F6' && @.issue_type == 'CODE_NOT_FOUND')].message",
                        TestWorkbook.OPEX).isNotEmpty());

        assertThat(jdbc.queryForObject("select count(*) from document_versions where ledger_id = ?", Integer.class, ledger))
                .isZero();
        assertThat(jdbc.queryForObject("select count(*) from file_assets where app_user_id = ?", Integer.class, uploader))
                .isZero();
        assertThat(storedFiles()).isEqualTo(storedBefore);
    }

    /** 이 원장 폴더에 저장된 원본 수. 폴더가 없으면 0이다. */
    private long storedFiles() throws IOException {
        Path dir = Path.of(storageDir).resolve("ledgers").resolve(String.valueOf(ledger));
        if (!Files.isDirectory(dir)) {
            return 0;
        }
        try (Stream<Path> files = Files.list(dir)) {
            return files.count();
        }
    }

    private static String attachment1Layout() {
        try (InputStream in = UploadBlockRollbackIntegrationTest.class.getClassLoader()
                .getResourceAsStream("template-layouts/attachment1.json")) {
            return new String(in.readAllBytes(), StandardCharsets.UTF_8);
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }
}
