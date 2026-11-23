package com.g1_3.cellsure.global.mybatis;

import java.time.YearMonth;

import org.mybatis.spring.boot.autoconfigure.ConfigurationCustomizer;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/** mapper가 쓰는 타입 변환기(CELL-154). JSON은 API와 같은 JsonMapper로 읽도록 Spring 빈을 넘긴다. */
@Configuration
public class MyBatisConfig {

    @Bean
    ConfigurationCustomizer cellsureTypeHandlers(JsonMapper jsonMapper) {
        return configuration -> {
            configuration.getTypeHandlerRegistry().register(JsonNode.class, new JsonNodeTypeHandler(jsonMapper));
            configuration.getTypeHandlerRegistry().register(YearMonth.class, new YearMonthDateTypeHandler());
        };
    }
}
