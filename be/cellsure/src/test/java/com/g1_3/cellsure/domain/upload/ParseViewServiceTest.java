package com.g1_3.cellsure.domain.upload;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.BDDMockito.given;
import static org.mockito.BDDMockito.willThrow;
import static org.mockito.Mockito.lenient;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;

import java.math.BigDecimal;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Optional;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.beans.BeanUtils;
import org.springframework.test.util.ReflectionTestUtils;

import com.g1_3.cellsure.domain.gap.dto.ParseIssueResponse;
import com.g1_3.cellsure.domain.gap.repository.GapContextQueryRepository;
import com.g1_3.cellsure.domain.upload.dto.DataRowResponse;
import com.g1_3.cellsure.domain.upload.dto.GridPage;
import com.g1_3.cellsure.domain.upload.dto.RecognitionResponse;
import com.g1_3.cellsure.domain.upload.dto.SheetResponse;
import com.g1_3.cellsure.domain.upload.dto.TemplateDetailResponse;
import com.g1_3.cellsure.domain.upload.dto.TemplateResponse;
import com.g1_3.cellsure.domain.upload.dto.TemplateRevisionResponse;
import com.g1_3.cellsure.domain.upload.repository.ParseViewQueryRepository;
import com.g1_3.cellsure.domain.upload.service.ParseViewService;
import com.g1_3.cellsure.domain.user.entity.AppUser;
import com.g1_3.cellsure.domain.user.entity.UserRole;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.domain.version.dto.CellResponse;
import com.g1_3.cellsure.domain.version.dto.ParseRunResponse;
import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.entity.WorkflowStatus;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.ParsedDataQueryRepository;
import com.g1_3.cellsure.domain.version.service.VersionAccessService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

@ExtendWith(MockitoExtension.class)
class ParseViewServiceTest {

    static final long ACTOR = 7L;
    static final long VERSION_ID = 23L;
    static final long PARSE_RUN_ID = 61L;
    static final long SHEET_ID = 80L;
    static final OffsetDateTime AT = OffsetDateTime.parse("2026-11-16T09:00:00+09:00");

    @Mock ParseViewQueryRepository parseViewQueryRepository;
    @Mock ParsedDataQueryRepository parsedDataQueryRepository;
    @Mock GapContextQueryRepository gapContextQueryRepository;
    @Mock DocumentVersionRepository documentVersionRepository;
    @Mock VersionAccessService versionAccessService;
    @Mock UserQueryService userQueryService;

    ParseViewService service;

    @BeforeEach
    void setUp() {
        service = new ParseViewService(parseViewQueryRepository, parsedDataQueryRepository, gapContextQueryRepository,
                documentVersionRepository, versionAccessService, userQueryService);
        lenient().when(userQueryService.requireActiveUser(ACTOR)).thenReturn(user(UserRole.ORG_MEMBER));
        lenient().when(parsedDataQueryRepository.findParseRun(PARSE_RUN_ID)).thenReturn(Optional.of(run(120, 118)));
        DocumentVersion version = DocumentVersion.create(10L, 900L, null, 1, null, null, "", 3,
                WorkflowStatus.PENDING_REVIEW, ACTOR, AT);
        ReflectionTestUtils.setField(version, "id", VERSION_ID);
        lenient().when(documentVersionRepository.findById(VERSION_ID)).thenReturn(Optional.of(version));
    }

    @Test
    void 역할을_받은_사용자는_양식_목록을_본다() {
        given(parseViewQueryRepository.findTemplates()).willReturn(List.of(template(3L)));

        assertThat(service.templates(ACTOR)).extracting(TemplateResponse::templateId).containsExactly(3L);
    }

    @Test
    void 역할_미지정_사용자는_양식_목록을_보지_못한다() {
        given(userQueryService.requireActiveUser(ACTOR)).willReturn(user(UserRole.UNASSIGNED));

        assertError(() -> service.templates(ACTOR), ErrorCode.FORBIDDEN);
    }

