package com.g1_3.cellsure.domain.upload.controller;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RequestPart;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;

import com.g1_3.cellsure.domain.upload.dto.UploadCommand;
import com.g1_3.cellsure.domain.upload.dto.UploadResponse;
import com.g1_3.cellsure.domain.upload.service.UploadService;
import com.g1_3.cellsure.global.auth.CurrentUserId;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.response.ApiResponse;

@RestController
@RequestMapping("/api/v1/uploads")
public class UploadController {

    private static final Logger log = LoggerFactory.getLogger(UploadController.class);

    private final UploadService uploadService;

    public UploadController(UploadService uploadService) {
        this.uploadService = uploadService;
    }

    /** API-UP-03 파일 수락·새 버전 생성·파싱 시작 */
    @PostMapping(consumes = MediaType.MULTIPART_FORM_DATA_VALUE)
    @ResponseStatus(HttpStatus.CREATED)
    public ApiResponse<UploadResponse> upload(@RequestPart("file") MultipartFile file,
            @RequestParam("ledger_id") Long ledgerId,
            @RequestParam("template_id") Long templateId,
            @RequestParam(name = "document_version_upload_comment", required = false) String uploadComment,
            @RequestParam(name = "document_version_actual_through_month", required = false) Integer throughMonth,
            @RequestParam(name = "cycle_target_id", required = false) Long cycleTargetId,
            @CurrentUserId Long userId) {
        Path stagingDirectory = null;
        Path staged = null;
        try {
            stagingDirectory = Files.createTempDirectory("cellsure-upload-");
            staged = stagingDirectory.resolve("workbook.xlsx");
            // The File overload lets Tomcat move its on-disk multipart file.
            file.transferTo(staged.toFile());
            return ApiResponse.ok(uploadService.upload(userId, new UploadCommand(file.getOriginalFilename(),
                    staged, ledgerId, templateId, uploadComment, throughMonth, cycleTargetId)));
        } catch (IOException e) {
            throw new BusinessException(ErrorCode.UNREADABLE_FILE);
        } finally {
            deleteStaged(staged);
            deleteStaged(stagingDirectory);
        }
    }

    private static void deleteStaged(Path staged) {
        if (staged != null) {
            try {
                Files.deleteIfExists(staged);
            } catch (IOException e) {
                log.warn("업로드 임시 경로 정리 실패: {}", e.getClass().getSimpleName());
            }
        }
    }
}
