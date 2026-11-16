package com.g1_3.cellsure.domain.export.controller;

import java.nio.charset.StandardCharsets;

import org.springframework.http.ContentDisposition;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;

import com.g1_3.cellsure.domain.export.dto.ExportRequest;
import com.g1_3.cellsure.domain.export.service.ExportService;
import com.g1_3.cellsure.domain.export.service.ExportService.ExportFile;
import com.g1_3.cellsure.global.auth.CurrentUserId;

@RestController
public class ExportController {

    static final MediaType XLSX = MediaType.parseMediaType(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet");

    private final ExportService exportService;

    public ExportController(ExportService exportService) {
        this.exportService = exportService;
    }

    /** API-AG-08 승인 숫자 원래 양식 .xlsx 내려받기 */
    @PostMapping("/api/v1/exports")
    public ResponseEntity<byte[]> export(@RequestBody ExportRequest request, @CurrentUserId Long userId) {
        ExportFile file = exportService.export(userId, request.reviewEventIds());
        ContentDisposition disposition = ContentDisposition.attachment()
                .filename(file.fileName(), StandardCharsets.UTF_8)
                .build();
        return ResponseEntity.ok()
                .contentType(XLSX)
                .header(HttpHeaders.CONTENT_DISPOSITION, disposition.toString())
                .body(file.content());
    }
}