    @Test
    void 양식_개정은_양식_코드표와_함께_돌려준다() {
        given(parseViewQueryRepository.findTemplate(3L)).willReturn(Optional.of(template(3L)));
        given(parseViewQueryRepository.findTemplateRevision(31L)).willReturn(Optional.of(revision(31L, 3L)));
        given(parseViewQueryRepository.findReferenceCodes(31L)).willReturn(List.of());

        TemplateDetailResponse detail = service.templateDetail(ACTOR, 3L, 31L);

        assertThat(detail.template().templateId()).isEqualTo(3L);
        assertThat(detail.revision().templateRevisionId()).isEqualTo(31L);
        assertThat(detail.referenceCodes()).isEmpty();
    }

    @Test
    void 다른_양식의_개정을_요청하면_404다() {
        given(parseViewQueryRepository.findTemplate(3L)).willReturn(Optional.of(template(3L)));
        given(parseViewQueryRepository.findTemplateRevision(31L)).willReturn(Optional.of(revision(31L, 4L)));

        assertError(() -> service.templateDetail(ACTOR, 3L, 31L), ErrorCode.NOT_FOUND);
    }

    @Test
    void 인식_결과는_최근_실행의_인식률과_확인_필요_목록을_돌려준다() {
        given(parseViewQueryRepository.findLatestParseRunId(VERSION_ID)).willReturn(Optional.of(PARSE_RUN_ID));
        ParseIssueResponse issue = new ParseIssueResponse(1L, PARSE_RUN_ID, SHEET_ID, "F12", "코드", "WARNING", null,
                null);
        given(gapContextQueryRepository.findIssues(PARSE_RUN_ID)).willReturn(List.of(issue));

        RecognitionResponse recognition = service.recognition(ACTOR, VERSION_ID);

        verify(versionAccessService).requireVersion(ACTOR, VERSION_ID);
        assertThat(recognition.parseRun().parseRunId()).isEqualTo(PARSE_RUN_ID);
        assertThat(recognition.version().documentVersionId()).isEqualTo(VERSION_ID);
        assertThat(recognition.templateRevisionId()).isEqualTo(31L);
        assertThat(recognition.recognitionRate()).isEqualByComparingTo(new BigDecimal("0.9833"));
        assertThat(recognition.issues()).containsExactly(issue);
    }

    @Test
    void 후보_칸이_없으면_인식률은_null이다() {
        given(parseViewQueryRepository.findLatestParseRunId(VERSION_ID)).willReturn(Optional.of(PARSE_RUN_ID));
        given(parsedDataQueryRepository.findParseRun(PARSE_RUN_ID)).willReturn(Optional.of(run(0, 0)));

        assertThat(service.recognition(ACTOR, VERSION_ID).recognitionRate()).isNull();
    }

    @Test
    void 볼_수_없는_버전의_인식_결과는_거부한다() {
        willThrow(new BusinessException(ErrorCode.FORBIDDEN)).given(versionAccessService).requireVersion(ACTOR,
                VERSION_ID);

        assertError(() -> service.recognition(ACTOR, VERSION_ID), ErrorCode.FORBIDDEN);
        verify(parseViewQueryRepository, never()).findLatestParseRunId(anyLong());
    }

    @Test
    void 격자는_행_단위로_자르고_더_있으면_마지막_행_ID를_다음_커서로_준다() {
        given(parseViewQueryRepository.findSheets(PARSE_RUN_ID, null)).willReturn(List.of(sheet()));
        given(parseViewQueryRepository.findRows(PARSE_RUN_ID, null, null, 3))
                .willReturn(List.of(row(101L), row(102L), row(103L)));
        given(parseViewQueryRepository.findCellsOfRows(PARSE_RUN_ID, List.of(101L, 102L)))
                .willReturn(List.of(cell(501L, 101L)));

        GridPage page = service.grid(ACTOR, PARSE_RUN_ID, null, null, 2);

        verify(versionAccessService).requireVersion(ACTOR, VERSION_ID);
        assertThat(page.grid().documentVersionId()).isEqualTo(VERSION_ID);
        assertThat(page.grid().rows()).extracting(DataRowResponse::dataRowId).containsExactly(101L, 102L);
        assertThat(page.grid().cells()).extracting(CellResponse::cellValueId).containsExactly(501L);
        assertThat(page.nextCursor()).isEqualTo(102L);
    }

