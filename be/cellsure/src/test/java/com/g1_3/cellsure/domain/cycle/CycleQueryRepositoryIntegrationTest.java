package com.g1_3.cellsure.domain.cycle;

import static org.assertj.core.api.Assertions.assertThat;

import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.List;
import java.util.Set;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.cycle.dto.CycleResponse;
import com.g1_3.cellsure.domain.cycle.dto.CycleTargetResponse;
import com.g1_3.cellsure.domain.cycle.repository.CycleQueryRepository;

/**
 * 회차 조회 SQL을 실제 DB로 확인한다(CELL-154 MyBatis 전환의 회귀 기준). 테스트가 끝나면 롤백된다.
 * 개발 DB에 다른 회차가 있을 수 있어 목록은 이 테스트가 만든 회차만 골라 비교한다.
 */
@SpringBootTest
@Transactional
class CycleQueryRepositoryIntegrationTest {

    static final int YEAR = 2099;
    static final OffsetDateTime DUE = OffsetDateTime.of(2099, 2, 10, 9, 0, 0, 0, ZoneOffset.UTC);

    @Autowired
    JdbcTemplate jdbc;

    @Autowired
    CycleQueryRepository repository;

    long policy;
    long january;
    long february;
    long ownOrganization;
    long otherOrganization;
    long ownTarget;
    long otherTarget;

    @BeforeEach
    void setUp() {
        long user = jdbc.queryForObject("""
                insert into app_users (app_user_oauth_subject, app_user_email, app_user_display_name, app_user_role)
                values ('IT-CYCLE-SUB', 'it-cycle@example.com', 'IT', 'PLANNER') returning app_user_id
                """, Long.class);
        policy = jdbc.queryForObject("""
                insert into gap_policies (gap_policy_revision_no, gap_policy_threshold_operator,
                    gap_policy_exception_rules, gap_policy_ping_rules, app_user_id)
                values (990154, 'OR', '{}', '{}', ?) returning gap_policy_id
                """, Long.class, user);
        january = insertCycle(LocalDate.of(YEAR, 1, 1), null, "CLOSED");
        february = insertCycle(LocalDate.of(YEAR, 2, 1), DUE, "OPEN");
        long template = jdbc.queryForObject("""
                insert into templates (template_key, template_name, template_subject_kind, template_workflow_scope)
                values ('IT-CYCLE-TPL', 'IT', 'TEAM', 'FULL_REVIEW') returning template_id
                """, Long.class);
        ownOrganization = insertOrganization("IT-CYCLE-OWN");
        otherOrganization = insertOrganization("IT-CYCLE-OTHER");
        ownTarget = insertTarget(february, insertLedger(ownOrganization, template));
        otherTarget = insertTarget(february, insertLedger(otherOrganization, template));
    }

    @Test
    void 회차_하나의_모든_칸을_읽는다() {
        CycleResponse cycle = repository.findCycle(february).orElseThrow();

        assertThat(cycle.collectionCycleId()).isEqualTo(february);
        assertThat(cycle.collectionCyclePlanningYear()).isEqualTo(YEAR);
        assertThat(cycle.collectionCycleCollectionMonth()).isEqualTo(LocalDate.of(YEAR, 2, 1));
        assertThat(cycle.gapPolicyId()).isEqualTo(policy);
        assertThat(cycle.collectionCycleDueAt()).isEqualTo(DUE);
        assertThat(cycle.collectionCycleStatus()).isEqualTo("OPEN");
        assertThat(cycle.collectionCycleUpdatedAt()).isNotNull();
        assertThat(cycle.collectionCycleRowVersion()).isEqualTo(1);
    }

    @Test
    void 마감일이_없으면_null로_읽는다() {
        assertThat(repository.findCycle(january).orElseThrow().collectionCycleDueAt()).isNull();
    }

    @Test
    void 없는_회차는_비어_있다() {
        assertThat(repository.findCycle(-1)).isEmpty();
    }

