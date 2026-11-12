package com.g1_3.cellsure.domain.reason;

import java.math.BigDecimal;
import java.time.OffsetDateTime;

import org.springframework.beans.BeanUtils;
import org.springframework.test.util.ReflectionTestUtils;

import com.g1_3.cellsure.domain.gap.entity.ComparisonKind;
import com.g1_3.cellsure.domain.reason.entity.GapReason;
import com.g1_3.cellsure.domain.reason.entity.ReasonKind;
import com.g1_3.cellsure.domain.reason.entity.ReasonRevision;
import com.g1_3.cellsure.domain.reason.service.ReasonCell;
import com.g1_3.cellsure.domain.user.entity.AppUser;
import com.g1_3.cellsure.domain.user.entity.MemberResponsibility;
import com.g1_3.cellsure.domain.user.entity.OrganizationMember;
import com.g1_3.cellsure.domain.user.entity.UserRole;
import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.entity.Ledger;
import com.g1_3.cellsure.domain.version.entity.WorkflowStatus;

/** DB 없이 단위 테스트에서 쓰는 엔티티. ID처럼 DB가 채우는 값은 리플렉션으로 넣는다. */
final class ReasonFixtures {

    static final OffsetDateTime AT = OffsetDateTime.parse("2026-11-12T09:00:00+09:00");

    private ReasonFixtures() {
    }

    static Ledger ledger(long id, long organizationId) {
        Ledger ledger = BeanUtils.instantiateClass(Ledger.class);
        ReflectionTestUtils.setField(ledger, "id", id);
        ReflectionTestUtils.setField(ledger, "organizationId", organizationId);
        return ledger;
    }

    static DocumentVersion version(long id, long ledgerId, WorkflowStatus status) {
        DocumentVersion version = DocumentVersion.create(ledgerId, 1L, 70L, 3, 22L, 501L, "", null, status, 7L, AT);
        ReflectionTestUtils.setField(version, "id", id);
        return version;
    }

    static AppUser user(long id, UserRole role) {
        AppUser user = BeanUtils.instantiateClass(AppUser.class);
        ReflectionTestUtils.setField(user, "id", id);
        ReflectionTestUtils.setField(user, "role", role);
        ReflectionTestUtils.setField(user, "active", true);
        return user;
    }

    static OrganizationMember member(long organizationId, long appUserId) {
        return OrganizationMember.create(organizationId, appUserId, MemberResponsibility.PRIMARY, true, AT);
    }

    static GapReason reason(long id, long documentVersionId) {
        GapReason reason = GapReason.create(documentVersionId, 7L, AT);
        ReflectionTestUtils.setField(reason, "id", id);
        return reason;
    }

    static ReasonRevision revision(long id, long gapReasonId, int revisionNo, ReasonKind kind) {
        ReasonRevision revision = ReasonRevision.original(gapReasonId, revisionNo, "소명 " + revisionNo, 7L, AT);
        ReflectionTestUtils.setField(revision, "id", id);
        ReflectionTestUtils.setField(revision, "reasonKind", kind);
        return revision;
    }

    static ReasonCell cell(long gapCellId, long documentVersionId, ComparisonKind kind, boolean exceeds,
            String delta, String account) {
        return new ReasonCell(gapCellId, documentVersionId, kind, exceeds, delta == null ? null : new BigDecimal(delta),
                account, "KRW_THOUSAND");
    }
}
