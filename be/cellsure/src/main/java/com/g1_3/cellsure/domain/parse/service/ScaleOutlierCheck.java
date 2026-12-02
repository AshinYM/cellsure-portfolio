package com.g1_3.cellsure.domain.parse.service;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * 내용상 이상치(E4 단위 혼용·E17 자릿수 오타)의 비차단 판정(CELL-226, 오류 정의서 §4·§9, 12/02 PM 임시 기준).
 * AI/Data 기준 구현 {@code ai-data/outlier_set.py}의 detect_scale_outliers를 그대로 옮겼다. 상수·경계(초과·미만)를 바꾸면
 * 양쪽을 함께 바꾼다. DB 없이 동작한다.
 * <ul>
 *   <li>입력은 한 줄·한 연도 블록의 월 금액(천원)이다. 블록마다 매월 검사하고(승인본 칸 26P·25A 포함), 직전 업로드는 보지 않는다</li>
 *   <li>0·빈칸·숫자 아닌 값은 건너뛴다. 정상 규모 음수는 절댓값으로 비교한다</li>
 *   <li>자기 칸을 뺀(leave-one-out) 0 아닌 월이 3개 이상이고 그 절댓값 중앙값이 100천원 이상일 때만 상대 배수를 본다</li>
 *   <li>중앙값의 50배 초과는 RATIO_HIGH, 1/50 미만이면서 다수 부호와 같으면 RATIO_LOW. 10배 안의 비슷한 월이 2개 이상이면
 *       반복 패턴(분기 정산·계절성)이라 보지 않는다</li>
 *   <li>OpEx 시트만 단일 월 1조 원(10억 천원) 이상을 ABSOLUTE_CEILING으로 본다(매출은 대금액이 정상이라 제외)</li>
 *   <li>같은 줄에 RATIO_HIGH가 있으면 RATIO_LOW는 버린다(오타 두 칸이 정상 칸을 거꾸로 이상치로 만드는 반전 방지)</li>
 * </ul>
 * 업로드를 막지 않고(FileBlockPolicy에 없음) 값도 고치지 않는다(GR-1). 갭 탐지는 그대로 계속한다.
 */
final class ScaleOutlierCheck {

    static final BigDecimal RATIO_UPPER = new BigDecimal("50");
    static final int MIN_NONZERO_MONTHS = 3;
    static final BigDecimal MIN_MEDIAN_ABS = new BigDecimal("100");
    static final BigDecimal PEER_SIMILARITY_RATIO = BigDecimal.TEN;
    static final int MIN_PATTERN_PEERS = 2;
    static final BigDecimal ABSOLUTE_CEILING = new BigDecimal("1000000000");
    static final Set<String> ABSOLUTE_CEILING_SHEETS = Set.of("OpEx_세부_IFRS15後");

    private static final BigDecimal TWO = BigDecimal.valueOf(2);

    enum Reason { ABSOLUTE_CEILING, RATIO_HIGH, RATIO_LOW }

    /** 이상치 칸 하나. key는 호출한 쪽의 칸 식별자(셀 주소·월)다. median은 절대 상한이면 null이다. */
    record Hit<K>(K key, BigDecimal value, BigDecimal median, Reason reason, String message) {
    }

    private ScaleOutlierCheck() {
    }

    /**
     * @param monthValues 같은 줄·같은 블록의 칸 → 원본 값 글자(빈 칸은 null). 순서대로 판정 결과를 돌려준다.
     * @param sheet       시트 이름. OpEx 시트에만 절대 상한을 적용한다
     */
    static <K> List<Hit<K>> detect(Map<K, String> monthValues, String sheet) {
        List<Map.Entry<K, BigDecimal>> parsed = new ArrayList<>();
        monthValues.forEach((key, raw) -> {
            BigDecimal value = raw == null ? null : NormalizedRows.number(raw.strip());
            if (value != null) {
                parsed.add(Map.entry(key, value));
            }
        });
        boolean applyCeiling = ABSOLUTE_CEILING_SHEETS.contains(sheet);
        List<Hit<K>> hits = new ArrayList<>();
        for (Map.Entry<K, BigDecimal> entry : parsed) {
            BigDecimal value = entry.getValue();
            if (value.signum() == 0) {
                continue;
            }
            if (applyCeiling && value.abs().compareTo(ABSOLUTE_CEILING) >= 0) {
                hits.add(hit(entry.getKey(), value, null, Reason.ABSOLUTE_CEILING));
                continue;
            }
            List<BigDecimal> others = parsed.stream()
                    .filter(other -> !other.getKey().equals(entry.getKey()) && other.getValue().signum() != 0)
                    .map(Map.Entry::getValue)
                    .toList();
            Hit<K> relative = relative(entry.getKey(), value, others);
            if (relative != null) {
                hits.add(relative);
            }
        }
        if (hits.stream().anyMatch(h -> h.reason() == Reason.RATIO_HIGH)) {
            return hits.stream().filter(h -> h.reason() != Reason.RATIO_LOW).toList();
        }
        return hits;
    }

