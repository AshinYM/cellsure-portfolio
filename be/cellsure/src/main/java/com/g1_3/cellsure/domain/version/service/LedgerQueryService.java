package com.g1_3.cellsure.domain.version.service;

import java.util.ArrayList;
import java.util.List;
import java.util.Set;

import jakarta.persistence.criteria.Predicate;

import org.springframework.data.domain.Sort;
import org.springframework.data.jpa.domain.Specification;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.version.dto.DocumentVersionResponse;
import com.g1_3.cellsure.domain.version.dto.FileAssetResponse;
import com.g1_3.cellsure.domain.version.dto.LedgerResponse;
import com.g1_3.cellsure.domain.version.dto.LineageResponse;
import com.g1_3.cellsure.domain.version.dto.ReviewEventResponse;
import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.entity.Ledger;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.FileAssetRepository;
import com.g1_3.cellsure.domain.version.repository.LedgerRepository;
import com.g1_3.cellsure.domain.version.repository.ReviewEventRepository;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 원장 목록(API-VE-01)과 계보(API-VE-02) 조회.
 * 역할·조직 열람 범위 필터는 인증 사용자 컨텍스트(CELL-131)가 들어오면 붙인다.
 */
@Service
@Transactional(readOnly = true)
public class LedgerQueryService {

    private final LedgerRepository ledgerRepository;
    private final DocumentVersionRepository documentVersionRepository;
    private final ReviewEventRepository reviewEventRepository;
    private final FileAssetRepository fileAssetRepository;

    public LedgerQueryService(LedgerRepository ledgerRepository,
            DocumentVersionRepository documentVersionRepository, ReviewEventRepository reviewEventRepository,
            FileAssetRepository fileAssetRepository) {
        this.ledgerRepository = ledgerRepository;
        this.documentVersionRepository = documentVersionRepository;
        this.reviewEventRepository = reviewEventRepository;
        this.fileAssetRepository = fileAssetRepository;
    }

    /**
     * 커서는 마지막 항목의 ledger_id다. 기본 건수·상한이 미결(D-24)이라
     * page_size를 생략하면 임의 기본값 없이 전체를 돌려준다.
     */
    public LedgerPage list(LedgerFilter filter, Long cursor, Integer pageSize) {
        if (pageSize != null && pageSize < 1) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "page_size는 1 이상이어야 합니다.");
        }
        Specification<Ledger> spec = (root, query, cb) -> {
            List<Predicate> predicates = new ArrayList<>();
            if (filter.organizationId() != null) {
                predicates.add(cb.equal(root.get("organizationId"), filter.organizationId()));
            }
            if (filter.visibleOrganizationIds() != null) {
                // 빈 IN 절은 DB마다 다르게 해석되므로 담당 조직이 없으면 거짓 조건으로 둔다.
                predicates.add(filter.visibleOrganizationIds().isEmpty() ? cb.disjunction()
                        : root.get("organizationId").in(filter.visibleOrganizationIds()));
            }
            if (filter.templateId() != null) {
                predicates.add(cb.equal(root.get("templateId"), filter.templateId()));
            }
            if (filter.planningYear() != null) {
                predicates.add(cb.equal(root.get("planningYear"), filter.planningYear()));
            }
            if (cursor != null) {
                predicates.add(cb.greaterThan(root.get("id"), cursor));
            }
            return cb.and(predicates.toArray(Predicate[]::new));
        };
        Sort byId = Sort.by("id");

        if (pageSize == null) {
            return new LedgerPage(toResponses(ledgerRepository.findAll(spec, byId)), null);
        }
        List<Ledger> rows = ledgerRepository.findBy(spec, q -> q.sortBy(byId).limit(pageSize + 1).all());
        boolean hasNext = rows.size() > pageSize;
        List<Ledger> page = hasNext ? rows.subList(0, pageSize) : rows;
        String nextCursor = hasNext ? String.valueOf(page.getLast().getId()) : null;
        return new LedgerPage(toResponses(page), nextCursor);
    }

    public LineageResponse lineage(Long ledgerId) {
        Ledger ledger = ledgerRepository.findById(ledgerId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        List<DocumentVersion> versions = documentVersionRepository.findByLedgerIdOrderByVersionNoAsc(ledgerId);
        List<Long> versionIds = versions.stream().map(DocumentVersion::getId).toList();
        List<Long> fileAssetIds = versions.stream().map(DocumentVersion::getFileAssetId).distinct().toList();

        return new LineageResponse(
                LedgerResponse.from(ledger),
                versions.stream().map(DocumentVersionResponse::from).toList(),
                versionIds.isEmpty() ? List.of()
                        : reviewEventRepository.findByDocumentVersionIdInOrderByIdAsc(versionIds).stream()
                                .map(ReviewEventResponse::from).toList(),
                fileAssetRepository.findAllById(fileAssetIds).stream()
                        .map(FileAssetResponse::from).toList());
    }

    private static List<LedgerResponse> toResponses(List<Ledger> ledgers) {
        return ledgers.stream().map(LedgerResponse::from).toList();
    }

    /** visibleOrganizationIds: 열람 범위(FR-M8-03). null이면 제한 없음(경영기획). */
    public record LedgerFilter(Long organizationId, Long templateId, Integer planningYear,
            Set<Long> visibleOrganizationIds) {

        public LedgerFilter {
            visibleOrganizationIds = visibleOrganizationIds == null ? null : Set.copyOf(visibleOrganizationIds);
        }
    }

    public record LedgerPage(List<LedgerResponse> items, String nextCursor) {
    }
}
