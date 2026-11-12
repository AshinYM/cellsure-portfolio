package com.g1_3.cellsure.domain.gap.service;

import java.time.Clock;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.List;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.gap.entity.ComparisonKind;
import com.g1_3.cellsure.domain.gap.entity.GapCell;
import com.g1_3.cellsure.domain.gap.entity.GapComparison;
import com.g1_3.cellsure.domain.gap.repository.GapCellRepository;
import com.g1_3.cellsure.domain.gap.repository.GapComparisonRepository;
import com.g1_3.cellsure.domain.gap.repository.GapContextQueryRepository;
import com.g1_3.cellsure.domain.notification.entity.NotificationKind;
import com.g1_3.cellsure.domain.notification.service.NotificationService;
import com.g1_3.cellsure.domain.notification.service.NotificationService.NotificationTarget;
import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.entity.Ledger;
import com.g1_3.cellsure.domain.version.entity.ReviewEvent;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.LedgerRepository;
import com.g1_3.cellsure.domain.version.repository.ParsedDataQueryRepository;
import com.g1_3.cellsure.domain.version.repository.ReviewEventRepository;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 새 제출의 두 종류 갭을 계산해 저장한다(WBS 4.2.3, FR-M2-07·08·09).
 * 파싱이 끝난 뒤 내부에서 호출하며 별도 재계산 API는 없다(API-GP-01).
 * - 계획 대비: 버전에 고정한 연초 계획 승인의 수치 실행이 기준
 * - 추정 변경: 업로드 때 고정한 비교 기준 승인의 수치 실행이 기준. 검토 중 승인이 바뀌어도 그대로다(D-13)
 * 어느 비교든 기준을 넘은 셀이 있으면 책임 정·부에게 자동 Ping을 요청한다(FR-M3-01). 두 비교에 모두 걸려도
 * Ping은 수신자마다 1건이다(threshold_profile.json reporting). 발송 시점은 D-10 미결이라 계산 직후로 두었다.
 */
@Service
public class GapCalculationService {

    private static final Logger log = LoggerFactory.getLogger(GapCalculationService.class);
    static final String FULL_REVIEW = "FULL_REVIEW";

    private final DocumentVersionRepository documentVersionRepository;
    private final LedgerRepository ledgerRepository;
    private final ReviewEventRepository reviewEventRepository;
    private final ParsedDataQueryRepository parsedDataQueryRepository;
    private final GapContextQueryRepository gapContextQueryRepository;
    private final GapComparisonRepository gapComparisonRepository;
    private final GapCellRepository gapCellRepository;
    private final NotificationService notificationService;
    private final Clock clock;

    public GapCalculationService(DocumentVersionRepository documentVersionRepository,
            LedgerRepository ledgerRepository, ReviewEventRepository reviewEventRepository,
            ParsedDataQueryRepository parsedDataQueryRepository, GapContextQueryRepository gapContextQueryRepository,
            GapComparisonRepository gapComparisonRepository, GapCellRepository gapCellRepository,
            NotificationService notificationService, Clock clock) {
        this.documentVersionRepository = documentVersionRepository;
        this.ledgerRepository = ledgerRepository;
        this.reviewEventRepository = reviewEventRepository;
        this.parsedDataQueryRepository = parsedDataQueryRepository;
        this.gapContextQueryRepository = gapContextQueryRepository;
        this.gapComparisonRepository = gapComparisonRepository;
        this.gapCellRepository = gapCellRepository;
        this.notificationService = notificationService;
        this.clock = clock;
    }

    /** 같은 수치 실행으로 이미 계산했으면 저장된 결과를 그대로 돌려준다. */
    @Transactional
    public List<GapComparison> calculate(Long documentVersionId) {
        DocumentVersion version = documentVersionRepository.findById(documentVersionId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        // 같은 원장의 업로드·승인과 순서를 맞추고, 같은 실행을 두 번 계산하지 않도록 원장을 잠근다.
        Ledger ledger = ledgerRepository.findByIdForUpdate(version.getLedgerId())
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));

        // 첨부2·3은 갭을 계산하지 않는다(FR-M2-14, P 11.1).
        if (!FULL_REVIEW.equals(ledgerRepository.findTemplateWorkflowScope(ledger.getId()))) {
            return List.of();
        }
        // 갭 기준은 회차 단위다. 회차에 귀속되지 않은 버전은 계산할 기준이 없다(귀속 규칙 D-14 미결).
        if (version.getCycleTargetId() == null) {
            log.info("회차에 귀속되지 않은 버전이라 갭을 계산하지 않음: document_version_id={}", documentVersionId);
            return List.of();
        }
        Long currentRun = parsedDataQueryRepository.findLatestSucceededParseRunId(documentVersionId)
                .orElseThrow(() -> new BusinessException(ErrorCode.PROCESSING_FAILED, "성공한 파싱 결과가 없습니다."));
        List<GapComparison> existing = gapComparisonRepository.findByCurrentParseRunIdOrderByIdAsc(currentRun);
        if (!existing.isEmpty()) {
            return existing;
        }
        GapPolicy policy = gapContextQueryRepository.findPolicyForCycleTarget(version.getCycleTargetId())
                .orElseThrow(() -> new BusinessException(ErrorCode.DECISION_REQUIRED, "회차의 갭 기준이 없습니다."))
                .toPolicy();

        OffsetDateTime now = OffsetDateTime.now(clock);
        version.fixPlanBaseline(ledger.getPlanReviewEventId(), now);

        List<GapComparison> comparisons = new ArrayList<>();
        List<GapComparison> exceeding = new ArrayList<>();
        compare(ComparisonKind.PLAN_VS_CURRENT, version.getPlanBaselineReviewEventId(), version, currentRun,
                policy, now, comparisons, exceeding);
        compare(ComparisonKind.PREVIOUS_VS_CURRENT, version.getComparisonBaselineReviewEventId(), version,
                currentRun, policy, now, comparisons, exceeding);
        if (!exceeding.isEmpty()) {
            // 묶음 발송 방식이 미결이라 원인 비교는 먼저 기준을 넘은 종류 하나만 남긴다.
            notificationService.request(new NotificationTarget(version.getId(), ledger.getOrganizationId()),
                    NotificationKind.PING, null, null, exceeding.getFirst().getId(), now);
        }
        return comparisons;
    }

    /** 기준 승인이 없으면(최초 승인 전, D-01·D-11) 그 종류의 갭은 계산하지 않는다. */
    private void compare(ComparisonKind kind, Long baselineReviewEventId, DocumentVersion version, Long currentRun,
            GapPolicy policy, OffsetDateTime now, List<GapComparison> out, List<GapComparison> exceeding) {
        if (baselineReviewEventId == null) {
            return;
        }
        Long baselineRun = reviewEventRepository.findById(baselineReviewEventId)
                .map(ReviewEvent::getParseRunId)
                .orElse(null);
        if (baselineRun == null || baselineRun.equals(currentRun)) {
            return;
        }
        List<GapCellDraft> drafts = GapEngine.compare(kind,
                parsedDataQueryRepository.findCells(baselineRun, null, null),
                parsedDataQueryRepository.findCells(currentRun, null, null),
                policy);
        GapComparison comparison = gapComparisonRepository.save(GapComparison.create(version.getCycleTargetId(),
                currentRun, baselineRun, kind, GapEngine.ENGINE_VERSION, now));
        gapCellRepository.saveAll(drafts.stream().map(d -> GapCell.of(comparison.getId(), d)).toList());
        out.add(comparison);
        if (drafts.stream().anyMatch(GapCellDraft::exceedsThreshold)) {
            exceeding.add(comparison);
        }
    }
}
