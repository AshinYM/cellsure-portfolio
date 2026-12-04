package com.g1_3.cellsure.domain.gap.service;

import java.time.Clock;
import java.time.OffsetDateTime;
import java.time.YearMonth;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Optional;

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
import com.g1_3.cellsure.domain.parse.repository.ParseResultRepository;
import com.g1_3.cellsure.domain.parse.model.ParseWarningCode;
import com.g1_3.cellsure.domain.parse.repository.ParseResultRepository.ConfirmedValueChange;
import com.g1_3.cellsure.domain.parse.repository.ParseResultRepository.NewParseIssue;
import com.g1_3.cellsure.domain.version.dto.CellResponse;
import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.entity.Ledger;
import com.g1_3.cellsure.domain.version.entity.ReviewEvent;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.LedgerRepository;
import com.g1_3.cellsure.domain.version.repository.ParsedDataQueryRepository;
import com.g1_3.cellsure.domain.version.repository.ReviewEventRepository;
import com.g1_3.cellsure.domain.version.service.ComparableCell;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 새 제출의 두 종류 갭을 계산해 저장한다(WBS 4.2.3, FR-M2-07·08·09).
 * 파싱이 끝난 뒤 내부에서 호출하며 별도 재계산 API는 없다(API-GP-01).
 * - 계획 대비: 버전에 고정한 연초 계획 승인의 수치 실행이 기준
 * - 추정 변경: 업로드 때 고정한 비교 기준 승인의 수치 실행이 기준. 검토 중 승인이 바뀌어도 그대로다(D-13)
 * 어느 비교든 기준을 넘은 셀이 있으면 책임 정·부에게 자동 Ping을 요청한다(FR-M3-01). 두 비교에 모두 걸려도
 * Ping은 수신자마다 1건이다(threshold_profile.json reporting). 발송 시점은 D-10 미결이라 계산 직후로 두었다.
 * 현재 반영 승인본 대비 확정 계획·마감 실적 변동은 확인 필요(parse_issues)로 남긴다(CELL-89).
 * 업로드를 막는 변동은 업로드 때 ConfirmedValueGuard가 먼저 거르므로, 여기 남는 것은 재개한 과거 회차의 회차 월 이후 실적 변동이다.
 */
@Service
public class GapCalculationService {

    private static final Logger log = LoggerFactory.getLogger(GapCalculationService.class);
    static final String FULL_REVIEW = "FULL_REVIEW";
    static final String DETAIL_MESSAGE = "message";
    private static final String WARNING = "WARNING";

    private final DocumentVersionRepository documentVersionRepository;
    private final LedgerRepository ledgerRepository;
    private final ReviewEventRepository reviewEventRepository;
    private final ParsedDataQueryRepository parsedDataQueryRepository;
    private final GapContextQueryRepository gapContextQueryRepository;
    private final GapComparisonRepository gapComparisonRepository;
    private final GapCellRepository gapCellRepository;
    private final NotificationService notificationService;
    private final ParseResultRepository parseResultRepository;
    private final Clock clock;

    public GapCalculationService(DocumentVersionRepository documentVersionRepository,
            LedgerRepository ledgerRepository, ReviewEventRepository reviewEventRepository,
            ParsedDataQueryRepository parsedDataQueryRepository, GapContextQueryRepository gapContextQueryRepository,
            GapComparisonRepository gapComparisonRepository, GapCellRepository gapCellRepository,
            NotificationService notificationService, ParseResultRepository parseResultRepository, Clock clock) {
        this.documentVersionRepository = documentVersionRepository;
        this.ledgerRepository = ledgerRepository;
        this.reviewEventRepository = reviewEventRepository;
        this.parsedDataQueryRepository = parsedDataQueryRepository;
        this.gapContextQueryRepository = gapContextQueryRepository;
        this.gapComparisonRepository = gapComparisonRepository;
        this.gapCellRepository = gapCellRepository;
        this.notificationService = notificationService;
        this.parseResultRepository = parseResultRepository;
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
        // 갭 기준은 회차 단위다. 회차에 귀속되지 않은 버전(첨부1 기준선 업로드)은 계산할 기준이 없다(귀속 규칙은 11/25 확정, UploadService.checkAttribution).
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

        List<ComparableCell> currentCells = cells(currentRun);
        List<GapComparison> comparisons = new ArrayList<>();
        List<GapComparison> exceeding = new ArrayList<>();
        Long planRun = baselineRun(version.getPlanBaselineReviewEventId(), currentRun);
        if (planRun != null) {
            compare(ComparisonKind.PLAN_VS_CURRENT, version, planRun, cells(planRun), currentRun, currentCells,
                    policy, now, comparisons, exceeding);
        }
        Long previousRun = baselineRun(version.getComparisonBaselineReviewEventId(), currentRun);
        if (previousRun != null) {
            compare(ComparisonKind.PREVIOUS_VS_CURRENT, version, previousRun, cells(previousRun), currentRun,
                    currentCells, policy, now, comparisons, exceeding);
        }
        flagAgainstConfirmed(ledger, currentRun, currentCells);
        if (!exceeding.isEmpty()) {
            requestAutoPing(version, ledger, exceeding.getFirst(), now);
        }
        return comparisons;
    }

