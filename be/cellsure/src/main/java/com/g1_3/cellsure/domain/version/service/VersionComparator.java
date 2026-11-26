package com.g1_3.cellsure.domain.version.service;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;

import com.g1_3.cellsure.domain.version.dto.CellResponse;
import com.g1_3.cellsure.domain.version.dto.DifferenceResponse;

/**
 * 두 버전의 셀을 짝지어 차이를 계산한다(FR-M2-15). DB 없이 동작하는 순수 로직이다.
 *
 * 행 대응 기준은 D-02 미결이라 잠정 규칙을 쓴다. 규칙이 정해지면 {@link MatchKey}만 바꾼다.
 * - 같은 칸 = 행 의미 키 + 기간 시작·끝 + 값 유형(계획·실적·추정) + 값 종류가 같은 칸
 * - 의미 키가 없거나, 한쪽에서 같은 키가 두 번 이상 나오면 짝짓지 않는다(잘못된 차이를 내지 않으려고)
 * - 짝이 없는 칸은 반대쪽 null, delta null로 그대로 보여 준다
 * - 짝지은 두 칸의 값이 같으면(delta 0) 결과에서 뺀다(UI-07 차이 표)
 * - 두 칸의 단위가 다르면 delta를 계산하지 않는다(D-05, D-18)
 */
public final class VersionComparator {

    /** 같은 의미 키 안에서의 순서: 기간 → 값 유형 → 값 종류 → 셀 ID */
    private static final Comparator<DifferenceResponse> CELL_ORDER = Comparator
            .comparing((DifferenceResponse d) -> cellOf(d).cellValuePeriodStart(),
                    Comparator.nullsLast(Comparator.naturalOrder()))
            .thenComparing(d -> cellOf(d).cellValueValueType(), Comparator.nullsLast(Comparator.naturalOrder()))
            .thenComparing(d -> cellOf(d).cellValueValueKind(), Comparator.nullsLast(Comparator.naturalOrder()))
            .thenComparing(d -> d.leftCell() == null ? Long.MAX_VALUE : d.leftCell().cellValueId())
            .thenComparing(d -> d.rightCell() == null ? Long.MAX_VALUE : d.rightCell().cellValueId());

    private VersionComparator() {
    }

    public static List<DifferenceResponse> compare(List<ComparableCell> left, List<ComparableCell> right) {
        Map<MatchKey, List<ComparableCell>> leftByKey = groupByKey(left);
        Map<MatchKey, List<ComparableCell>> rightByKey = groupByKey(right);
        List<Keyed> result = new ArrayList<>();

        for (ComparableCell l : left) {
            MatchKey key = MatchKey.of(l);
            ComparableCell r = uniquePartner(key, leftByKey, rightByKey);
            result.add(new Keyed(l.businessKey(), difference(l.cell(), r == null ? null : r.cell())));
        }
        for (ComparableCell r : right) {
            MatchKey key = MatchKey.of(r);
            if (uniquePartner(key, rightByKey, leftByKey) == null) {
                result.add(new Keyed(r.businessKey(), difference(null, r.cell())));
            }
        }
        return result.stream()
                .filter(k -> !isUnchanged(k.difference()))
                .sorted(Comparator.comparing(Keyed::businessKey, Comparator.nullsLast(Comparator.naturalOrder()))
                        .thenComparing(Keyed::difference, CELL_ORDER))
                .map(Keyed::difference)
                .toList();
    }

    /** 이쪽과 저쪽 모두에서 키가 정확히 한 번 나올 때만 짝을 돌려준다. */
    private static ComparableCell uniquePartner(MatchKey key, Map<MatchKey, List<ComparableCell>> own,
            Map<MatchKey, List<ComparableCell>> other) {
        if (key == null || own.get(key).size() != 1) {
            return null;
        }
        List<ComparableCell> partners = other.get(key);
        return partners != null && partners.size() == 1 ? partners.getFirst() : null;
    }

    /** 차이 표라서 값이 같은 칸은 뺀다. 100과 100.00도 같은 값이라 signum으로 본다. */
    private static boolean isUnchanged(DifferenceResponse d) {
        return d.delta() != null && d.delta().signum() == 0;
    }

    private static DifferenceResponse difference(CellResponse left, CellResponse right) {
        return new DifferenceResponse(left, right, delta(left, right));
    }

    private static BigDecimal delta(CellResponse left, CellResponse right) {
        if (left == null || right == null) {
            return null;
        }
        if (left.cellValueNormalizedValue() == null || right.cellValueNormalizedValue() == null) {
            return null;
        }
        if (!Objects.equals(left.cellValueUnitCode(), right.cellValueUnitCode())) {
            return null;
        }
        return right.cellValueNormalizedValue().subtract(left.cellValueNormalizedValue());
    }

    private static Map<MatchKey, List<ComparableCell>> groupByKey(List<ComparableCell> cells) {
        Map<MatchKey, List<ComparableCell>> grouped = new LinkedHashMap<>();
        for (ComparableCell cell : cells) {
            MatchKey key = MatchKey.of(cell);
            if (key != null) {
                grouped.computeIfAbsent(key, k -> new ArrayList<>()).add(cell);
            }
        }
        return grouped;
    }

    private static CellResponse cellOf(DifferenceResponse d) {
        return d.leftCell() != null ? d.leftCell() : d.rightCell();
    }

    /** 잠정 행 대응 키(D-02). 의미 키가 없으면 null이라 짝짓지 않는다. */
    record MatchKey(String businessKey, LocalDate periodStart, LocalDate periodEnd, String valueType,
            String valueKind) {

        static MatchKey of(ComparableCell cell) {
            if (cell.businessKey() == null || cell.businessKey().isBlank()) {
                return null;
            }
            CellResponse c = cell.cell();
            return new MatchKey(cell.businessKey(), c.cellValuePeriodStart(), c.cellValuePeriodEnd(),
                    c.cellValueValueType(), c.cellValueValueKind());
        }
    }

    private record Keyed(String businessKey, DifferenceResponse difference) {
    }
}
