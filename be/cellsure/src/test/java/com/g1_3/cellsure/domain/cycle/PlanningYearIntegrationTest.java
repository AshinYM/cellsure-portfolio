package com.g1_3.cellsure.domain.cycle;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.time.Instant;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.time.Year;
import java.time.ZoneOffset;
import java.util.List;
import java.util.Map;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.oauth2.client.authentication.OAuth2AuthenticationToken;
import org.springframework.security.oauth2.core.oidc.OidcIdToken;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.test.web.servlet.request.RequestPostProcessor;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.global.auth.CellsureOidcUser;

/**
 * API-SY-07 계획연도 개설(12/3 Infra 제안). 경영기획이 연도를 지정하면 활성 TEAM 조직마다 첨부1 원장, 1~12월 미개시 회차,
 * 제출 대상을 한 번에 만들고 감사 기록을 남긴다. 개설 뒤에는 12/3 회차 규칙(기준선 전체 승인 → 1월 오픈 → 마감 → 다음 달)을 따른다.
 */
@SpringBootTest(properties = "cellsure.auth.service-keys="
        + "ax-mcp:b606c5f8627d02065f5ad082858a7612189f77631976c9a5212f4b5d8aa0466a")
@AutoConfigureMockMvc
@Transactional
class PlanningYearIntegrationTest {

    /**
     * 개설은 서버 시각 기준 올해·다음 해만 받으므로 실제 올해를 쓴다. 시계 빈을 바꾸면 Spring 컨텍스트가 하나 더 생겨 테스트 DB
     * 연결 수를 넘기므로(12/3 확인), 경계값은 시계를 고정한 PlanningYearServiceTest가 본다. 테스트 DB는 매번 새로 띄우고
     * 이 클래스는 트랜잭션을 되돌린다.
     */
    static final int YEAR = Year.now().getValue();
    static final String SERVICE_KEY = "test-service-key";

    @Autowired MockMvc mockMvc;
    @Autowired JdbcTemplate jdbc;

    long planner;
    long member;
    long template;
    long orgA;
    long orgB;
    long inactive;
    long company;

    @BeforeEach
    void setUp() {
        planner = user("sub-year-planner", "PLANNER");
        member = user("sub-year-member", "ORG_MEMBER");
        jdbc.update("""
                insert into gap_policies (gap_policy_revision_no, gap_policy_threshold_operator,
                    gap_policy_exception_rules, gap_policy_ping_rules, app_user_id)
                select coalesce(max(gap_policy_revision_no), 0) + 1, 'OR', '{}', '{}', ? from gap_policies
                """, planner);
        template = jdbc.queryForObject("""
                insert into templates (template_key, template_name, template_subject_kind, template_workflow_scope)
                values ('IT-YEAR-A1', '첨부1', 'TEAM', 'FULL_REVIEW') returning template_id
                """, Long.class);
        jdbc.update("""
                insert into templates (template_key, template_name, template_subject_kind, template_workflow_scope)
                values ('IT-YEAR-A3', '첨부3', 'TEAM', 'PARSE_ONLY')
                """);
        orgA = organization("IT-YEAR-A", "TEAM", true);
        orgB = organization("IT-YEAR-B", "TEAM", true);
        inactive = organization("IT-YEAR-OFF", "TEAM", false);
        company = organization("IT-YEAR-CO", "COMPANY", true);
    }

    @Test
    void 경영기획이_연도를_열면_활성_팀_조직마다_원장과_미개시_회차_12개와_제출_대상을_만든다() throws Exception {
        open(planner, YEAR)
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.planning_year").value(YEAR))
                .andExpect(jsonPath("$.data.cycles_created").value(12));

        assertThat(jdbc.queryForList("""
                select ledger_name from ledgers where ledger_planning_year = ? and organization_id in (?, ?, ?, ?)
                order by ledger_name
                """, String.class, YEAR, orgA, orgB, inactive, company))
                .containsExactly("IT-YEAR-A 첨부1 " + YEAR, "IT-YEAR-B 첨부1 " + YEAR);
        assertThat(jdbc.queryForList("""
                select l.template_id from ledgers l where l.ledger_planning_year = ? and l.organization_id = ?
                """, Long.class, YEAR, orgA)).containsExactly(template);
        assertThat(jdbc.queryForList("""
                select distinct collection_cycle_status from collection_cycles where collection_cycle_planning_year = ?
                """, String.class, YEAR)).containsExactly("NOT_OPENED");
        assertThat(jdbc.queryForObject("""
                select count(*) from cycle_targets ct join ledgers l using (ledger_id)
                where l.ledger_planning_year = ? and l.organization_id in (?, ?)
                """, Integer.class, YEAR, orgA, orgB)).isEqualTo(24);
        // 회차 월의 다음 달 10일 18:00(KST) 마감. 등록 SQL·다음 달 자동 오픈과 같은 규칙
        assertThat(jdbc.queryForObject("""
                select collection_cycle_due_at from collection_cycles
                where collection_cycle_planning_year = ? and collection_cycle_collection_month = ?
                """, OffsetDateTime.class, YEAR, LocalDate.of(YEAR, 1, 1)).toInstant())
                .isEqualTo(OffsetDateTime.of(YEAR, 2, 10, 18, 0, 0, 0, ZoneOffset.ofHours(9)).toInstant());
        assertThat(jdbc.queryForMap("""
                select audit_event_target_type, audit_event_redacted_detail ->> 'cycles_created' as cycles
                from audit_events where audit_event_action = 'PLANNING_YEAR_OPENED' and audit_event_target_key = ?
                """, String.valueOf(YEAR)))
                .containsEntry("audit_event_target_type", "PLANNING_YEAR").containsEntry("cycles", "12");
    }

