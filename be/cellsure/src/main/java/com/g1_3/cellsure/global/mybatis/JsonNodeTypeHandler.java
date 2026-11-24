package com.g1_3.cellsure.global.mybatis;

import java.sql.CallableStatement;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.sql.Types;

import org.apache.ibatis.type.BaseTypeHandler;
import org.apache.ibatis.type.JdbcType;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * jsonb 컬럼 ↔ JsonNode. 읽을 때는 SQL에서 ::text로 바꾼 문자열을 앱의 JsonMapper로 읽는다(CELL-154).
 * null은 null로 둔다.
 */
public class JsonNodeTypeHandler extends BaseTypeHandler<JsonNode> {

    private final JsonMapper jsonMapper;

    public JsonNodeTypeHandler(JsonMapper jsonMapper) {
        this.jsonMapper = jsonMapper;
    }

    @Override
    public void setNonNullParameter(PreparedStatement ps, int i, JsonNode parameter, JdbcType jdbcType)
            throws SQLException {
        ps.setObject(i, jsonMapper.writeValueAsString(parameter), Types.OTHER);
    }

    @Override
    public JsonNode getNullableResult(ResultSet rs, String columnName) throws SQLException {
        return read(rs.getString(columnName));
    }

    @Override
    public JsonNode getNullableResult(ResultSet rs, int columnIndex) throws SQLException {
        return read(rs.getString(columnIndex));
    }

    @Override
    public JsonNode getNullableResult(CallableStatement cs, int columnIndex) throws SQLException {
        return read(cs.getString(columnIndex));
    }

    private JsonNode read(String value) {
        return value == null ? null : jsonMapper.readTree(value);
    }
}
