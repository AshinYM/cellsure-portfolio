package com.g1_3.cellsure.domain.cycle.controller;

import java.util.List;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.g1_3.cellsure.domain.cycle.dto.CycleCloseRequest;
import com.g1_3.cellsure.domain.cycle.dto.CycleResponse;
import com.g1_3.cellsure.domain.cycle.service.CycleCloseService;
import com.g1_3.cellsure.domain.cycle.service.CycleService;
import com.g1_3.cellsure.global.auth.CurrentUserId;
import com.g1_3.cellsure.global.auth.ServicePrincipals;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.response.ApiResponse;
import com.g1_3.cellsure.global.response.CursorPage;

@RestController
@RequestMapping("/api/v1/cycles")
public class CycleController {

    private final CycleService cycleService;
    private final CycleCloseService cycleCloseService;

    public CycleController(CycleService cycleService, CycleCloseService cycleCloseService) {
        this.cycleService = cycleService;
        this.cycleCloseService = cycleCloseService;
    }

    /** API-SY-01 회차 선택 목록 */
    @GetMapping
    public ApiResponse<List<CycleResponse>> list(@RequestParam(name = "cursor", required = false) Long cursor,
            @RequestParam(name = "page_size", required = false) Integer pageSize, @CurrentUserId Long userId) {
        CursorPage<CycleResponse> page = cycleService.list(userId, cursor, pageSize);
        return ApiResponse.page(page.items(), page.nextCursor());
    }

    /** API-SY-05 회차 마감. 경영기획 사람 로그인만(서비스 키는 403). */
    @PostMapping("/{collectionCycleId}/close")
    public ApiResponse<CycleResponse> close(@PathVariable Long collectionCycleId,
            @RequestBody(required = false) CycleCloseRequest request, @CurrentUserId Long userId) {
        requirePerson();
        return ApiResponse.ok(cycleCloseService.close(userId, collectionCycleId, request));
    }

    /** API-SY-06 회차 재개. 경영기획 사람 로그인만(서비스 키는 403). */
    @PostMapping("/{collectionCycleId}/reopen")
    public ApiResponse<CycleResponse> reopen(@PathVariable Long collectionCycleId,
            @RequestBody(required = false) CycleCloseRequest request, @CurrentUserId Long userId) {
        requirePerson();
        return ApiResponse.ok(cycleCloseService.reopen(userId, collectionCycleId, request));
    }

    /** 서비스 필터도 서비스 키의 쓰기를 막지만 여기서 한 번 더 막는다. */
    private static void requirePerson() {
        if (ServicePrincipals.current().isPresent()) {
            throw new BusinessException(ErrorCode.FORBIDDEN, "회차 마감·재개는 경영기획이 로그인해 합니다.");
        }
    }
}
