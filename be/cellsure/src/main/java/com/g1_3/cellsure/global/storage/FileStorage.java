package com.g1_3.cellsure.global.storage;

import java.io.InputStream;
import java.nio.file.Path;

/**
 * 업로드 원본 보관소(FR-M8-05). 운영(EKS)은 S3FileStorage, S3_BUCKET이 없는 로컬·테스트는 LocalFileStorage다(CELL-77).
 * 키는 file_assets.file_asset_storage_key에 그대로 저장한다.
 */
public interface FileStorage {

    void store(String key, Path source);

    InputStream open(String key);

    /** 실패한 업로드의 원본을 치운다. 없는 키면 아무 일도 하지 않는다. */
    void delete(String key);
}
