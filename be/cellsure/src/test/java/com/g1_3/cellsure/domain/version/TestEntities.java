package com.g1_3.cellsure.domain.version;

import java.time.OffsetDateTime;

import org.springframework.test.util.ReflectionTestUtils;

import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.entity.Ledger;
import com.g1_3.cellsure.domain.version.entity.WorkflowStatus;

/** DB 없이 단위 테스트에서 쓰는 엔티티. ID처럼 DB가 채우는 값은 리플렉션으로 넣는다. */
final class TestEntities {

    static final OffsetDateTime AT = OffsetDateTime.parse("2026-11-12T09:00:00+09:00");

    private TestEntities() {
    }

    static Ledger ledger(long id, long templateId, Long currentReviewEventId) {
        Ledger ledger = newInstance(Ledger.class);
        ReflectionTestUtils.setField(ledger, "id", id);
        ReflectionTestUtils.setField(ledger, "templateId", templateId);
        ReflectionTestUtils.setField(ledger, "currentReviewEventId", currentReviewEventId);
        return ledger;
    }

    static DocumentVersion version(long id, long ledgerId, int versionNo, WorkflowStatus status, long uploaderId) {
        DocumentVersion version = DocumentVersion.create(ledgerId, 1L, null, versionNo, null, null, "", null, status,
                uploaderId, AT);
        ReflectionTestUtils.setField(version, "id", id);
        return version;
    }

    private static <T> T newInstance(Class<T> type) {
        try {
            var constructor = type.getDeclaredConstructor();
            constructor.setAccessible(true);
            return constructor.newInstance();
        } catch (ReflectiveOperationException e) {
            throw new IllegalStateException(e);
        }
    }
}
