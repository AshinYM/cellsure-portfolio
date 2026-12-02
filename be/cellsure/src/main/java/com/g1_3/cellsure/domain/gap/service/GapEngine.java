package com.g1_3.cellsure.domain.gap.service;

import java.math.BigDecimal;
import java.math.MathContext;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.TreeSet;
import java.util.stream.Collectors;

import com.g1_3.cellsure.domain.gap.entity.ChangeKind;
import com.g1_3.cellsure.domain.gap.entity.ComparisonKind;
import com.g1_3.cellsure.domain.version.dto.CellResponse;
import com.g1_3.cellsure.domain.version.service.ComparableCell;

/**
 * 셀 단위 갭 계산(WBS 4.2.3). DB 없이 동작하는 순수 로직이다.
 *
 * 규칙은 ai-data/threshold_profile.json(SYN-01, CELL-85)을 따른다. 정식 규칙은 D-05 미결이다.
 * - 대상: 금액(AMOUNT) 칸. 짝짓기 키는 행 의미 키 + 기간(D-02 잠정, 버전 비교와 같은 기준)
 * - 짝짓지 않는 칸: 의미 키가 없거나, 한쪽에서 키가 중복되거나, 값이 없거나, 단위가 다른 칸
 * - 계획 대비는 두 쪽에 모두 있는 기간만 본다. 계획이 없는 기간(전년 실적 블록)의 칸은 새로 생긴 줄이,
 *   새 제출에 추정·실적이 없는 기간(다음 해 계획 블록)의 계획 칸은 없어진 줄이 아니다
 * - delta = 새 값 - 기준 값. 새로 생긴 줄은 새 값, 없어진 줄은 -기준 값(금액 기준은 적용)
 * - 증감률 = delta / 기준 값. 기준이 0 이하이거나 새로 생기거나 없어진 줄이면 계산하지 않는다
 * - 부호가 바뀐 칸은 증감률을 기록만 하고 판정에는 쓰지 않는다
 * - 판정: 켜진 기준을 AND·OR로 결합한다. 증감률을 쓸 수 없는 칸은 금액 기준만 본다. 경계는 초과(>, PM 결정 11/12)
 * - 바뀌지 않은 칸(delta 0)은 갭 데이터에 남기지 않는다
 */
public final class GapEngine {

    public static final String ENGINE_VERSION = "gap-engine-0.2";
    static final String AMOUNT = "AMOUNT";
    private static final MathContext RATE_PRECISION = MathContext.DECIMAL64;

    private GapEngine() {
    }

    public static List<GapCellDraft> compare(ComparisonKind kind, List<ComparableCell> baseline,
            List<ComparableCell> current, GapPolicy policy) {
        Map<String, List<CellResponse>> baselineByKey = groupByKey(baseline, true, kind);
        Map<String, List<CellResponse>> currentByKey = groupByKey(current, false, kind);

        Map<String, Set<String>> baselineRowPeriods = rowPeriods(baselineByKey.keySet());
        Map<String, Set<String>> currentRowPeriods = rowPeriods(currentByKey.keySet());
        Set<String> baselinePeriods = allPeriods(baselineRowPeriods);
        Set<String> currentPeriods = allPeriods(currentRowPeriods);
        TreeSet<String> keys = new TreeSet<>(baselineByKey.keySet());
        keys.addAll(currentByKey.keySet());
        List<GapCellDraft> drafts = new ArrayList<>();
        for (String key : keys) {
            List<CellResponse> b = baselineByKey.getOrDefault(key, List.of());
            List<CellResponse> c = currentByKey.getOrDefault(key, List.of());
            if (b.size() > 1 || c.size() > 1) {
                continue;
            }
            if (kind.limitsToSharedPeriods() && (b.isEmpty() ? unmatchedPeriod(key, baselinePeriods, baselineRowPeriods)
                    : c.isEmpty() && unmatchedPeriod(key, currentPeriods, currentRowPeriods))) {
                continue;
            }
            CellResponse baselineCell = b.isEmpty() ? null : b.getFirst();
            // 기준이 이미 실적이던 칸(마감 실적 변동)이나 새 제출에서 사라진 실적은 갭이 아니다.
            CellResponse currentCell = c.isEmpty() ? null : c.getFirst();
            if (!kind.acceptsPair(baselineCell == null ? null : baselineCell.cellValueValueType(),
                    currentCell == null ? null : currentCell.cellValueValueType())) {
                continue;
            }
            GapCellDraft draft = judge(key, baselineCell, currentCell, policy);
            if (draft != null) {
                drafts.add(draft);
            }
        }
        return drafts;
    }

