package com.g1_3.cellsure.domain.user;

import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.util.List;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.MediaType;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

import com.g1_3.cellsure.domain.user.controller.UserController;
import com.g1_3.cellsure.domain.user.dto.IdentityResponse;
import com.g1_3.cellsure.domain.user.dto.MembershipResponse;
import com.g1_3.cellsure.domain.user.dto.OrganizationResponse;
import com.g1_3.cellsure.domain.user.dto.PrimaryReplacementRequest;
import com.g1_3.cellsure.domain.user.dto.PrimaryReplacementResponse;
import com.g1_3.cellsure.domain.user.dto.UserAssignmentRequest;
import com.g1_3.cellsure.domain.user.dto.UserAssignmentRequest.MembershipAssignment;
import com.g1_3.cellsure.domain.user.dto.UserResponse;
import com.g1_3.cellsure.domain.user.entity.MemberResponsibility;
import com.g1_3.cellsure.domain.user.entity.UserRole;
import com.g1_3.cellsure.domain.user.service.UserAssignmentService;
import com.g1_3.cellsure.domain.user.service.UserDeletionService;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.global.auth.ApiControllerTest;
import com.g1_3.cellsure.global.response.CursorPage;

@ApiControllerTest(UserController.class)
class UserControllerTest {

    static final UserResponse USER = new UserResponse(7L, "user7@example.com", "사용자7", UserRole.ORG_MEMBER, true,
            UserFixtures.AT, UserFixtures.AT, 3);
    static final MembershipResponse MEMBERSHIP = new MembershipResponse(70L, 2L, 7L, MemberResponsibility.PRIMARY,
            true, true, UserFixtures.AT, UserFixtures.AT, 1);
    static final OrganizationResponse ORGANIZATION = new OrganizationResponse(2L, "ORG-2", "TEAM", "조직2", true,
            UserFixtures.AT, UserFixtures.AT, 1);
    static final IdentityResponse IDENTITY = new IdentityResponse(USER, List.of(MEMBERSHIP), List.of(ORGANIZATION));

    @Autowired
    MockMvc mockMvc;

    @MockitoBean
    UserQueryService userQueryService;

    @MockitoBean
    UserAssignmentService userAssignmentService;

    @MockitoBean
    UserDeletionService userDeletionService;

    @Test
    void 내_정보는_snake_case와_문자열_ID로_내려간다() throws Exception {
        given(userQueryService.me(7L)).willReturn(IDENTITY);

        mockMvc.perform(get("/api/v1/me").header("X-User-Id", "7"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.success").value(true))
                .andExpect(jsonPath("$.data.user.app_user_id").value("7"))
                .andExpect(jsonPath("$.data.user.app_user_role").value("ORG_MEMBER"))
                .andExpect(jsonPath("$.data.user.app_user_row_version").value(3))
                .andExpect(jsonPath("$.data.memberships[0].organization_member_id").value("70"))
                .andExpect(jsonPath("$.data.memberships[0].organization_member_responsibility").value("PRIMARY"))
                .andExpect(jsonPath("$.data.organizations[0].organization_key").value("ORG-2"));
    }

    @Test
    void 로그인하지_않았으면_UNAUTHENTICATED() throws Exception {
        mockMvc.perform(get("/api/v1/me"))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.error.code").value("UNAUTHENTICATED"));
        verifyNoInteractions(userQueryService);
    }

    @Test
    void 사용자_목록은_next_cursor를_meta에_싣는다() throws Exception {
        given(userQueryService.listUsers(1L, 5L, 1)).willReturn(new CursorPage<>(List.of(IDENTITY), "7"));

        mockMvc.perform(get("/api/v1/users").header("X-User-Id", "1").param("cursor", "5").param("page_size", "1"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data[0].user.app_user_id").value("7"))
                .andExpect(jsonPath("$.meta.next_cursor").value("7"));
    }

    @Test
    void 조직_목록을_돌려준다() throws Exception {
        given(userQueryService.listOrganizations(7L, null, null)).willReturn(new CursorPage<>(List.of(ORGANIZATION), null));

        mockMvc.perform(get("/api/v1/organizations").header("X-User-Id", "7"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data[0].organization_id").value("2"))
                .andExpect(jsonPath("$.meta.next_cursor").isEmpty());
    }

    @Test
    void 배정_요청의_문자열_ID와_코드를_읽어_넘긴다() throws Exception {
        UserAssignmentRequest expected = new UserAssignmentRequest(UserRole.ORG_MEMBER, 3,
                List.of(new MembershipAssignment(2L, MemberResponsibility.BACKUP, false, 1)));
        given(userAssignmentService.assign(eq(1L), eq(7L), eq(expected))).willReturn(IDENTITY);

        mockMvc.perform(put("/api/v1/users/7/assignment").with(csrf())
                        .header("X-User-Id", "1")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"app_user_role":"ORG_MEMBER","app_user_row_version":3,
                                 "memberships":[{"organization_id":"2","organization_member_responsibility":"BACKUP",
                                                 "organization_member_active":false,"organization_member_row_version":1}]}
                                """))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.user.app_user_id").value("7"));
        verify(userAssignmentService).assign(1L, 7L, expected);
    }

    @Test
    void 책임_정_교체_요청을_읽어_넘기고_두_사람을_돌려준다() throws Exception {
        PrimaryReplacementRequest expected =
                new PrimaryReplacementRequest(7L, 3, 5L, 2, PrimaryReplacementRequest.PreviousPrimaryAfter.BACKUP);
        given(userAssignmentService.replacePrimary(1L, 2L, expected))
                .willReturn(new PrimaryReplacementResponse(IDENTITY, null));

        mockMvc.perform(put("/api/v1/organizations/2/primary").with(csrf())
                        .header("X-User-Id", "1")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"app_user_id":"7","app_user_row_version":3,"current_primary_app_user_id":"5",
                                 "current_primary_organization_member_row_version":2,
                                 "current_primary_after":"BACKUP"}
                                """))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.primary.user.app_user_id").value("7"))
                .andExpect(jsonPath("$.data.previous_primary").isEmpty());
        verify(userAssignmentService).replacePrimary(1L, 2L, expected);
    }

    @Test
    void 정해진_코드가_아닌_역할은_INVALID_REQUEST() throws Exception {
        mockMvc.perform(put("/api/v1/users/7/assignment").with(csrf())
                        .header("X-User-Id", "1")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"app_user_role":"ADMIN","app_user_row_version":3,"memberships":[]}
                                """))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("INVALID_REQUEST"));
        verifyNoInteractions(userAssignmentService);
    }
}
