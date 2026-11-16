package com.g1_3.cellsure.global.storage;

import java.io.InputStream;

/**
 * 업로드 원본 보관소(FR-M8-05). 운영은 S3 원본 보관 방향이지만 버킷·IAM이 정해지지 않아(Infra CELL-77)
 * 지금은 로컬 디렉터리 구현만 둔다. 키는 file_assets.file_asset_storage_key에 그대로 저장한다.
 */
public interface FileStorage {

    void store(String key, byte[] content);

    InputStream open(String key);

    /** 실패한 업로드의 원본을 치운다. 없는 키면 아무 일도 하지 않는다. */
    void delete(String key);
}
