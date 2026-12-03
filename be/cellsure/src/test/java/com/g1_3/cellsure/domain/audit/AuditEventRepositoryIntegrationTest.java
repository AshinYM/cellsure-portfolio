package com.g1_3.cellsure.domain.audit;

import static org.assertj.core.api.Assertions.assertThat;

import java.time.OffsetDateTime;
import java.util.List;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.audit.entity.AuditEvent;
import com.g1_3.cellsure.domain.audit.repository.AuditEventRepository;

/**
 * 설정 변경 이력(QA #9, UI-15 (D))이 고른 종류의 감사 기록만 읽는지 실제 DB로 확인한다. 테스트가 끝나면 롤백된다.
 * 개발 DB에 다른 기록이 있을 수 있어 이 테스트가 만든 대상 키만 골라 비교한다.
 */
@SpringBootTest
@Transactional
class AuditEventRepositoryIntegrationTest {

    static final OffsetDateTime AT = OffsetDateTime.parse("2099-01-01T00:00:00Z");

    @Autowired
    AuditEventRepository repository;

    @Test
    void 고른_종류의_감사_기록만_id_순으로_읽는다() {
        repository.save(AuditEvent.record(null, "GAP_POLICY_REVISED", "GAP_POLICY", "it-audit-1", AT));
        repository.save(AuditEvent.record(null, "PLANNING_YEAR_OPENED", "PLANNING_YEAR", "it-audit-2", AT));
        repository.save(AuditEvent.record(null, "PING_SETTINGS_UPDATED", "COLLECTION_CYCLE", "it-audit-3", AT));

        List<String> keys = repository.findByActionInOrderByIdAsc(List.of("GAP_POLICY_REVISED", "PING_SETTINGS_UPDATED"))
                .stream().map(AuditEvent::getTargetKey).filter(key -> key.startsWith("it-audit-")).toList();

        assertThat(keys).containsExactly("it-audit-1", "it-audit-3");
    }
}