    /** 묶음 발송 방식이 미결이라 원인 비교는 먼저 기준을 넘은 종류 하나만 남긴다. */
    private void requestAutoPing(DocumentVersion version, Ledger ledger, GapComparison firstExceeding,
            OffsetDateTime now) {
        var requested = notificationService.request(new NotificationTarget(version.getId(), ledger.getOrganizationId()),
                NotificationKind.PING, null, null, firstExceeding.getId(), now);
        if (requested.notifications().isEmpty()) {
            // 수동 Ping은 400으로 알리지만 업로드는 실패시킬 수 없어 남기기만 한다(UI-15 수신 설정 확인).
            log.warn("Ping을 받을 책임 정·부가 없어 자동 Ping을 보내지 않음: document_version_id={}, organization_id={}",
                    version.getId(), ledger.getOrganizationId());
        }
    }

    /** 기준 승인의 수치 실행. 기준 승인이 없거나(최초 승인 전, D-01·D-11) 같은 실행이면 null이라 비교하지 않는다. */
    private Long baselineRun(Long baselineReviewEventId, Long currentRun) {
        if (baselineReviewEventId == null) {
            return null;
        }
        Long baselineRun = reviewEventRepository.findById(baselineReviewEventId)
                .map(ReviewEvent::getParseRunId)
                .orElse(null);
        return baselineRun == null || baselineRun.equals(currentRun) ? null : baselineRun;
    }

    /** 현재 반영 승인본과 비교해 확정값 변동·실적 경계 후퇴를 확인 필요로 남긴다. 승인본이 없으면 하지 않는다. */
    private void flagAgainstConfirmed(Ledger ledger, Long currentRun, List<ComparableCell> currentCells) {
        Long confirmedRun = baselineRun(ledger.getCurrentReviewEventId(), currentRun);
        if (confirmedRun == null) {
            return;
        }
        List<ComparableCell> confirmedCells = cells(confirmedRun);
        flagConfirmedValueChanges(currentRun, confirmedRun, confirmedCells, currentCells);
        flagActualBoundaryBehind(currentRun, confirmedCells, currentCells);
    }

    private List<ComparableCell> cells(Long parseRunId) {
        return parsedDataQueryRepository.findCells(parseRunId, null, null);
    }

    private void flagConfirmedValueChanges(Long currentRun, Long baselineRun, List<ComparableCell> baselineCells,
            List<ComparableCell> currentCells) {
        List<ConfirmedValueChange> changes = ConfirmedValueCheck.compare(baselineCells, currentCells).stream()
                .map(GapCalculationService::toIssue)
                .toList();
        if (!changes.isEmpty()) {
            parseResultRepository.insertConfirmedValueChanges(currentRun, baselineRun, changes);
        }
    }

    /**
     * 새 파일의 마감 실적 마지막 월이 현재 반영 승인본보다 앞서면 파일 단위로 확인 필요를 남긴다(12/3 QA).
     * 과거 월 파일을 올렸거나 자동 판독이 답안지 머리글의 이전 월을 읽은 경우다. 막을지 여부는 PM 결정 전이라 경고만 한다.
     * 회차 월과의 대조는 경계 월 충돌 규칙(D-18)이 정해지지 않아 하지 않는다.
     */
    private void flagActualBoundaryBehind(Long currentRun, List<ComparableCell> confirmedCells,
            List<ComparableCell> currentCells) {
        Optional<YearMonth> approved = ConfirmedValueCheck.lastActualMonth(confirmedCells);
        Optional<YearMonth> uploaded = ConfirmedValueCheck.lastActualMonth(currentCells);
        if (approved.isEmpty() || uploaded.isEmpty() || !uploaded.get().isBefore(approved.get())) {
            return;
        }
        YearMonth from = uploaded.get().plusMonths(1);
        String demoted = from.equals(approved.get()) ? from.toString() : from + "~" + approved.get();
        parseResultRepository.insertParseIssues(currentRun, List.of(new NewParseIssue(null, null,
                ParseWarningCode.BOUNDARY_MISMATCH.name(), WARNING, Map.of(
                        DETAIL_MESSAGE, "마감 실적이 " + uploaded.get() + "까지만 있어 현재 승인본(" + approved.get()
                                + "까지 실적)보다 앞섭니다. " + demoted + "는 추정으로 읽었습니다. 파일의 해당월과 답안지 실적·추정 머리글을 확인해 주세요.",
                        "approved_actual_through", approved.get().toString(),
                        "uploaded_actual_through", uploaded.get().toString()))));
    }

    private static ConfirmedValueChange toIssue(ConfirmedValueCheck.Change change) {
        CellResponse current = change.current();
        return new ConfirmedValueChange(current.dataRowId(), current.cellValueSourceCell(), Map.of(
                DETAIL_MESSAGE, ConfirmedValueCheck.message(change),
                "period", YearMonth.from(current.cellValuePeriodStart()).toString(),
                "baseline_value", ConfirmedValueCheck.plain(change.baseline().cellValueNormalizedValue()),
                "current_value", ConfirmedValueCheck.plain(current.cellValueNormalizedValue())));
    }

    private void compare(ComparisonKind kind, DocumentVersion version, Long baselineRun,
            List<ComparableCell> baselineCells, Long currentRun, List<ComparableCell> currentCells, GapPolicy policy,
            OffsetDateTime now, List<GapComparison> out, List<GapComparison> exceeding) {
        List<GapCellDraft> drafts = GapEngine.compare(kind, baselineCells, currentCells, policy);
        GapComparison comparison = gapComparisonRepository.save(GapComparison.create(version.getCycleTargetId(),
                currentRun, baselineRun, kind, GapEngine.ENGINE_VERSION, now));
        gapCellRepository.saveAll(drafts.stream().map(d -> GapCell.of(comparison.getId(), d)).toList());
        out.add(comparison);
        if (drafts.stream().anyMatch(GapCellDraft::exceedsThreshold)) {
            exceeding.add(comparison);
        }
    }
}
