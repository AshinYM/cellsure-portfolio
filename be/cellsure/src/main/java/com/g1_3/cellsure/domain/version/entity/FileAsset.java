package com.g1_3.cellsure.domain.version.entity;

import java.time.OffsetDateTime;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

/**
 * 원본 파일 정보(ERD file_assets). 파일 자체는 S3에 있고 DB에는 키·해시 등만 둔다.
 * 불변 테이블이라 row_version이 없다.
 */
@Entity
@Table(name = "file_assets")
public class FileAsset {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "file_asset_id")
    private Long id;

    @Column(name = "file_asset_storage_key", nullable = false, updatable = false)
    private String storageKey;

    @Column(name = "file_asset_original_name", nullable = false, updatable = false)
    private String originalName;

    @Column(name = "file_asset_file_format", nullable = false, updatable = false)
    private String fileFormat;

    @Column(name = "file_asset_sha256", nullable = false, updatable = false)
    private String sha256;

    @Column(name = "file_asset_size_bytes", nullable = false, updatable = false)
    private long sizeBytes;

    /** SYNTHETIC, MASKED, REAL */
    @Column(name = "file_asset_data_origin", nullable = false, updatable = false)
    private String dataOrigin;

    /** 업로더 */
    @Column(name = "app_user_id", nullable = false, updatable = false)
    private Long appUserId;

    @Column(name = "file_asset_uploaded_at", nullable = false, updatable = false)
    private OffsetDateTime uploadedAt;

    protected FileAsset() {
    }

    public static FileAsset create(String storageKey, String originalName, String fileFormat, String sha256,
            long sizeBytes, String dataOrigin, Long appUserId, OffsetDateTime now) {
        FileAsset asset = new FileAsset();
        asset.storageKey = storageKey;
        asset.originalName = originalName;
        asset.fileFormat = fileFormat;
        asset.sha256 = sha256;
        asset.sizeBytes = sizeBytes;
        asset.dataOrigin = dataOrigin;
        asset.appUserId = appUserId;
        asset.uploadedAt = now;
        return asset;
    }

    public Long getId() {
        return id;
    }

    public String getStorageKey() {
        return storageKey;
    }

    public String getOriginalName() {
        return originalName;
    }

    public String getFileFormat() {
        return fileFormat;
    }

    public String getSha256() {
        return sha256;
    }

    public long getSizeBytes() {
        return sizeBytes;
    }

    public String getDataOrigin() {
        return dataOrigin;
    }

    public Long getAppUserId() {
        return appUserId;
    }

    public OffsetDateTime getUploadedAt() {
        return uploadedAt;
    }
}
