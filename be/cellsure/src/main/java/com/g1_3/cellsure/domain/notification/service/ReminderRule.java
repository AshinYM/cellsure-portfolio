package com.g1_3.cellsure.domain.notification.service;

import java.time.OffsetDateTime;

import tools.jackson.databind.JsonNode;

/**
 * 리마인드 조건(FR-M3-03). 둘 중 하나라도 맞으면 보낸다.
 * (1) Ping 뒤 afterPingDays일이 지나도 소명을 제출하지 않음 (2) 마감 beforeDueDays일 전까지 소명을 제출하지 않음
 * 일수는 회차 정책 gap_policy_ping_rules에서 읽는다. 기본값이 없어서(API-NT-03) 값이 없는 조건은 쓰지 않는다.
 * 하위 키 이름은 FE 설정 화면(UI 설정)이 저장하는 이름을 따른다(D-10 잠정, CELL-203). 영업일 계산 여부가 미결이라(Q-C2) 달력 일수로 센다.
 */
public record ReminderRule(Integer afterPingDays, Integer beforeDueDays) {

    static final String AFTER_PING_DAYS = "remind_after_days";
    static final String BEFORE_DUE_DAYS = "remind_before_due_days";

    public static ReminderRule from(JsonNode pingRules) {
        return new ReminderRule(days(pingRules, AFTER_PING_DAYS), days(pingRules, BEFORE_DUE_DAYS));
    }

    public boolean isDue(OffsetDateTime firstPingAt, OffsetDateTime dueAt, OffsetDateTime now) {
        boolean afterPing = afterPingDays != null && firstPingAt != null
                && !now.isBefore(firstPingAt.plusDays(afterPingDays));
        boolean beforeDue = beforeDueDays != null && dueAt != null
                && !now.isBefore(dueAt.minusDays(beforeDueDays));
        return afterPing || beforeDue;
    }

    /** 0 이상 정수만 받는다. 형식이 다르면 그 조건을 쓰지 않는다. */
    private static Integer days(JsonNode rules, String key) {
        if (rules == null || !rules.has(key) || !rules.get(key).isIntegralNumber() || rules.get(key).asInt() < 0) {
            return null;
        }
        return rules.get(key).asInt();
    }
}
