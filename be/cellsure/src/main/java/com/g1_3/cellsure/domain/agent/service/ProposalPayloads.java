package com.g1_3.cellsure.domain.agent.service;

import java.util.ArrayList;
import java.util.List;
import java.util.Set;

import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

import tools.jackson.databind.JsonNode;

/** Agent 제안 payload(jsonb) 읽기·검사. 만들기(AgentProposalService)와 확정 실행(AgentProposalExecutor)이 같이 쓴다. */
final class ProposalPayloads {

    // 제안 종류와 결정 값. DB(agent_proposals CHECK)·OpenAPI 계약 문자열이라 enum으로 바꾸지 않고 이름만 한 곳에 둔다.
    static final String SUBMIT_REASON = "SUBMIT_REASON";
    static final String REVIEW_DECISION = "REVIEW_DECISION";
    static final String AGGREGATE_DECISION = "AGGREGATE_DECISION";
    static final String APPROVE = "APPROVE";
    static final String REJECT = "REJECT";
    static final String CONFIRM = "CONFIRM";
    static final String HOLD = "HOLD";

    private ProposalPayloads() {
    }

    static boolean blank(String s) {
        return s == null || s.isBlank();
    }

    static long requireLong(JsonNode p, String field) {
        JsonNode v = p.get(field);
        if (v == null || !(v.isNumber() || (v.isString() && v.asString().matches("\\d+")))) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, field + "가 필요합니다.");
        }
        return v.isNumber() ? v.asLong() : Long.parseLong(v.asString());
    }

    static void requireText(JsonNode p, String field) {
        JsonNode v = p.get(field);
        if (v == null || !v.isString() || v.asString().isBlank()) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, field + "가 필요합니다.");
        }
    }

    static void requireOneOf(JsonNode p, String field, Set<String> allowed) {
        JsonNode v = p.get(field);
        if (v == null || !v.isString() || !allowed.contains(v.asString())) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, field + "는 " + allowed + " 중 하나입니다.");
        }
    }

    static List<Long> longs(JsonNode p, String field) {
        List<Long> out = new ArrayList<>();
        JsonNode v = p.get(field);
        if (v != null && v.isArray()) {
            for (JsonNode x : v) {
                out.add(x.isNumber() ? x.asLong() : Long.parseLong(x.asString()));
            }
        }
        return out;
    }
}
