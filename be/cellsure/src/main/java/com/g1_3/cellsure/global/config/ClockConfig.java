package com.g1_3.cellsure.global.config;

import java.time.Clock;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

/** 서버가 정하는 시각(API 명세 1.1)을 테스트에서 고정할 수 있도록 Clock을 주입한다. */
@Configuration
public class ClockConfig {

    @Bean
    public Clock clock() {
        return Clock.systemDefaultZone();
    }
}