    private static GapCellDraft judge(String key, CellResponse baseline, CellResponse current, GapPolicy policy) {
        if (baseline != null && current != null
                && !Objects.equals(baseline.cellValueUnitCode(), current.cellValueUnitCode())) {
            return null;
        }
        BigDecimal b = baseline == null ? null : baseline.cellValueNormalizedValue();
        BigDecimal c = current == null ? null : current.cellValueNormalizedValue();
        if ((baseline != null && b == null) || (current != null && c == null)) {
            return null; // 값을 읽지 못한 칸은 확인 필요 칸이지 갭이 아니다.
        }

        ChangeKind changeKind;
        BigDecimal delta;
        if (baseline == null) {
            changeKind = ChangeKind.ADDED;
            delta = c;
        } else if (current == null) {
            changeKind = ChangeKind.REMOVED;
            delta = b.negate();
        } else {
            delta = c.subtract(b);
            changeKind = b.signum() * c.signum() < 0 ? ChangeKind.SIGN_CHANGED : ChangeKind.CHANGED;
        }
        if (delta.signum() == 0) {
            return null;
        }

        BigDecimal rate = baseline != null && current != null && b.signum() > 0
                ? delta.divide(b, RATE_PRECISION)
                : null;
        boolean rateUsable = changeKind == ChangeKind.CHANGED && rate != null;
        boolean exceeds = exceeds(policy, delta, rateUsable ? rate : null);

        return new GapCellDraft(key, baseline == null ? null : baseline.cellValueId(),
                current == null ? null : current.cellValueId(), changeKind, delta, rate, exceeds);
    }

    /** 경계는 초과(>)다. 임계와 같은 값은 그 기준에서 갭이 아니다(PM 결정 11/12). */
    private static boolean exceeds(GapPolicy policy, BigDecimal delta, BigDecimal usableRate) {
        Boolean amountHit = policy.amountThreshold() == null ? null
                : delta.abs().compareTo(policy.amountThreshold()) > 0;
        Boolean rateHit = policy.rateThreshold() == null || usableRate == null ? null
                : usableRate.abs().compareTo(policy.rateThreshold()) > 0;
        if (amountHit == null && rateHit == null) {
            return false;
        }
        if (amountHit == null || rateHit == null) {
            return amountHit != null ? amountHit : rateHit;
        }
        return GapPolicy.AND.equals(policy.thresholdOperator()) ? amountHit && rateHit : amountHit || rateHit;
    }

    private static Map<String, List<CellResponse>> groupByKey(List<ComparableCell> cells, boolean baselineSide,
            ComparisonKind kind) {
        Map<String, List<CellResponse>> grouped = new LinkedHashMap<>();
        for (ComparableCell cell : cells) {
            CellResponse c = cell.cell();
            boolean accepted = baselineSide ? kind.inBaselineScope(c.cellValueValueType())
                    : kind.inCurrentScope(c.cellValueValueType());
            if (!accepted || !AMOUNT.equals(c.cellValueValueKind())) {
                continue;
            }
            String key = matchKey(cell);
            if (key != null) {
                grouped.computeIfAbsent(key, k -> new ArrayList<>()).add(c);
            }
        }
        return grouped;
    }

    /** gap_cells.gap_cell_match_key: 행 의미 키|기간 시작|기간 끝. 의미 키가 없으면 짝짓지 않는다. */
    static String matchKey(ComparableCell cell) {
        if (cell.businessKey() == null || cell.businessKey().isBlank()) {
            return null;
        }
        CellResponse c = cell.cell();
        return cell.businessKey() + "|" + period(c);
    }

    /**
     * 짝이 없는 칸의 기간을 반대쪽이 다루지 않는다. 반대쪽 파일 어디에도 없는 기간이거나,
     * 같은 줄이 반대쪽에 있는데 그 줄에 그 기간 칸이 없으면 그렇다(시트마다 연도 블록이 달라 줄 단위로 본다).
     */
    private static boolean unmatchedPeriod(String matchKey, Set<String> otherPeriods,
            Map<String, Set<String>> otherRowPeriods) {
        String period = periodOf(matchKey);
        Set<String> sameRow = otherRowPeriods.get(rowOf(matchKey));
        return !otherPeriods.contains(period) || (sameRow != null && !sameRow.contains(period));
    }

    /** 짝짓기 키(행 의미 키|기간 시작|기간 끝) → 행 의미 키별 기간 */
    private static Map<String, Set<String>> rowPeriods(Set<String> matchKeys) {
        return matchKeys.stream().collect(Collectors.groupingBy(GapEngine::rowOf,
                Collectors.mapping(GapEngine::periodOf, Collectors.toSet())));
    }

    private static Set<String> allPeriods(Map<String, Set<String>> rowPeriods) {
        return rowPeriods.values().stream().flatMap(Set::stream).collect(Collectors.toSet());
    }

    private static String rowOf(String matchKey) {
        return matchKey.substring(0, matchKey.lastIndexOf('|', matchKey.lastIndexOf('|') - 1));
    }

    private static String periodOf(String matchKey) {
        return matchKey.substring(rowOf(matchKey).length() + 1);
    }

    private static String period(CellResponse c) {
        return c.cellValuePeriodStart() + "|" + c.cellValuePeriodEnd();
    }
}
