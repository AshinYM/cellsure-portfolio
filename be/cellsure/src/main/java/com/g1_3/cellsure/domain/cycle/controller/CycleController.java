package com.g1_3.cellsure.domain.cycle.controller;

import java.util.List;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.g1_3.cellsure.domain.cycle.dto.CycleResponse;
import com.g1_3.cellsure.domain.cycle.service.CycleService;
import com.g1_3.cellsure.global.auth.CurrentUserId;
import com.g1_3.cellsure.global.response.ApiResponse;
import com.g1_3.cellsure.global.response.CursorPage;

@RestController
@RequestMapping("/api/v1/cycles")
public class CycleController {

    private final CycleService cycleService;

    public CycleController(CycleService cycleService) {
        this.cycleService = cycleService;
    }

    /** API-SY-01 회차 선택 목록 */
    @GetMapping
    public ApiResponse<List<CycleResponse>> list(@RequestParam(name = "cursor", required = false) Long cursor,
            @RequestParam(name = "page_size", required = false) Integer pageSize, @CurrentUserId Long userId) {
        CursorPage<CycleResponse> page = cycleService.list(userId, cursor, pageSize);
        return ApiResponse.page(page.items(), page.nextCursor());
    }
}
