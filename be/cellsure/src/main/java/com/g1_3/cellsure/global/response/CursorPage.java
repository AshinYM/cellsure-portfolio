package com.g1_3.cellsure.global.response;

import java.util.List;
import java.util.function.Function;
import java.util.function.ToLongFunction;

import org.springframework.data.domain.Limit;

import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * id 오름차순 커서 목록 한 페이지. 커서는 마지막 항목의 id다(API 명세 meta.next_cursor).
 * page_size 기본값·상한이 미결(D-24)이라 생략하면 임의 기본값 없이 전체를 돌려준다.
 */
public record CursorPage<T>(List<T> items, String nextCursor) {

    public CursorPage {
        items = List.copyOf(items);
    }

    /** 다음 페이지가 있는지 알기 위해 page_size보다 하나 더 읽는다. */
    public static Limit fetchLimit(Integer pageSize) {
        if (pageSize == null) {
            return Limit.unlimited();
        }
        if (pageSize < 1) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "page_size는 1 이상이어야 합니다.");
        }
        return Limit.of(pageSize + 1);
    }

    /** fetchLimit만큼 읽은 행으로 페이지를 만든다. */
    public static <T> CursorPage<T> of(List<T> fetched, Integer pageSize, ToLongFunction<T> idOf) {
        if (pageSize == null || fetched.size() <= pageSize) {
            return new CursorPage<>(fetched, null);
        }
        List<T> page = fetched.subList(0, pageSize);
        return new CursorPage<>(page, String.valueOf(idOf.applyAsLong(page.getLast())));
    }

    public <R> CursorPage<R> map(Function<List<T>, List<R>> mapper) {
        return new CursorPage<>(mapper.apply(items), nextCursor);
    }
}
