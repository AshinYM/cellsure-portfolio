package com.g1_3.cellsure.domain.notification;

import static org.assertj.core.api.Assertions.assertThat;

import java.time.OffsetDateTime;

import org.junit.jupiter.api.Test;

import tools.jackson.databind.json.JsonMapper;

import com.g1_3.cellsure.domain.notification.service.ReminderRule;

class ReminderRuleTest {

    static final JsonMapper JSON = JsonMapper.builder().build();
    static final OffsetDateTime PING = OffsetDateTime.parse("2026-11-01T09:00:00+09:00");
    static final OffsetDateTime DUE = OffsetDateTime.parse("2026-11-20T18:00:00+09:00");

    @Test
    void Ping_뒤_정한_일수가_지나면_보낸다_경계_포함() {
        ReminderRule rule = rule("{\"remind_after_ping_days\": 5}");

        assertThat(rule.isDue(PING, DUE, PING.plusDays(5).minusSeconds(1))).isFalse();
        assertThat(rule.isDue(PING, DUE, PING.plusDays(5))).isTrue();
    }

    @Test
    void 마감_정한_일수_전부터_보낸다() {
        ReminderRule rule = rule("{\"remind_before_due_days\": 5}");

        assertThat(rule.isDue(PING, DUE, DUE.minusDays(5).minusSeconds(1))).isFalse();
        assertThat(rule.isDue(PING, DUE, DUE.minusDays(5))).isTrue();
    }

    @Test
    void 일수가_없거나_형식이_다르면_그_조건은_쓰지_않는다() {
        OffsetDateTime late = DUE.plusDays(30);

        assertThat(rule("{}").isDue(PING, DUE, late)).isFalse();
        assertThat(ReminderRule.from(null).isDue(PING, DUE, late)).isFalse();
        assertThat(rule("{\"remind_after_ping_days\": \"5\", \"remind_before_due_days\": -1}").isDue(PING, DUE, late))
                .isFalse();
    }

    @Test
    void 마감이_정해지지_않은_회차는_Ping_후_조건만_본다() {
        ReminderRule rule = rule("{\"remind_after_ping_days\": 5, \"remind_before_due_days\": 5}");

        assertThat(rule.isDue(PING, null, PING.plusDays(4))).isFalse();
        assertThat(rule.isDue(PING, null, PING.plusDays(5))).isTrue();
    }

    private static ReminderRule rule(String json) {
        return ReminderRule.from(JSON.readTree(json));
    }
}
