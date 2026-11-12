package com.g1_3.cellsure.domain.notification.service;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Configuration;
import org.springframework.scheduling.annotation.EnableScheduling;
import org.springframework.scheduling.annotation.Scheduled;

/**
 * 리마인드 주기 실행. 실행 주기와 발송 시점이 D-10 미결이라 기본은 꺼 두고
 * cellsure.reminder.enabled=true일 때만 켠다. 주기는 cellsure.reminder.interval(기본 1시간)이다.
 */
@Configuration
@EnableScheduling
@ConditionalOnProperty(name = "cellsure.reminder.enabled", havingValue = "true")
public class ReminderScheduler {

    private static final Logger log = LoggerFactory.getLogger(ReminderScheduler.class);

    private final ReminderService reminderService;

    public ReminderScheduler(ReminderService reminderService) {
        this.reminderService = reminderService;
    }

    @Scheduled(fixedDelayString = "${cellsure.reminder.interval:PT1H}")
    public void run() {
        int created = reminderService.remind();
        log.info("리마인드 요청 {}건", created);
    }
}
