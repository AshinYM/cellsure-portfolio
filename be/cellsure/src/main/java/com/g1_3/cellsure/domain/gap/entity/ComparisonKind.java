package com.g1_3.cellsure.domain.gap.entity;

import java.util.Set;

/**
 * 갭 두 종류(FR-M2-07·08)와 각 비교에서 양쪽이 쓰는 값 유형(ai-data answer_key_columns.GAP_AXES).
 * - 계획 대비: 연초 계획 승인본의 계획 ↔ 새 제출의 추정·실적
 * - 추정 변경: 업로드 때 고정한 승인본의 추정 ↔ 새 제출의 추정·실적(추정이 실적으로 확정된 차이 포함)
 * 확정 계획·마감 실적의 변동은 갭이 아니라 오류 의심군이라 여기서 다루지 않는다(FR-M2-13·18).
 *
 * 짝짓기 범위(scope)와 갭 인정 유형(accepted)을 나눈다. 기준 파일에서 이미 실적이던 칸이
 * 짝짓기에서 빠지면, 새 제출의 같은 칸이 "새로 생긴 줄"로 잘못 잡히기 때문이다.
 */
public enum ComparisonKind {
    PLAN_VS_CURRENT(Set.of("PLAN"), Set.of("PLAN"), Set.of("ESTIMATE", "ACTUAL"), true),
    PREVIOUS_VS_CURRENT(Set.of("ESTIMATE", "ACTUAL"), Set.of("ESTIMATE"), Set.of("ESTIMATE", "ACTUAL"), false);

    private final Set<String> baselineScope;
    private final Set<String> baselineAccepted;
    private final Set<String> currentTypes;
    private final boolean limitsToSharedPeriods;

    ComparisonKind(Set<String> baselineScope, Set<String> baselineAccepted, Set<String> currentTypes,
            boolean limitsToSharedPeriods) {
        this.baselineScope = baselineScope;
        this.baselineAccepted = baselineAccepted;
        this.currentTypes = currentTypes;
        this.limitsToSharedPeriods = limitsToSharedPeriods;
    }

    /**
     * 두 쪽에 모두 있는 기간만 비교한다. 계획 대비만 해당한다: 새 제출의 전년 실적 블록은 계획에 짝이 없고
     * (AI/Data 확인 11/16), 계획 쪽 다음 해 계획 블록은 새 제출의 추정·실적에 짝이 없다(합성 시연 확인 11/17).
     */
    public boolean limitsToSharedPeriods() {
        return limitsToSharedPeriods;
    }

    /** 짝짓기에 넣을 기준 쪽 칸 */
    public boolean inBaselineScope(String valueType) {
        return baselineScope.contains(valueType);
    }

    /** 짝짓기에 넣을 새 제출 쪽 칸 */
    public boolean inCurrentScope(String valueType) {
        return currentTypes.contains(valueType);
    }

    /** 새 실적은 같은 대상월에 승인된 추정이 있을 때만 추정→실적 비교가 된다. */
    public boolean acceptsPair(String baselineType, String currentType) {
        if (baselineType == null) {
            return this != PREVIOUS_VS_CURRENT || !"ACTUAL".equals(currentType);
        }
        return baselineAccepted.contains(baselineType);
    }
}
