package com.g1_3.cellsure.domain.user.entity;

/**
 * 역할은 조직 담당자·경영기획 담당자 두 종류만 확정(FR-M8-02).
 * 코드 문자열은 ERD 설계안 값이며 전송 코드는 TBD(D-20).
 */
public enum UserRole {
    /** 조직 담당자: 자기·자기 조직 범위 */
    ORG_MEMBER,
    /** 경영기획 담당자: 전체 범위, 역할·조직 지정 가능 */
    PLANNER
}
