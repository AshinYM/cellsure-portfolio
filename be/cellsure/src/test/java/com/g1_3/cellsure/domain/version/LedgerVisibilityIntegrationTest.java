package com.g1_3.cellsure.domain.version;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.Set;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.version.dto.LedgerResponse;
import com.g1_3.cellsure.domain.version.service.LedgerQueryService;
import com.g1_3.cellsure.domain.version.service.LedgerQueryService.LedgerFilter;

/** 원장 목록의 열람 범위 조건(IN·빈 조건)이 실제 DB 쿼리로 맞게 걸러지는지 본다. 테스트가 끝나면 롤백된다. */
@SpringBootTest
@Transactional
class LedgerVisibilityIntegrationTest {

    static final int YEAR = 2099;

    @Autowired
    JdbcTemplate jdbc;

    @Autowired
    LedgerQueryService ledgerQueryService;

    long ownOrganization;
    long ownLedger;
    long otherLedger;

    @BeforeEach
    void setUp() {
        long template = jdbc.queryForObject("""
                insert into templates (template_key, template_name, template_subject_kind, template_workflow_scope)
                values ('IT-VIS-TPL', 'IT', 'TEAM', 'FULL_REVIEW') returning template_id
                """, Long.class);
        ownOrganization = insertOrganization("IT-VIS-OWN");
        ownLedger = insertLedger(ownOrganization, template);
        otherLedger = insertLedger(insertOrganization("IT-VIS-OTHER"), template);
    }

    @Test
    void 볼_수_있는_조직의_원장만_나온다() {
        assertThat(ledgerIds(Set.of(ownOrganization))).containsExactly(ownLedger);
    }

    @Test
    void 담당_조직이_없으면_빈_목록이다() {
        assertThat(ledgerIds(Set.of())).isEmpty();
    }

    @Test
    void 제한이_없으면_모든_원장이_나온다() {
        assertThat(ledgerIds(null)).containsExactlyInAnyOrder(ownLedger, otherLedger);
    }

    private Iterable<Long> ledgerIds(Set<Long> visible) {
        return ledgerQueryService.list(new LedgerFilter(null, null, YEAR, visible), null, null).items().stream()
                .map(LedgerResponse::ledgerId)
                .toList();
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
}
