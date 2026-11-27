package com.g1_3.cellsure.domain.notification.service;

import java.time.OffsetDateTime;
import java.util.HashSet;
import java.util.List;
import java.util.Optional;
import java.util.stream.Stream;
import java.util.stream.StreamSupport;

import tools.jackson.databind.JsonNode;

import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 리마인드 조건(FR-M3-03). 두 종류를 따로 판단한다.
 * (1) Ping 뒤 N일이 지나도 소명을 제출하지 않음 (2) 회차 마감 N일 전까지 소명을 제출하지 않음
 * 연말 마감은 12월 회차 마감으로 본다(11/26 사용자 결정).
 * 종류마다 일수를 여러 개 둘 수 있고, 일수마다 수신자당 한 번 보낸다(D-10 반복 발송, 11/26 PM 결정 B안, CELL-206).
 * 이미 지난 일수가 여럿이면 가장 가까운 하나만 보낸다(Ping이 늦게 나가도 몰아서 보내지 않게).
 * 일수는 회차 정책 gap_policy_ping_rules에서 읽고 숫자 하나 또는 목록이다. 값이 없으면 그 종류는 쓰지 않는다.
 * 영업일 계산 여부가 미결이라(Q-C2) 달력 일수로 센다.
 */
public record ReminderRule(List<Integer> afterPingDays, List<Integer> beforeDueDays) {

    static final String AFTER_PING_DAYS = "remind_after_days";
    static final String BEFORE_DUE_DAYS = "remind_before_due_days";
    static final int MAX_DAYS = 60;
    static final int MAX_COUNT = 7;

    public ReminderRule {
        afterPingDays = List.copyOf(afterPingDays);
        beforeDueDays = List.copyOf(beforeDueDays);
    }

    /** 리마인드 종류. 중복 방지 키는 종류와 일수로 나눈다. */
    public enum ReminderType {
        AFTER_PING, BEFORE_DUE
    }

    /** 지금 보낼 리마인드 한 건. keySuffix는 알림 중복 방지 키에 덧붙인다. */
    public record Due(ReminderType type, int days) {

        public String keySuffix() {
            return ":" + type + ":" + days;
        }
    }

    /** 저장된 값을 읽는다. 형식이 틀린 값은 쓰지 않는다(저장 때 {@link #validate}로 막는다). */
    public static ReminderRule from(JsonNode pingRules) {
        return new ReminderRule(readDays(pingRules, AFTER_PING_DAYS), readDays(pingRules, BEFORE_DUE_DAYS));
    }

    /** 설정 저장(API-NT-03) 때 검사한다. 각 값은 없음·null·0~60 정수·그 정수의 중복 없는 목록(7개까지)이다. */
    public static void validate(JsonNode pingRules) {
        for (String key : List.of(AFTER_PING_DAYS, BEFORE_DUE_DAYS)) {
            JsonNode value = pingRules == null ? null : pingRules.get(key);
            if (value == null || value.isNull() || isDay(value)) {
                continue;
            }
            List<JsonNode> items = value.isArray() ? elements(value) : List.of();
            boolean valid = value.isArray() && items.size() <= MAX_COUNT
                    && items.stream().allMatch(ReminderRule::isDay)
                    && new HashSet<>(items.stream().map(JsonNode::asInt).toList()).size() == items.size();
            if (!valid) {
                throw new BusinessException(ErrorCode.INVALID_REQUEST, key + "는 0~" + MAX_DAYS
                        + " 사이 정수이거나, 그 정수를 중복 없이 " + MAX_COUNT + "개까지 담은 목록이어야 합니다.");
            }
        }
    }

    /** 지금 보낼 리마인드. 종류마다 이미 지난 일수 가운데 가장 가까운 하나다. 없으면 빈 목록이다. */
    public List<Due> due(OffsetDateTime firstPingAt, OffsetDateTime dueAt, OffsetDateTime now) {
        Optional<Due> afterPing = firstPingAt == null ? Optional.empty()
                : afterPingDays.stream().filter(days -> !now.isBefore(firstPingAt.plusDays(days)))
                        .max(Integer::compare).map(days -> new Due(ReminderType.AFTER_PING, days));
        Optional<Due> beforeDue = dueAt == null ? Optional.empty()
                : beforeDueDays.stream().filter(days -> !now.isBefore(dueAt.minusDays(days)))
                        .min(Integer::compare).map(days -> new Due(ReminderType.BEFORE_DUE, days));
        return Stream.concat(afterPing.stream(), beforeDue.stream()).toList();
    }

    private static List<Integer> readDays(JsonNode rules, String key) {
        JsonNode value = rules == null ? null : rules.get(key);
        if (value == null) {
            return List.of();
        }
        List<JsonNode> items = value.isArray() ? elements(value) : List.of(value);
        return items.stream().filter(ReminderRule::isDay).map(JsonNode::asInt).distinct().toList();
    }

    private static boolean isDay(JsonNode node) {
        // 아주 큰 정수는 asInt가 예외를 내서 500이 되므로 int 범위부터 본다
        return node.isIntegralNumber() && node.canConvertToInt() && node.asInt() >= 0 && node.asInt() <= MAX_DAYS;
    }

    private static List<JsonNode> elements(JsonNode array) {
        return StreamSupport.stream(array.spliterator(), false).toList();
    }
}