    private static <K> Hit<K> relative(K key, BigDecimal value, List<BigDecimal> others) {
        if (others.size() < MIN_NONZERO_MONTHS) {
            return null;
        }
        List<BigDecimal> otherAbs = others.stream().map(BigDecimal::abs).sorted().toList();
        BigDecimal median = median(otherAbs);
        if (median.compareTo(MIN_MEDIAN_ABS) < 0) {
            return null;
        }
        BigDecimal abs = value.abs();
        if (hasRecurringPeers(abs, otherAbs)) {
            return null;
        }
        if (abs.compareTo(median.multiply(RATIO_UPPER)) > 0) {
            return hit(key, value, median, Reason.RATIO_HIGH);
        }
        if (abs.multiply(RATIO_UPPER).compareTo(median) < 0 && sameMajoritySign(value, others)) {
            return hit(key, value, median, Reason.RATIO_LOW);
        }
        return null;
    }

    /** 정렬된 값의 중앙값. 짝수 개면 가운데 두 값의 평균(파이썬 statistics.median과 같다). */
    private static BigDecimal median(List<BigDecimal> sorted) {
        int n = sorted.size();
        return n % 2 == 1 ? sorted.get(n / 2) : sorted.get(n / 2 - 1).add(sorted.get(n / 2)).divide(TWO);
    }

    private static boolean hasRecurringPeers(BigDecimal abs, List<BigDecimal> otherAbs) {
        long peers = otherAbs.stream()
                .filter(o -> o.multiply(PEER_SIMILARITY_RATIO).compareTo(abs) >= 0
                        && abs.multiply(PEER_SIMILARITY_RATIO).compareTo(o) >= 0)
                .count();
        return peers >= MIN_PATTERN_PEERS;
    }

    /** 다수 부호와 같은지. 양수·음수가 같은 수면 판단하지 않는다(false). */
    private static boolean sameMajoritySign(BigDecimal value, List<BigDecimal> others) {
        long positive = others.stream().filter(o -> o.signum() > 0).count();
        long negative = others.size() - positive;
        if (positive > negative) {
            return value.signum() > 0;
        }
        if (negative > positive) {
            return value.signum() < 0;
        }
        return false;
    }

    private static <K> Hit<K> hit(K key, BigDecimal value, BigDecimal median, Reason reason) {
        String message = switch (reason) {
            case ABSOLUTE_CEILING -> "단일 월 금액이 절대 규모 상한(" + grouped(ABSOLUTE_CEILING) + "천원) 이상입니다: "
                    + grouped(value) + "천원";
            case RATIO_HIGH -> "같은 행 월별 중앙값(" + grouped(median) + "천원) 대비 약 "
                    + grouped(value.abs().divide(median, 0, RoundingMode.DOWN)) + "배로 자릿수·단위 확인이 필요합니다: "
                    + grouped(value) + "천원";
            case RATIO_LOW -> "같은 행 월별 중앙값(" + grouped(median) + "천원) 대비 1/" + RATIO_UPPER
                    + " 미만으로 자릿수 확인이 필요합니다: " + grouped(value) + "천원";
        };
        return new Hit<>(key, value, median, reason, message);
    }

    /** 천 단위 쉼표. 소수는 그대로 둔다(파이썬 format(Decimal, ",")과 같은 표기). */
    static String grouped(BigDecimal value) {
        String plain = value.toPlainString();
        String sign = plain.startsWith("-") ? "-" : "";
        String digits = sign.isEmpty() ? plain : plain.substring(1);
        int dot = digits.indexOf('.');
        String integer = dot < 0 ? digits : digits.substring(0, dot);
        String fraction = dot < 0 ? "" : digits.substring(dot);
        StringBuilder out = new StringBuilder();
        for (int i = 0; i < integer.length(); i++) {
            if (i > 0 && (integer.length() - i) % 3 == 0) {
                out.append(',');
            }
            out.append(integer.charAt(i));
        }
        return sign + out + fraction;
    }
}
