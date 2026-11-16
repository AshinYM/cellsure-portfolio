package com.g1_3.cellsure.domain.version.service;

import static java.util.stream.Collectors.toUnmodifiableSet;

import java.util.Optional;
import java.util.Set;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.user.entity.AppUser;
import com.g1_3.cellsure.domain.user.entity.OrganizationMember;
import com.g1_3.cellsure.domain.user.entity.UserRole;
import com.g1_3.cellsure.domain.user.repository.OrganizationMemberRepository;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.domain.version.entity.Ledger;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.LedgerRepository;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 원장·버전 열람 범위(FR-M8-03, 요구사항명세서 2장). 경영기획은 전체, 조직 담당자는 활성 담당 조직의 원장만 본다.
 * 사용자 확인을 대상 조회보다 먼저 해서, 미인증 요청이 대상 존재 여부를 알아내지 못하게 한다.
 */
@Service
@Transactional(readOnly = true)
public class VersionAccessService {

    private final UserQueryService userQueryService;
    private final OrganizationMemberRepository organizationMemberRepository;
    private final LedgerRepository ledgerRepository;
    private final DocumentVersionRepository documentVersionRepository;

    public VersionAccessService(UserQueryService userQueryService,
            OrganizationMemberRepository organizationMemberRepository, LedgerRepository ledgerRepository,
            DocumentVersionRepository documentVersionRepository) {
        this.userQueryService = userQueryService;
        this.organizationMemberRepository = organizationMemberRepository;
        this.ledgerRepository = ledgerRepository;
        this.documentVersionRepository = documentVersionRepository;
    }

    /** 볼 수 있는 조직 ID. 경영기획이면 비어 있다(제한 없음). */
    public Optional<Set<Long>> visibleOrganizationIds(long actorId) {
        AppUser actor = userQueryService.requireActiveUser(actorId);
        if (actor.isPlanner()) {
            return Optional.empty();
        }
        // 역할을 해제한 계정에 배정이 남아 있어도 자료는 보이지 않는다(UI-01 역할 지정 대기).
        if (actor.getRole() == UserRole.UNASSIGNED) {
            return Optional.of(Set.of());
        }
        return Optional.of(organizationMemberRepository.findByAppUserIdAndActiveTrue(actorId).stream()
                .map(OrganizationMember::getOrganizationId)
                .collect(toUnmodifiableSet()));
    }

    public void requireLedger(long actorId, long ledgerId) {
        requireVisible(visibleOrganizationIds(actorId), ledgerId);
    }

    public void requireVersion(long actorId, long documentVersionId) {
        Optional<Set<Long>> visible = visibleOrganizationIds(actorId);
        Long ledgerId = documentVersionRepository.findLedgerIdById(documentVersionId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        requireVisible(visible, ledgerId);
    }

    private void requireVisible(Optional<Set<Long>> visible, long ledgerId) {
        Ledger ledger = ledgerRepository.findById(ledgerId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        if (visible.isPresent() && !visible.get().contains(ledger.getOrganizationId())) {
            throw new BusinessException(ErrorCode.FORBIDDEN);
        }
    }
}
