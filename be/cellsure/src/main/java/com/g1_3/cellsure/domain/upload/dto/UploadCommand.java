package com.g1_3.cellsure.domain.upload.dto;

import java.nio.file.Path;

/** API-UP-03 multipart 요청을 서비스로 넘기는 값. */
public record UploadCommand(
        String originalName,
        Path file,
        Long ledgerId,
        Long templateId,
        String uploadComment,
        Integer actualThroughMonth,
        Long cycleTargetId) {
}
