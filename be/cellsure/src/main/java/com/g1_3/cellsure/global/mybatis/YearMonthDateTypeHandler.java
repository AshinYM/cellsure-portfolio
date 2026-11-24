package com.g1_3.cellsure.global.mybatis;

import java.sql.CallableStatement;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.LocalDate;
import java.time.YearMonth;

import org.apache.ibatis.type.BaseTypeHandler;
import org.apache.ibatis.type.JdbcType;

/**
 * date 컬럼(그달 1일) ↔ YearMonth(CELL-154). MyBatis 기본 YearMonthTypeHandler는 "2026-09" 문자열 컬럼용이라
 * 우리 스키마(월을 1일 date로 저장)에 맞게 바꿔 끼운다.
 */
public class YearMonthDateTypeHandler extends BaseTypeHandler<YearMonth> {

    @Override
    public void setNonNullParameter(PreparedStatement ps, int i, YearMonth parameter, JdbcType jdbcType)
            throws SQLException {
        ps.setObject(i, parameter.atDay(1));
    }

    @Override
    public YearMonth getNullableResult(ResultSet rs, String columnName) throws SQLException {
        return toYearMonth(rs.getObject(columnName, LocalDate.class));
    }

    @Override
    public YearMonth getNullableResult(ResultSet rs, int columnIndex) throws SQLException {
        return toYearMonth(rs.getObject(columnIndex, LocalDate.class));
    }

    @Override
    public YearMonth getNullableResult(CallableStatement cs, int columnIndex) throws SQLException {
        return toYearMonth(cs.getObject(columnIndex, LocalDate.class));
    }

    private static YearMonth toYearMonth(LocalDate date) {
        return date == null ? null : YearMonth.from(date);
    }
}
