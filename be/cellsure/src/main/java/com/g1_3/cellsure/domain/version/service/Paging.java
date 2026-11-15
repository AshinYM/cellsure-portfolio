package com.g1_3.cellsure.domain.version.service;

import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

final class Paging {

    private Paging() {
    }

    /** 기본 건수·상한은 D-24 미결이라 하한만 검사한다. */
    static void requireValidPageSize(Integer pageSize) {
        if (pageSize != null && pageSize < 1) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "page_size는 1 이상이어야 합니다.");
        }
    }
}
