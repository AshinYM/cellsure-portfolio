package com.g1_3.cellsure.domain.upload;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.verify;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.multipart;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.time.OffsetDateTime;

import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.mock.web.MockMultipartFile;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

import com.g1_3.cellsure.domain.upload.controller.UploadController;
import com.g1_3.cellsure.domain.upload.dto.UploadCommand;
import com.g1_3.cellsure.domain.upload.dto.UploadResponse;
import com.g1_3.cellsure.domain.upload.service.UploadService;
import com.g1_3.cellsure.domain.version.dto.DocumentVersionResponse;
import com.g1_3.cellsure.domain.version.dto.ParseRunResponse;
import com.g1_3.cellsure.domain.version.entity.WorkflowStatus;
import com.g1_3.cellsure.global.auth.ApiControllerTest;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

@ApiControllerTest(UploadController.class)
class UploadControllerTest {

    static final OffsetDateTime AT = OffsetDateTime.parse("2026-11-16T09:00:00+09:00");
    static final MockMultipartFile FILE = new MockMultipartFile("file", "ORG-A_3월.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", new byte[] {'P', 'K', 3, 4});

    @Autowired
    MockMvc mockMvc;

    @MockitoBean
    UploadService uploadService;

    @Test
    void 업로드하면_201과_새_버전_파싱_실행을_돌려준다() throws Exception {
        given(uploadService.upload(eq(7L), any())).willReturn(new UploadResponse(
                new DocumentVersionResponse(23L, 10L, 900L, 70L, 2, 501L, "3월 회신", 3,
                        WorkflowStatus.PENDING_REVIEW, 7L, AT, 22L, null, null, AT, 1),
                new ParseRunResponse(61L, 23L, 31L, "workbook-parser/1", "SUCCEEDED", 120, 118, AT, AT)));

        mockMvc.perform(multipart("/api/v1/uploads").file(FILE).with(csrf())
                        .header("X-User-Id", "7")
                        .param("ledger_id", "10")
                        .param("template_id", "3")
                        .param("document_version_upload_comment", "3월 회신")
                        .param("document_version_actual_through_month", "3")
                        .param("cycle_target_id", "70"))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.data.version.document_version_id").value("23"))
                .andExpect(jsonPath("$.data.version.previous_document_version_id").value("22"))
                .andExpect(jsonPath("$.data.parse_run.parse_run_id").value("61"))
                .andExpect(jsonPath("$.data.parse_run.parse_run_recognized_cell_count").value(118));

        ArgumentCaptor<UploadCommand> command = ArgumentCaptor.forClass(UploadCommand.class);
        verify(uploadService).upload(eq(7L), command.capture());
        assertThat(command.getValue().originalName()).isEqualTo("ORG-A_3월.xlsx");
        assertThat(command.getValue().ledgerId()).isEqualTo(10L);
        assertThat(command.getValue().templateId()).isEqualTo(3L);
        assertThat(command.getValue().actualThroughMonth()).isEqualTo(3);
        assertThat(command.getValue().cycleTargetId()).isEqualTo(70L);
        assertThat(command.getValue().content()).hasSize(4);
    }

    @Test
    void 읽을_수_없는_파일이면_422_UNREADABLE_FILE이다() throws Exception {
        given(uploadService.upload(eq(7L), any())).willThrow(new BusinessException(ErrorCode.UNREADABLE_FILE));

        mockMvc.perform(multipart("/api/v1/uploads").file(FILE).with(csrf())
                        .header("X-User-Id", "7")
                        .param("ledger_id", "10")
                        .param("template_id", "3"))
                .andExpect(status().isUnprocessableContent())
                .andExpect(jsonPath("$.error.code").value("UNREADABLE_FILE"));
    }

    @Test
    void 필수_파라미터가_없으면_400이다() throws Exception {
        mockMvc.perform(multipart("/api/v1/uploads").file(FILE).with(csrf())
                        .header("X-User-Id", "7")
                        .param("template_id", "3"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("INVALID_REQUEST"));
    }
}
