package com.g1_3.cellsure.domain.notification;

import static org.assertj.core.api.Assertions.assertThat;

import java.time.OffsetDateTime;

import org.junit.jupiter.api.Test;

import tools.jackson.databind.json.JsonMapper;

import com.g1_3.cellsure.domain.notification.service.ReminderRule;
import com.g1_3.cellsure.domain.notification.service.ReminderRule.ReminderType;

class ReminderRuleTest {

    static final JsonMapper JSON = JsonMapper.builder().build();
    static final OffsetDateTime PING = OffsetDateTime.parse("2026-11-01T09:00:00+09:00");
    static final OffsetDateTime DUE = OffsetDateTime.parse("2026-11-20T18:00:00+09:00");

    @Test
    void Ping_뒤_정한_일수가_지나면_Ping_뒤_리마인드다_경계_포함() {
        ReminderRule rule = rule("{\"remind_after_days\": 5}");

        assertThat(rule.dueTypes(PING, DUE, PING.plusDays(5).minusSeconds(1))).isEmpty();
        assertThat(rule.dueTypes(PING, DUE, PING.plusDays(5))).containsExactly(ReminderType.AFTER_PING);
    }

    @Test
    void 마감_정한_일수_전부터_마감_전_리마인드다() {
        ReminderRule rule = rule("{\"remind_before_due_days\": 5}");

        assertThat(rule.dueTypes(PING, DUE, DUE.minusDays(5).minusSeconds(1))).isEmpty();
        assertThat(rule.dueTypes(PING, DUE, DUE.minusDays(5))).containsExactly(ReminderType.BEFORE_DUE);
    }

    @Test
    void 두_조건이_모두_지나면_두_종류_모두다() {
        ReminderRule rule = rule("{\"remind_after_days\": 5, \"remind_before_due_days\": 5}");

        assertThat(rule.dueTypes(PING, DUE, DUE.minusDays(1)))
                .containsExactly(ReminderType.AFTER_PING, ReminderType.BEFORE_DUE);
    }

    @Test
    void 일수가_없거나_형식이_다르면_그_조건은_쓰지_않는다() {
        OffsetDateTime late = DUE.plusDays(30);

        assertThat(rule("{}").dueTypes(PING, DUE, late)).isEmpty();
        assertThat(ReminderRule.from(null).dueTypes(PING, DUE, late)).isEmpty();
        assertThat(rule("{\"remind_after_days\": \"5\", \"remind_before_due_days\": -1}").dueTypes(PING, DUE, late))
                .isEmpty();
    }

    @Test
    void 마감이_정해지지_않은_회차는_Ping_후_조건만_본다() {
        ReminderRule rule = rule("{\"remind_after_days\": 5, \"remind_before_due_days\": 5}");

        assertThat(rule.dueTypes(PING, null, PING.plusDays(4))).isEmpty();
        assertThat(rule.dueTypes(PING, null, PING.plusDays(5))).containsExactly(ReminderType.AFTER_PING);
    }

    private static ReminderRule rule(String json) {
        return ReminderRule.from(JSON.readTree(json));
    }
}
