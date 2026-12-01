package com.g1_3.cellsure.domain.notification;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatCode;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.time.OffsetDateTime;
import java.util.List;

import org.junit.jupiter.api.Test;

import tools.jackson.databind.json.JsonMapper;

import com.g1_3.cellsure.domain.notification.service.ReminderRule;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

class ReminderRuleTest {

    static final JsonMapper JSON = JsonMapper.builder().build();
    static final OffsetDateTime PING = OffsetDateTime.parse("2026-11-01T09:00:00+09:00");
    static final OffsetDateTime DUE = OffsetDateTime.parse("2026-11-20T18:00:00+09:00");

    @Test
    void 숫자_하나는_그_일수_한_번이다_경계_포함() {
        ReminderRule rule = rule("{\"remind_after_days\": 5}");

        assertThat(keys(rule, PING.plusDays(5).minusSeconds(1))).isEmpty();
        assertThat(keys(rule, PING.plusDays(5))).containsExactly(":AFTER_PING:5");
    }

    @Test
    void 마감_전_일수_목록은_일수마다_따로_보낸다() {
        ReminderRule rule = rule("{\"remind_before_due_days\": [5, 3, 1]}");

        assertThat(keys(rule, DUE.minusDays(5).minusSeconds(1))).isEmpty();
        assertThat(keys(rule, DUE.minusDays(4))).containsExactly(":BEFORE_DUE:5");
        assertThat(keys(rule, DUE.minusDays(3))).containsExactly(":BEFORE_DUE:3");
        assertThat(keys(rule, DUE.minusDays(1))).containsExactly(":BEFORE_DUE:1");
    }

    @Test
    void 여러_일수가_이미_지났으면_가장_가까운_하나만_보낸다() {
        assertThat(keys(rule("{\"remind_before_due_days\": [5, 3, 1]}"), DUE.minusDays(2)))
                .containsExactly(":BEFORE_DUE:3");
        assertThat(keys(rule("{\"remind_after_days\": [3, 7]}"), PING.plusDays(8)))
                .containsExactly(":AFTER_PING:7");
    }

    @Test
    void 두_종류가_모두_지나면_종류마다_하나씩이다() {
        ReminderRule rule = rule("{\"remind_after_days\": [5], \"remind_before_due_days\": 5}");

        assertThat(keys(rule, DUE.minusDays(1))).containsExactly(":AFTER_PING:5", ":BEFORE_DUE:5");
    }

    @Test
    void 저장된_값이_형식에_맞지_않으면_그_값은_쓰지_않는다() {
        OffsetDateTime late = DUE.plusDays(30);

        assertThat(keys(rule("{}"), late)).isEmpty();
        assertThat(ReminderRule.from(null).due(PING, DUE, late)).isEmpty();
        assertThat(keys(rule("{\"remind_after_days\": \"5\", \"remind_before_due_days\": -1}"), late)).isEmpty();
        assertThat(keys(rule("{\"remind_before_due_days\": [\"5\", 2]}"), late)).containsExactly(":BEFORE_DUE:2");
    }

    @Test
    void 마감이_정해지지_않은_회차는_Ping_후_조건만_본다() {
        ReminderRule rule = rule("{\"remind_after_days\": 5, \"remind_before_due_days\": 5}");

        assertThat(rule.due(PING, null, PING.plusDays(4))).isEmpty();
        assertThat(rule.due(PING, null, PING.plusDays(5))).extracting(ReminderRule.Due::keySuffix)
                .containsExactly(":AFTER_PING:5");
    }

    @Test
    void 저장할_때는_0부터_60까지_중복_없는_정수_7개까지만_받는다() {
        assertThatCode(() -> validate("{}")).doesNotThrowAnyException();
        assertThatCode(() -> validate("{\"remind_after_days\": 3, \"remind_before_due_days\": [14, 7, 1]}"))
                .doesNotThrowAnyException();
        assertThatCode(() -> validate("{\"remind_after_days\": [], \"remind_before_due_days\": null}"))
                .doesNotThrowAnyException();
        assertThatCode(() -> validate("{\"remind_after_days\": [0, 60]}")).doesNotThrowAnyException();

        for (String invalid : List.of("{\"remind_after_days\": \"5\"}", "{\"remind_after_days\": -1}",
                "{\"remind_before_due_days\": [61]}", "{\"remind_before_due_days\": [3, 3]}",
                "{\"remind_before_due_days\": [1, 2, 3, 4, 5, 6, 7, 8]}", "{\"remind_after_days\": [1.5]}",
                "{\"remind_after_days\": {}}", "{\"remind_after_days\": 99999999999999999999}")) {
            assertThatThrownBy(() -> validate(invalid)).as(invalid)
                    .isInstanceOfSatisfying(BusinessException.class,
                            e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.INVALID_REQUEST));
        }
    }

    private static List<String> keys(ReminderRule rule, OffsetDateTime now) {
        return rule.due(PING, DUE, now).stream().map(ReminderRule.Due::keySuffix).toList();
    }

    private static void validate(String json) {
        ReminderRule.validate(JSON.readTree(json));
    }

    private static ReminderRule rule(String json) {
        return ReminderRule.from(JSON.readTree(json));
    }
}
