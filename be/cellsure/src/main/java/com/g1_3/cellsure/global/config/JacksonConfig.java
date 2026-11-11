package com.g1_3.cellsure.global.config;

import java.math.BigDecimal;
import java.math.BigInteger;

import org.springframework.boot.jackson.autoconfigure.JsonMapperBuilderCustomizer;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

import tools.jackson.core.JsonGenerator;
import tools.jackson.databind.SerializationContext;
import tools.jackson.databind.module.SimpleModule;
import tools.jackson.databind.ser.std.StdSerializer;
import tools.jackson.databind.ser.std.ToStringSerializer;

/**
 * bigint ID와 numeric 금액을 문자열로 보낸다(API 명세 1.2, JS 부동소수 정밀도 손실 방지).
 * row_version·카운트는 int로 두어 숫자로 나간다.
 */
@Configuration
public class JacksonConfig {

    @Bean
    JsonMapperBuilderCustomizer numbersAsStringCustomizer() {
        SimpleModule module = new SimpleModule("cellsure-numbers-as-string");
        module.addSerializer(Long.class, ToStringSerializer.instance);
        module.addSerializer(Long.TYPE, ToStringSerializer.instance);
        module.addSerializer(BigInteger.class, ToStringSerializer.instance);
        module.addSerializer(BigDecimal.class, new PlainBigDecimalSerializer());
        return builder -> builder.addModule(module);
    }

    /** 1E+3 같은 지수 표기 없이 보낸다. */
    static class PlainBigDecimalSerializer extends StdSerializer<BigDecimal> {

        PlainBigDecimalSerializer() {
            super(BigDecimal.class);
        }

        @Override
        public void serialize(BigDecimal value, JsonGenerator gen, SerializationContext ctxt) {
            gen.writeString(value.toPlainString());
        }
    }
}
