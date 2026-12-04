package com.g1_3.cellsure.domain.search.controller;

import java.util.List;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.g1_3.cellsure.domain.search.dto.PendingSearchDocument;
import com.g1_3.cellsure.domain.search.dto.SearchDocumentSaveRequest;
import com.g1_3.cellsure.domain.search.dto.SearchDocumentSaveResponse;
import com.g1_3.cellsure.domain.search.dto.SimilarReasonRequest;
import com.g1_3.cellsure.domain.search.dto.SimilarReasonResponse;
import com.g1_3.cellsure.domain.search.service.SearchDocumentService;
import com.g1_3.cellsure.global.auth.CurrentUserId;
import com.g1_3.cellsure.global.auth.ServicePrincipals;
import com.g1_3.cellsure.global.response.ApiResponse;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 소명 검색 문서(RAG 2단계 12/4, WBS 4.6.1, FR-M6-03). API-AX-15(적재 대상)·16(저장)·17(검색), API 명세 부록 7.11.
 * 적재 두 경로는 실행 전용 서비스 키만(SecurityConfig가 역할로, 여기서 한 번 더 확인한다).
 */
@RestController
@RequestMapping("/api/v1/search-documents")
public class SearchDocumentController {

    private final SearchDocumentService service;

    public SearchDocumentController(SearchDocumentService service) {
        this.service = service;
    }

    @GetMapping("/pending")
    public ApiResponse<List<PendingSearchDocument>> pending(@RequestParam("embedding_version") String embeddingVersion,
            @RequestParam(name = "limit", required = false) Integer limit) {
        requireIndexer();
        return ApiResponse.ok(service.pending(embeddingVersion, limit));
    }

    @PutMapping
    public ApiResponse<SearchDocumentSaveResponse> save(@RequestBody SearchDocumentSaveRequest request) {
        requireIndexer();
        return ApiResponse.ok(new SearchDocumentSaveResponse(service.save(request.documents())));
    }

    /** 질문 벡터를 본문에 실어야 해 POST지만 읽기 전용이다(서비스 대리 POST 예외, ServiceDelegationFilter) */
    @PostMapping("/search")
    public ApiResponse<List<SimilarReasonResponse>> search(@RequestBody SimilarReasonRequest request,
            @CurrentUserId Long userId) {
        return ApiResponse.ok(service.similar(userId, request));
    }

    private static void requireIndexer() {
        ServicePrincipals.agentRunWorker()
                .orElseThrow(() -> new BusinessException(ErrorCode.FORBIDDEN, "검색 문서 적재는 실행 전용 서비스 키로만 합니다."));
    }
}
