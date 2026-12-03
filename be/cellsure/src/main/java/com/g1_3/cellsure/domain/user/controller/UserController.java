package com.g1_3.cellsure.domain.user.controller;

import java.util.List;

import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.g1_3.cellsure.domain.user.dto.DeletedUserResponse;
import com.g1_3.cellsure.domain.user.dto.IdentityResponse;
import com.g1_3.cellsure.domain.user.dto.OrganizationResponse;
import com.g1_3.cellsure.domain.user.dto.PrimaryReplacementRequest;
import com.g1_3.cellsure.domain.user.dto.PrimaryReplacementResponse;
import com.g1_3.cellsure.domain.user.dto.UserAssignmentRequest;
import com.g1_3.cellsure.domain.user.service.UserAssignmentService;
import com.g1_3.cellsure.domain.user.service.UserDeletionService;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.global.auth.CurrentUserId;
import com.g1_3.cellsure.global.response.ApiResponse;
import com.g1_3.cellsure.global.response.CursorPage;

@RestController
@RequestMapping("/api/v1")
public class UserController {

    private final UserQueryService userQueryService;
    private final UserAssignmentService userAssignmentService;
    private final UserDeletionService userDeletionService;

    public UserController(UserQueryService userQueryService, UserAssignmentService userAssignmentService,
            UserDeletionService userDeletionService) {
        this.userQueryService = userQueryService;
        this.userAssignmentService = userAssignmentService;
        this.userDeletionService = userDeletionService;
    }

    /** API-AUTH-03 현재 사용자·역할·담당 조직 */
    @GetMapping("/me")
    public ApiResponse<IdentityResponse> me(@CurrentUserId Long userId) {
        return ApiResponse.ok(userQueryService.me(userId));
    }

    /** API-AUTH-04 사용자·배정 목록(경영기획 전용) */
    @GetMapping("/users")
    public ApiResponse<List<IdentityResponse>> users(
            @RequestParam(name = "cursor", required = false) Long cursor,
            @RequestParam(name = "page_size", required = false) Integer pageSize,
            @CurrentUserId Long userId) {
        CursorPage<IdentityResponse> page = userQueryService.listUsers(userId, cursor, pageSize);
        return ApiResponse.page(page.items(), page.nextCursor());
    }

    /** API-AUTH-05 역할·조직·책임 정·부 지정(경영기획 전용) */
    @PutMapping("/users/{appUserId}/assignment")
    public ApiResponse<IdentityResponse> assign(@PathVariable Long appUserId,
            @RequestBody UserAssignmentRequest request, @CurrentUserId Long userId) {
        return ApiResponse.ok(userAssignmentService.assign(userId, appUserId, request));
    }

    /** 신규 책임 정 교체(12/3 계약 확정, API 번호는 PM 확정 예정)(경영기획 전용). 기존 정 해제와 새 정 지정을 한 번에 한다. */
    @PutMapping("/organizations/{organizationId}/primary")
    public ApiResponse<PrimaryReplacementResponse> replacePrimary(@PathVariable Long organizationId,
            @RequestBody PrimaryReplacementRequest request, @CurrentUserId Long userId) {
        return ApiResponse.ok(userAssignmentService.replacePrimary(userId, organizationId, request));
    }

    /** API-AUTH-07 역할 미지정 사용자 삭제(경영기획 전용) */
    @DeleteMapping("/users/{appUserId}")
    public ApiResponse<DeletedUserResponse> delete(@PathVariable Long appUserId, @CurrentUserId Long userId) {
        return ApiResponse.ok(new DeletedUserResponse(userDeletionService.delete(userId, appUserId)));
    }

    /** API-AUTH-06 허용 조직 목록 */
    @GetMapping("/organizations")
    public ApiResponse<List<OrganizationResponse>> organizations(
            @RequestParam(name = "cursor", required = false) Long cursor,
            @RequestParam(name = "page_size", required = false) Integer pageSize,
            @CurrentUserId Long userId) {
        CursorPage<OrganizationResponse> page = userQueryService.listOrganizations(userId, cursor, pageSize);
        return ApiResponse.page(page.items(), page.nextCursor());
    }
}
