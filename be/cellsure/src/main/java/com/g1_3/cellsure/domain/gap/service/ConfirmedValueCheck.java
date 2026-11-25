package com.g1_3.cellsure.domain.gap.service;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;

import com.g1_3.cellsure.domain.version.dto.CellResponse;
import com.g1_3.cellsure.domain.version.service.ComparableCell;

/**
 * 승인본과 비교한 확정값 변동(CELL-89, FR-M2-13·18, 오류 정의서 3.2 F1~F3). DB 없이 동작한다.
 * - 대상: 양쪽 모두 같은 유형인 확정 계획(PLAN)·마감 실적(ACTUAL) 금액 칸. 전년 실적도 실적이다
 * - 짝짓기는 갭과 같은 키(행 의미 키|기간)에 값 유형을 더한다. 첨부1은 같은 줄·같은 달에 계획 칸과 실적 칸이
 *   함께 있어 유형을 빼면 키가 겹친다(CELL-196). 키가 없거나 같은 유형 안에서 겹치면 짝짓지 않는다
 * - 승인본에서 추정이던 달이 새로 실적이 된 것은 추정 변경 갭이지 확정값 변동이 아니다
 * - 값을 못 읽었거나 단위가 다르거나 한쪽에만 있는 줄은 보지 않는다(정상 정정·차단 기준은 D-15 미결)
 */
public final class ConfirmedValueCheck {

    static final Set<String> CONFIRMED_TYPES = Set.of("PLAN", "ACTUAL");

    public record Change(CellResponse baseline, CellResponse current) {
    }

    private ConfirmedValueCheck() {
    }

    public static List<Change> compare(List<ComparableCell> baseline, List<ComparableCell> current) {
        Map<String, List<CellResponse>> baselineByKey = confirmedByKey(baseline);
        Map<String, List<CellResponse>> currentByKey = confirmedByKey(current);
        List<Change> changes = new ArrayList<>();
        baselineByKey.forEach((key, b) -> {
            List<CellResponse> c = currentByKey.getOrDefault(key, List.of());
            if (b.size() == 1 && c.size() == 1 && changed(b.getFirst(), c.getFirst())) {
                changes.add(new Change(b.getFirst(), c.getFirst()));
            }
        });
        return changes;
    }

    private static boolean changed(CellResponse b, CellResponse c) {
        return b.cellValueValueType().equals(c.cellValueValueType())
                && Objects.equals(b.cellValueUnitCode(), c.cellValueUnitCode())
                && b.cellValueNormalizedValue() != null && c.cellValueNormalizedValue() != null
                && b.cellValueNormalizedValue().compareTo(c.cellValueNormalizedValue()) != 0;
    }

    private static Map<String, List<CellResponse>> confirmedByKey(List<ComparableCell> cells) {
        Map<String, List<CellResponse>> grouped = new LinkedHashMap<>();
        for (ComparableCell cell : cells) {
            CellResponse c = cell.cell();
            String key = GapEngine.matchKey(cell);
            if (key != null && GapEngine.AMOUNT.equals(c.cellValueValueKind())
                    && CONFIRMED_TYPES.contains(c.cellValueValueType())) {
                grouped.computeIfAbsent(key + "|" + c.cellValueValueType(), k -> new ArrayList<>()).add(c);
            }
        }
        return grouped;
    }
}
