package com.g1_3.cellsure.domain.version.dto;

import java.time.OffsetDateTime;

import com.g1_3.cellsure.domain.version.entity.FileAsset;

/** API 명세 공통 스키마 FileAsset. S3 키·해시는 내보내지 않는다. */
public record FileAssetResponse(
        Long fileAssetId,
        String fileAssetOriginalName,
        String fileAssetFileFormat,
        Long fileAssetSizeBytes,
        Long appUserId,
        OffsetDateTime fileAssetUploadedAt) {

    public static FileAssetResponse from(FileAsset asset) {
        return new FileAssetResponse(
                asset.getId(),
                asset.getOriginalName(),
                asset.getFileFormat(),
                asset.getSizeBytes(),
                asset.getAppUserId(),
                asset.getUploadedAt());
    }
}
