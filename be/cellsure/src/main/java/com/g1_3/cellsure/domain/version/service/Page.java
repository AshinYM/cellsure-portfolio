package com.g1_3.cellsure.domain.version.service;

import java.util.List;

/** 커서 목록 한 쪽. 마지막 쪽이면 nextCursor는 null이다. */
public record Page<T>(List<T> items, String nextCursor) {
}
