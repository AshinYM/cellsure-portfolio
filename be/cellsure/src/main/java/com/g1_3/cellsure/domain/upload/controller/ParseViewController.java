package com.g1_3.cellsure.domain.upload.controller;

import java.util.List;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.g1_3.cellsure.domain.upload.dto.GridPage;
import com.g1_3.cellsure.domain.upload.dto.GridResponse;
import com.g1_3.cellsure.domain.upload.dto.RecognitionResponse;
import com.g1_3.cellsure.domain.upload.dto.TemplateDetailResponse;
import com.g1_3.cellsure.domain.upload.dto.TemplateResponse;
import com.g1_3.cellsure.domain.upload.service.ParseViewService;
import com.g1_3.cellsure.global.auth.CurrentUserId;
import com.g1_3.cellsure.global.response.ApiResponse;

@RestController
@RequestMapping("/api/v1")
public class ParseViewController {

    private final ParseViewService parseViewService;

    public ParseViewController(ParseViewService parseViewService) {
        this.parseViewService = parseViewService;
    }

    /** API-UP-01 양식 목록·MVP 처리 범위 */
    @GetMapping("/templates")
    public ApiResponse<List<TemplateResponse>> templates(@CurrentUserId Long userId) {
        return ApiResponse.ok(parseViewService.templates(userId));
    }

    /** API-UP-02 적용 양식 설정 개정·코드표 조회 */
    @GetMapping("/templates/{templateId}/revisions/{templateRevisionId}")
    public ApiResponse<TemplateDetailResponse> templateDetail(@PathVariable Long templateId,
            @PathVariable Long templateRevisionId, @CurrentUserId Long userId) {
        return ApiResponse.ok(parseViewService.templateDetail(userId, templateId, templateRevisionId));
    }

    /** API-UP-04 처리 상태·인식률·확인 필요 목록 */
    @GetMapping("/versions/{documentVersionId}/recognition")
    public ApiResponse<RecognitionResponse> recognition(@PathVariable Long documentVersionId,
            @CurrentUserId Long userId) {
        return ApiResponse.ok(parseViewService.recognition(userId, documentVersionId));
    }

    /** API-UP-05 원본형 격자 데이터 페이지 */
    @GetMapping("/parse-runs/{parseRunId}/grid")
    public ApiResponse<GridResponse> grid(@PathVariable Long parseRunId,
            @RequestParam(name = "version_sheet_id", required = false) Long versionSheetId,
            @RequestParam(name = "cursor", required = false) Long cursor,
            @RequestParam(name = "page_size", required = false) Integer pageSize,
            @CurrentUserId Long userId) {
        GridPage page = parseViewService.grid(userId, parseRunId, versionSheetId, cursor, pageSize);
        return ApiResponse.withCursor(page.grid(),
                page.nextCursor() == null ? null : String.valueOf(page.nextCursor()));
    }

    /** API-UP-06 셀 해석·원천 추적 */
    @GetMapping("/cells/{cellValueId}")
    public ApiResponse<GridResponse> cell(@PathVariable Long cellValueId, @CurrentUserId Long userId) {
        return ApiResponse.ok(parseViewService.cell(userId, cellValueId));
    }
}
