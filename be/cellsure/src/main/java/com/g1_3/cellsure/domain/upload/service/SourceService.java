package com.g1_3.cellsure.domain.upload.service;

import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;

import org.springframework.stereotype.Service;

import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.entity.FileAsset;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.FileAssetRepository;
import com.g1_3.cellsure.domain.version.service.VersionAccessService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.storage.FileStorage;

/**
 * 권한 내 원본 파일 열람(API-SY-03, FR-M8-05). 버전의 열람 범위를 따르고 원본을 바꾸지 않는다.
 * 트랜잭션으로 묶지 않는다: 묶으면 S3에서 파일을 읽는 동안 DB 연결을 붙잡는다. 버전·파일 행은 바뀌지 않아 따로 읽어도 된다.
 */
@Service
public class SourceService {

    private final VersionAccessService versionAccessService;
    private final DocumentVersionRepository documentVersionRepository;
    private final FileAssetRepository fileAssetRepository;
    private final FileStorage fileStorage;

    public SourceService(VersionAccessService versionAccessService,
            DocumentVersionRepository documentVersionRepository, FileAssetRepository fileAssetRepository,
            FileStorage fileStorage) {
        this.versionAccessService = versionAccessService;
        this.documentVersionRepository = documentVersionRepository;
        this.fileAssetRepository = fileAssetRepository;
        this.fileStorage = fileStorage;
    }

    public record SourceFile(String originalName, byte[] content) {
    }

    public SourceFile source(long actorId, long documentVersionId) {
        versionAccessService.requireVersion(actorId, documentVersionId);
        DocumentVersion version = documentVersionRepository.findById(documentVersionId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        FileAsset asset = fileAssetRepository.findById(version.getFileAssetId())
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        try (InputStream in = fileStorage.open(asset.getStorageKey())) {
            return new SourceFile(asset.getOriginalName(), in.readAllBytes());
        } catch (IOException e) {
            throw new UncheckedIOException("원본 읽기 실패: file_asset_id=" + asset.getId(), e);
        }
    }
}
