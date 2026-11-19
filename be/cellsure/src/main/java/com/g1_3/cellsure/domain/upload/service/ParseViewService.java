package com.g1_3.cellsure.domain.upload.service;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.List;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.gap.repository.GapContextQueryRepository;
import com.g1_3.cellsure.domain.upload.dto.DataRowResponse;
import com.g1_3.cellsure.domain.upload.dto.GridPage;
import com.g1_3.cellsure.domain.upload.dto.GridResponse;
import com.g1_3.cellsure.domain.upload.dto.RecognitionResponse;
import com.g1_3.cellsure.domain.upload.dto.TemplateDetailResponse;
import com.g1_3.cellsure.domain.upload.dto.TemplateResponse;
import com.g1_3.cellsure.domain.upload.dto.TemplateRevisionResponse;
import com.g1_3.cellsure.domain.upload.repository.ParseViewQueryRepository;
import com.g1_3.cellsure.domain.user.entity.UserRole;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.domain.version.dto.CellResponse;
import com.g1_3.cellsure.domain.version.dto.DocumentVersionResponse;
import com.g1_3.cellsure.domain.version.dto.ParseRunResponse;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.ParsedDataQueryRepository;
import com.g1_3.cellsure.domain.version.service.VersionAccessService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 양식 설정·인식 결과·원본형 격자·셀 추적 조회(API-UP-01·02·04·05·06, FR-M1-09~12, FR-M5-01~05).
 * 파싱 결과는 버전의 열람 범위를 따른다. 조회만 하고 숫자를 고치는 경로는 두지 않는다(GR-1).
 */
@Service
@Transactional(readOnly = true)
public class ParseViewService {

    /** 인식률 소수 자리. 표시 형식은 화면이 정한다. */
    static final int RATE_SCALE = 4;

    private final ParseViewQueryRepository parseViewQueryRepository;
    private final ParsedDataQueryRepository parsedDataQueryRepository;
    private final GapContextQueryRepository gapContextQueryRepository;
    private final DocumentVersionRepository documentVersionRepository;
    private final VersionAccessService versionAccessService;
    private final UserQueryService userQueryService;

    public ParseViewService(ParseViewQueryRepository parseViewQueryRepository,
            ParsedDataQueryRepository parsedDataQueryRepository, GapContextQueryRepository gapContextQueryRepository,
            DocumentVersionRepository documentVersionRepository, VersionAccessService versionAccessService,
            UserQueryService userQueryService) {
        this.parseViewQueryRepository = parseViewQueryRepository;
        this.parsedDataQueryRepository = parsedDataQueryRepository;
        this.gapContextQueryRepository = gapContextQueryRepository;
        this.documentVersionRepository = documentVersionRepository;
        this.versionAccessService = versionAccessService;
        this.userQueryService = userQueryService;
    }

    /** API-UP-01. 양식은 조직과 무관한 설정이라 역할을 받은 사용자 모두 본다. */
    public List<TemplateResponse> templates(long actorId) {
        requireAssigned(actorId);
        return parseViewQueryRepository.findTemplates();
    }

    /** API-UP-02 */
    public TemplateDetailResponse templateDetail(long actorId, long templateId, long templateRevisionId) {
        requireAssigned(actorId);
        TemplateResponse template = parseViewQueryRepository.findTemplate(templateId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        TemplateRevisionResponse revision = parseViewQueryRepository.findTemplateRevision(templateRevisionId)
                .filter(found -> found.templateId().equals(templateId))
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        return new TemplateDetailResponse(template, revision,
                parseViewQueryRepository.findReferenceCodes(templateRevisionId));
    }

    /** API-UP-04. 처리 상태를 보여 주려고 실패한 실행도 포함한 가장 최근 실행을 쓴다. */
    public RecognitionResponse recognition(long actorId, long documentVersionId) {
        versionAccessService.requireVersion(actorId, documentVersionId);
        DocumentVersionResponse version = documentVersionRepository.findById(documentVersionId)
                .map(DocumentVersionResponse::from)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        ParseRunResponse run = parseViewQueryRepository.findLatestParseRunId(documentVersionId)
                .flatMap(parsedDataQueryRepository::findParseRun)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND, "이 버전의 파싱 실행이 없습니다."));
        return new RecognitionResponse(run, version, run.templateRevisionId(), rate(run),
                gapContextQueryRepository.findIssues(run.parseRunId()));
    }

    /**
     * API-UP-05. 행 단위로 자른다. 기본 쪽 크기·상한은 D-24 미결이라 생략하면 한 번에 모두 준다.
     * 커서는 직전 쪽의 마지막 data_row_id다.
     */
    public GridPage grid(long actorId, long parseRunId, Long versionSheetId, Long cursor, Integer pageSize) {
        if (pageSize != null && pageSize < 1) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "page_size는 1 이상이어야 합니다.");
        }
        ParseRunResponse run = requireVisibleRun(actorId, parseRunId);
        List<DataRowResponse> fetched = parseViewQueryRepository.findRows(parseRunId, versionSheetId, cursor,
                pageSize == null ? null : pageSize + 1);
        boolean hasMore = pageSize != null && fetched.size() > pageSize;
        List<DataRowResponse> rows = hasMore ? fetched.subList(0, pageSize) : fetched;
        List<CellResponse> cells = parseViewQueryRepository.findCellsOfRows(parseRunId,
                rows.stream().map(DataRowResponse::dataRowId).toList());
        GridResponse grid = new GridResponse(run.documentVersionId(), parseRunId,
                parseViewQueryRepository.findSheets(parseRunId, versionSheetId), rows, cells);
        return new GridPage(grid, hasMore ? rows.getLast().dataRowId() : null);
    }

    /** API-UP-06. 셀 하나와 그 행·시트로 원천 위치(파일·시트·셀)를 되짚는다(FR-M1-13). */
    public GridResponse cell(long actorId, long cellValueId) {
        CellResponse cell = parseViewQueryRepository.findCell(cellValueId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        ParseRunResponse run = requireVisibleRun(actorId, cell.parseRunId());
        DataRowResponse row = parseViewQueryRepository.findRow(cell.dataRowId())
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        return new GridResponse(run.documentVersionId(), run.parseRunId(),
                parseViewQueryRepository.findSheets(run.parseRunId(), row.versionSheetId()), List.of(row),
                List.of(cell));
    }

    private ParseRunResponse requireVisibleRun(long actorId, long parseRunId) {
        ParseRunResponse run = parsedDataQueryRepository.findParseRun(parseRunId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        versionAccessService.requireVersion(actorId, run.documentVersionId());
        return run;
    }

    /**
     * 인식률 = BE가 조직·계정·기간·단위를 확정한 후보 칸 / 후보 칸(D-08, AI/Data 11/19). 후보는 판독 대상 월 금액 칸이며
     * 추정 머리글 블록(OpEx '27년 추정)은 빼고, 줄 키가 있는 빈 줄은 넣는다(WorkbookParser). 후보가 없으면 null이다.
     */
    private static BigDecimal rate(ParseRunResponse run) {
        if (run.parseRunCandidateCellCount() == 0) {
            return null;
        }
        return BigDecimal.valueOf(run.parseRunRecognizedCellCount())
                .divide(BigDecimal.valueOf(run.parseRunCandidateCellCount()), RATE_SCALE, RoundingMode.HALF_UP);
    }

    private void requireAssigned(long actorId) {
        if (userQueryService.requireActiveUser(actorId).getRole() == UserRole.UNASSIGNED) {
            throw new BusinessException(ErrorCode.FORBIDDEN, "역할을 지정받은 뒤에 볼 수 있습니다.");
        }
    }
}
