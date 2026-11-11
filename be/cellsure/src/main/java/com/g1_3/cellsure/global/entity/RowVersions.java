package com.g1_3.cellsure.global.entity;

import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 화면이 읽은 row_version과 현재 값을 비교한다(API 명세 1.4).
 * 엔티티의 row_version 필드에는 @Version을 붙여 동시 수정도 막는다.
 */
public final class RowVersions {

    private RowVersions() {
    }

    public static void verify(int requested, int current) {
        if (requested != current) {
            throw new BusinessException(ErrorCode.CONFLICT);
        }
    }
}
