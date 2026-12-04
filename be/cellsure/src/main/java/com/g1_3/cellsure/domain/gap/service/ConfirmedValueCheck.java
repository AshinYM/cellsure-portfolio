package com.g1_3.cellsure.domain.gap.service;

import java.time.YearMonth;
import java.math.BigDecimal;
import java.text.DecimalFormat;
import java.text.DecimalFormatSymbols;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;
import java.util.Set;

import com.g1_3.cellsure.domain.version.dto.CellResponse;
import com.g1_3.cellsure.domain.version.service.ComparableCell;

/**
 * 승인본과 비교한 확정값 변동(CELL-89, FR-M2-13·18, 오류 정의서 3.2 F1~F3). DB 없이 동작한다.
 * - 대상: 양쪽 모두 같은 유형인 확정 계획(PLAN)·마감 실적(ACTUAL) 금액 칸. 전년 실적도 실적이다
 * - 짝짓기는 갭과 같은 키(행 의미 키|기간)에 값 유형을 더한다. 첨부1은 같은 줄·같은 달에 계획 칸과 실적 칸이
 *   함께 있어 유형을 빼면 키가 겹친다(CELL-196). 키가 없거나 같은 유형 안에서 겹치면 짝짓지 않는다
 * - 승인본에서 추정이던 달이 새로 실적이 된 것은 추정 변경 갭이지 확정값 변동이 아니다
 * - 승인본에서 마감 실적이던 달이 새 파일에서 추정으로 읽혀도(경계 월이 승인본보다 앞섬) 마감 실적과 비교한다.
 *   유형만 보고 건너뛰면 값이 바뀌어도 경고·갭이 모두 0건이 된다(12/3 QA)
 * - 값을 못 읽었거나 단위가 다르거나 한쪽에만 있는 줄은 보지 않는다
 * - 차단(12/3 PM, D-15): 확정 계획 변동과 회차 월 전 달의 마감 실적 변동은 업로드를 받지 않는다(blocking).
 *   재개한 과거 회차에는 뒤 달 승인의 실적이 추정으로 읽히는 것이 정상이라 회차 월 이후 실적은 경고로만 남긴다
 */
public final class ConfirmedValueCheck {

    static final String ACTUAL = "ACTUAL";
    static final String ESTIMATE = "ESTIMATE";
    static final Set<String> CONFIRMED_TYPES = Set.of("PLAN", ACTUAL);
    /** 새 파일 쪽은 실적이 추정으로 밀려난 칸도 짝지을 수 있게 추정까지 모은다. */
    private static final Set<String> COMPARED_TYPES = Set.of("PLAN", ACTUAL, ESTIMATE);

    public record Change(CellResponse baseline, CellResponse current) {
    }

    private ConfirmedValueCheck() {
    }

    public static List<Change> compare(List<ComparableCell> baseline, List<ComparableCell> current) {
        Map<String, List<CellResponse>> baselineByKey = byKey(baseline, CONFIRMED_TYPES);
        Map<String, List<CellResponse>> currentByKey = byKey(current, COMPARED_TYPES);
        List<Change> changes = new ArrayList<>();
        baselineByKey.forEach((key, b) -> {
            List<CellResponse> c = currentByKey.getOrDefault(key, List.of());
            if (c.isEmpty() && key.endsWith("|" + ACTUAL)) {
                c = currentByKey.getOrDefault(key.substring(0, key.length() - ACTUAL.length()) + ESTIMATE, List.of());
            }
            if (b.size() == 1 && c.size() == 1 && changed(b.getFirst(), c.getFirst())) {
                changes.add(new Change(b.getFirst(), c.getFirst()));
            }
        });
        return changes;
    }

    /** 업로드를 막는 변동: 확정 계획은 모든 달, 마감 실적은 회차 월보다 앞선 달. */
    public static List<Change> blocking(List<Change> changes, YearMonth cycleMonth) {
        return changes.stream()
                .filter(c -> !ACTUAL.equals(c.baseline().cellValueValueType())
                        || YearMonth.from(c.baseline().cellValuePeriodStart()).isBefore(cycleMonth))
                .toList();
    }

    /** 확인 필요·차단 사유 안내문. 사용자가 올린 값과 승인본 값만 담는다. */
    public static String message(Change change) {
        String what = "PLAN".equals(change.baseline().cellValueValueType()) ? "확정된 계획" : "마감된 실적";
        String note = regressed(change.baseline(), change.current()) ? "(새 파일에서는 추정으로 읽음)" : "";
        return what + "이 승인본과 다릅니다" + note + ": " + grouped(change.baseline().cellValueNormalizedValue())
                + " → " + grouped(change.current().cellValueNormalizedValue());
    }

    /** 안내문용. 격자처럼 천 단위 쉼표를 넣는다(서버 QA #23). API 상세값은 plain을 쓴다. */
    static String grouped(BigDecimal value) {
        BigDecimal stripped = value.stripTrailingZeros();
        DecimalFormat format = new DecimalFormat("#,##0", DecimalFormatSymbols.getInstance(Locale.ROOT));
        format.setMaximumFractionDigits(Math.max(stripped.scale(), 0));
        return format.format(stripped);
    }

    public static String plain(BigDecimal value) {
        return value.stripTrailingZeros().toPlainString();
    }

    /** 금액 칸 중 마감 실적의 마지막 월. 파서가 경계 월로 정한 실적 범위의 끝과 같다. 실적 칸이 없으면 비어 있다. */
    public static Optional<YearMonth> lastActualMonth(List<ComparableCell> cells) {
        return cells.stream()
                .map(ComparableCell::cell)
                .filter(c -> GapEngine.AMOUNT.equals(c.cellValueValueKind()) && ACTUAL.equals(c.cellValueValueType())
                        && c.cellValuePeriodStart() != null)
                .map(c -> YearMonth.from(c.cellValuePeriodStart()))
                .max(YearMonth::compareTo);
    }

    private static boolean changed(CellResponse b, CellResponse c) {
        return (b.cellValueValueType().equals(c.cellValueValueType()) || regressed(b, c))
                && Objects.equals(b.cellValueUnitCode(), c.cellValueUnitCode())
                && b.cellValueNormalizedValue() != null && c.cellValueNormalizedValue() != null
                && b.cellValueNormalizedValue().compareTo(c.cellValueNormalizedValue()) != 0;
    }

    /** 승인본의 마감 실적이 새 파일에서 추정으로 읽혔다. */
    public static boolean regressed(CellResponse baseline, CellResponse current) {
        return ACTUAL.equals(baseline.cellValueValueType()) && ESTIMATE.equals(current.cellValueValueType());
    }

    private static Map<String, List<CellResponse>> byKey(List<ComparableCell> cells, Set<String> types) {
        Map<String, List<CellResponse>> grouped = new LinkedHashMap<>();
        for (ComparableCell cell : cells) {
            CellResponse c = cell.cell();
            String key = GapEngine.matchKey(cell);
            if (key != null && GapEngine.AMOUNT.equals(c.cellValueValueKind())
                    && types.contains(c.cellValueValueType())) {
                grouped.computeIfAbsent(key + "|" + c.cellValueValueType(), k -> new ArrayList<>()).add(c);
            }
        }
        return grouped;
    }
}