    @Test
    void 쪽_크기를_생략하면_한_번에_모두_주고_다음_커서는_없다() {
        given(parseViewQueryRepository.findSheets(PARSE_RUN_ID, SHEET_ID)).willReturn(List.of(sheet()));
        given(parseViewQueryRepository.findRows(PARSE_RUN_ID, SHEET_ID, 100L, null)).willReturn(List.of(row(101L)));
        given(parseViewQueryRepository.findCellsOfRows(PARSE_RUN_ID, List.of(101L))).willReturn(List.of());

        GridPage page = service.grid(ACTOR, PARSE_RUN_ID, SHEET_ID, 100L, null);

        assertThat(page.nextCursor()).isNull();
    }

    @Test
    void 쪽_크기가_1보다_작으면_잘못된_요청이다() {
        assertError(() -> service.grid(ACTOR, PARSE_RUN_ID, null, null, 0), ErrorCode.INVALID_REQUEST);
    }

    @Test
    void 없는_실행의_격자는_404다() {
        given(parsedDataQueryRepository.findParseRun(999L)).willReturn(Optional.empty());

        assertError(() -> service.grid(ACTOR, 999L, null, null, null), ErrorCode.NOT_FOUND);
    }

    @Test
    void 셀_추적은_그_셀과_행_시트를_원본_위치와_함께_돌려준다() {
        given(parseViewQueryRepository.findCell(501L)).willReturn(Optional.of(cell(501L, 101L)));
        given(parseViewQueryRepository.findRow(101L)).willReturn(Optional.of(row(101L)));
        given(parseViewQueryRepository.findSheets(PARSE_RUN_ID, SHEET_ID)).willReturn(List.of(sheet()));

        var trace = service.cell(ACTOR, 501L);

        verify(versionAccessService).requireVersion(ACTOR, VERSION_ID);
        assertThat(trace.cells()).extracting(CellResponse::cellValueSourceCell).containsExactly("F12");
        assertThat(trace.rows()).extracting(DataRowResponse::dataRowSourceRow).containsExactly(12);
        assertThat(trace.sheets()).extracting(SheetResponse::versionSheetSheetName).containsExactly("OpEx");
    }

    private static void assertError(org.assertj.core.api.ThrowableAssert.ThrowingCallable call, ErrorCode code) {
        assertThatThrownBy(call).isInstanceOfSatisfying(BusinessException.class,
                e -> assertThat(e.getErrorCode()).isEqualTo(code));
    }

    private static AppUser user(UserRole role) {
        AppUser user = BeanUtils.instantiateClass(AppUser.class);
        ReflectionTestUtils.setField(user, "id", ACTOR);
        ReflectionTestUtils.setField(user, "role", role);
        ReflectionTestUtils.setField(user, "active", true);
        return user;
    }

    private static TemplateResponse template(long id) {
        return new TemplateResponse(id, "ATTACHMENT_1", "첨부1", "TEAM", true, "FULL_REVIEW", AT, 1);
    }

    private static TemplateRevisionResponse revision(long id, long templateId) {
        return new TemplateRevisionResponse(id, templateId, 1, null, "CONFIRMED", 8L, AT, null, 8L, AT);
    }

    private static ParseRunResponse run(int candidates, int recognized) {
        return new ParseRunResponse(PARSE_RUN_ID, VERSION_ID, 31L, "workbook-parser/1", "SUCCEEDED", candidates,
                recognized, AT, AT);
    }

    private static SheetResponse sheet() {
        return new SheetResponse(SHEET_ID, PARSE_RUN_ID, "OpEx", 1, "DETAIL", null);
    }

    private static DataRowResponse row(long id) {
        return new DataRowResponse(id, PARSE_RUN_ID, SHEET_ID, 5L, 12, "K-" + id, "광고비", null, "DETAIL", null, null);
    }

    private static CellResponse cell(long id, long rowId) {
        return new CellResponse(id, PARSE_RUN_ID, rowId, "F12", null, null, "MONTH", "ESTIMATE", "AMOUNT",
                "KRW_THOUSAND", new BigDecimal("25000"), "25,000", BigDecimal.ONE, "RECOGNIZED");
    }
}