    @Test
    void 이미_개설된_연도를_다시_열면_409이고_아무것도_바꾸지_않는다() throws Exception {
        open(planner, YEAR).andExpect(status().isOk());
        int ledgers = count("select count(*) from ledgers where ledger_planning_year = " + YEAR);

        open(planner, YEAR).andExpect(status().isConflict())
                .andExpect(jsonPath("$.error.message").value("이미 개설된 계획연도입니다."));
        assertThat(count("select count(*) from ledgers where ledger_planning_year = " + YEAR)).isEqualTo(ledgers);
        assertThat(count("select count(*) from audit_events where audit_event_action = 'PLANNING_YEAR_OPENED' "
                + "and audit_event_target_key = '" + YEAR + "'")).isEqualTo(1);
    }

    @Test
    void 일부만_있는_연도는_빠진_것만_채우고_마감된_달에는_제출_대상을_넣지_않는다() throws Exception {
        long policy = jdbc.queryForObject("select max(gap_policy_id) from gap_policies", Long.class);
        long ledgerA = jdbc.queryForObject("""
                insert into ledgers (organization_id, template_id, ledger_planning_year, ledger_name)
                values (?, ?, ?, 'SQL로 넣은 원장') returning ledger_id
                """, Long.class, orgA, template, YEAR);
        long january = jdbc.queryForObject("""
                insert into collection_cycles (collection_cycle_planning_year, collection_cycle_collection_month,
                    gap_policy_id, collection_cycle_status, collection_cycle_closed_at)
                values (?, ?, ?, 'CLOSED', now()) returning collection_cycle_id
                """, Long.class, YEAR, LocalDate.of(YEAR, 1, 1), policy);
        jdbc.update("insert into cycle_targets (collection_cycle_id, ledger_id) values (?, ?)", january, ledgerA);

        open(planner, YEAR).andExpect(status().isOk())
                .andExpect(jsonPath("$.data.cycles_created").value(11));

        assertThat(jdbc.queryForObject("select ledger_name from ledgers where ledger_id = ?", String.class, ledgerA))
                .isEqualTo("SQL로 넣은 원장");
        assertThat(jdbc.queryForObject("select collection_cycle_status from collection_cycles where collection_cycle_id = ?",
                String.class, january)).isEqualTo("CLOSED");
        assertThat(jdbc.queryForList("select ledger_id from cycle_targets where collection_cycle_id = ?", Long.class,
                january)).containsExactly(ledgerA);
    }

    @Test
    void 부서_사용자와_서비스_키는_열_수_없다() throws Exception {
        open(member, YEAR).andExpect(status().isForbidden());
        mockMvc.perform(post("/api/v1/planning-years").header("X-Service-Key", SERVICE_KEY)
                        .header("X-On-Behalf-Of", String.valueOf(planner)).contentType("application/json")
                        .content("{\"planning_year\": " + YEAR + "}"))
                .andExpect(status().isForbidden());
        assertThat(count("select count(*) from collection_cycles where collection_cycle_planning_year = " + YEAR))
                .isZero();
    }

    @Test
    void 연도가_없거나_올해와_다음_해가_아니면_400이고_아무것도_만들지_않는다() throws Exception {
        mockMvc.perform(post("/api/v1/planning-years").with(loggedIn(planner)).with(csrf())
                        .contentType("application/json").content("{}"))
                .andExpect(status().isBadRequest());
        open(planner, YEAR - 1).andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.message")
                        .value("planning_year는 올해(" + YEAR + ")나 다음 해(" + (YEAR + 1) + ")만 개설할 수 있습니다."));
        open(planner, YEAR + 2).andExpect(status().isBadRequest());
        assertThat(count("select count(*) from collection_cycles where collection_cycle_planning_year in ("
                + (YEAR - 1) + ", " + (YEAR + 2) + ")")).isZero();
    }

    @Test
    void 다음_해도_개설할_수_있다() throws Exception {
        open(planner, YEAR + 1).andExpect(status().isOk())
                .andExpect(jsonPath("$.data.planning_year").value(YEAR + 1));
    }

    private ResultActions open(long actor, int year) throws Exception {
        return mockMvc.perform(post("/api/v1/planning-years").with(loggedIn(actor)).with(csrf())
                .contentType("application/json").content("{\"planning_year\": " + year + "}"));
    }

    private int count(String sql) {
        return jdbc.queryForObject(sql, Integer.class);
    }

    private long organization(String key, String kind, boolean active) {
        return jdbc.queryForObject("""
                insert into organizations (organization_key, organization_kind, organization_name, organization_active)
                values (?, ?, ?, ?) returning organization_id
                """, Long.class, key, kind, key, active);
    }

    private long user(String subject, String role) {
        return jdbc.queryForObject("""
                insert into app_users (app_user_oauth_subject, app_user_email, app_user_display_name, app_user_role)
                values (?, ?, ?, ?) returning app_user_id
                """, Long.class, subject, subject + "@example.com", subject, role);
    }

    private static RequestPostProcessor loggedIn(long appUserId) {
        OidcIdToken idToken = new OidcIdToken("token", Instant.now(), Instant.now().plusSeconds(60),
                Map.of("sub", "sub-" + appUserId));
        CellsureOidcUser user = new CellsureOidcUser(appUserId, List.of(), idToken, null);
        return authentication(new OAuth2AuthenticationToken(user, List.of(), "google"));
    }
}
