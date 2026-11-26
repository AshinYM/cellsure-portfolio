package com.g1_3.cellsure.domain.notification.service;

import java.time.OffsetDateTime;
import java.util.List;
import java.util.stream.Stream;

import tools.jackson.databind.JsonNode;

/**
 * 리마인드 조건(FR-M3-03). 두 종류를 따로 판단하고, 수신자마다 종류별로 한 번씩 보낸다(CELL-204).
 * (1) Ping 뒤 afterPingDays일이 지나도 소명을 제출하지 않음 (2) 회차 마감 beforeDueDays일 전까지 소명을 제출하지 않음
 * 연말 마감은 12월 회차 마감으로 본다(11/26 사용자 결정).
 * 일수는 회차 정책 gap_policy_ping_rules에서 읽는다. 기본값이 없어서(API-NT-03) 값이 없는 조건은 쓰지 않는다.
 * 하위 키 이름은 FE 설정 화면(UI 설정)이 저장하는 이름을 따른다(D-10 잠정, CELL-203). 영업일 계산 여부가 미결이라(Q-C2) 달력 일수로 센다.
 */
public record ReminderRule(Integer afterPingDays, Integer beforeDueDays) {

    static final String AFTER_PING_DAYS = "remind_after_days";
    static final String BEFORE_DUE_DAYS = "remind_before_due_days";

    public static ReminderRule from(JsonNode pingRules) {
        return new ReminderRule(days(pingRules, AFTER_PING_DAYS), days(pingRules, BEFORE_DUE_DAYS));
    }

    /** 리마인드 종류. keySuffix는 알림 중복 방지 키에 덧붙인다. AFTER_PING은 CELL-204 전 키와 같아 이미 받은 사람에게 다시 가지 않는다. */
    public enum ReminderType {
        AFTER_PING(""),
        BEFORE_DUE(":BEFORE_DUE");

        private final String keySuffix;

        ReminderType(String keySuffix) {
            this.keySuffix = keySuffix;
        }

        public String keySuffix() {
            return keySuffix;
        }
    }

    /** 지금 보낼 때가 된 종류. 둘 다 아니면 빈 목록이다. */
    public List<ReminderType> dueTypes(OffsetDateTime firstPingAt, OffsetDateTime dueAt, OffsetDateTime now) {
        boolean afterPing = afterPingDays != null && firstPingAt != null
                && !now.isBefore(firstPingAt.plusDays(afterPingDays));
        boolean beforeDue = beforeDueDays != null && dueAt != null
                && !now.isBefore(dueAt.minusDays(beforeDueDays));
        return Stream.of(afterPing ? ReminderType.AFTER_PING : null, beforeDue ? ReminderType.BEFORE_DUE : null)
                .filter(type -> type != null)
                .toList();
    }

    /** 0 이상 정수만 받는다. 형식이 다르면 그 조건을 쓰지 않는다. */
    private static Integer days(JsonNode rules, String key) {
        if (rules == null || !rules.has(key) || !rules.get(key).isIntegralNumber() || rules.get(key).asInt() < 0) {
            return null;
        }
        return rules.get(key).asInt();
    }
}