    @Test
    void 조직_제한이_없으면_모든_회차가_id_순서로_나온다() {
        assertThat(ours(repository.findCycles(null, null, null))).containsExactly(january, february);
    }

    @Test
    void 담당_조직이_없으면_회차_목록이_비어_있다() {
        assertThat(repository.findCycles(Set.of(), null, null)).isEmpty();
    }

    @Test
    void 조직의_원장이_제출_대상인_회차만_나온다() {
        assertThat(ours(repository.findCycles(Set.of(ownOrganization), null, null))).containsExactly(february);
    }

    @Test
    void 회차_목록은_cursor_다음부터_limit개다() {
        assertThat(repository.findCycles(null, january, 1)).extracting(CycleResponse::collectionCycleId)
                .containsExactly(february);
    }

    @Test
    void 회차의_제출_대상을_모두_읽는다() {
        List<CycleTargetResponse> targets = repository.findTargets(february, null, null, null, null);

        assertThat(targets).extracting(CycleTargetResponse::cycleTargetId).containsExactly(ownTarget, otherTarget);
        assertThat(targets.getFirst().collectionCycleId()).isEqualTo(february);
        assertThat(targets.getFirst().ledgerId()).isNotNull();
        assertThat(targets.getFirst().cycleTargetRequestedAt()).isNotNull();
    }

    @Test
    void 제출_대상은_볼_수_있는_조직으로_걸러진다() {
        assertThat(repository.findTargets(february, Set.of(ownOrganization), null, null, null))
                .extracting(CycleTargetResponse::cycleTargetId).containsExactly(ownTarget);
    }

    @Test
    void 볼_수_있는_조직이_없으면_제출_대상이_비어_있다() {
        assertThat(repository.findTargets(february, Set.of(), null, null, null)).isEmpty();
    }

    @Test
    void 제출_대상은_지정한_조직으로_걸러진다() {
        assertThat(repository.findTargets(february, null, otherOrganization, null, null))
                .extracting(CycleTargetResponse::cycleTargetId).containsExactly(otherTarget);
    }

    @Test
    void 제출_대상은_cursor_다음부터_limit개다() {
        assertThat(repository.findTargets(february, null, null, ownTarget, 1))
                .extracting(CycleTargetResponse::cycleTargetId).containsExactly(otherTarget);
        assertThat(repository.findTargets(february, null, null, null, 1))
                .extracting(CycleTargetResponse::cycleTargetId).containsExactly(ownTarget);
    }

    private List<Long> ours(List<CycleResponse> cycles) {
        return cycles.stream().map(CycleResponse::collectionCycleId)
                .filter(id -> id == january || id == february)
                .toList();
    }

    private long insertCycle(LocalDate month, OffsetDateTime dueAt, String status) {
        return jdbc.queryForObject("""
                insert into collection_cycles (collection_cycle_planning_year, collection_cycle_collection_month,
                    gap_policy_id, collection_cycle_due_at, collection_cycle_status, collection_cycle_closed_at)
                values (?, ?, ?, ?, ?, case when ? = 'CLOSED' then now() end) returning collection_cycle_id
                """, Long.class, YEAR, month, policy, dueAt, status, status);
    }

    private long insertOrganization(String key) {
        return jdbc.queryForObject("""
                insert into organizations (organization_key, organization_kind, organization_name)
                values (?, 'TEAM', ?) returning organization_id
                """, Long.class, key, key);
    }

    private long insertLedger(long organization, long template) {
        return jdbc.queryForObject("""
                insert into ledgers (organization_id, template_id, ledger_planning_year, ledger_name)
                values (?, ?, ?, 'IT') returning ledger_id
                """, Long.class, organization, template, YEAR);
    }

    private long insertTarget(long cycle, long ledger) {
        return jdbc.queryForObject("""
                insert into cycle_targets (collection_cycle_id, ledger_id) values (?, ?) returning cycle_target_id
                """, Long.class, cycle, ledger);
    }
}
