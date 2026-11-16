package com.g1_3.cellsure.domain.upload.controller;

import java.nio.charset.StandardCharsets;

import org.springframework.http.ContentDisposition;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RestController;

import com.g1_3.cellsure.domain.upload.service.SourceService;
import com.g1_3.cellsure.domain.upload.service.SourceService.SourceFile;
import com.g1_3.cellsure.global.auth.CurrentUserId;

@RestController
public class SourceController {

    private final SourceService sourceService;

    public SourceController(SourceService sourceService) {
        this.sourceService = sourceService;
    }

    /** API-SY-03 권한 내 원본 파일 열람. 파일명은 RFC 5987로 인코딩해 헤더 주입을 막는다. */
    @GetMapping("/api/v1/versions/{documentVersionId}/source")
    public ResponseEntity<byte[]> source(@PathVariable Long documentVersionId, @CurrentUserId Long userId) {
        SourceFile file = sourceService.source(userId, documentVersionId);
        ContentDisposition disposition = ContentDisposition.attachment()
                .filename(file.originalName(), StandardCharsets.UTF_8)
                .build();
        return ResponseEntity.ok()
                .contentType(MediaType.APPLICATION_OCTET_STREAM)
                .header(HttpHeaders.CONTENT_DISPOSITION, disposition.toString())
                .body(file.content());
    }
}
