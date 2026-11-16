package com.g1_3.cellsure.domain.user.entity;

/**
 * 업무 역할은 조직 담당자·경영기획 담당자 두 종류만 확정(FR-M8-02).
 * 첫 로그인 계정은 경영기획이 지정하기 전까지 UNASSIGNED이며 /me 말고는 자료에 접근하지 못한다(CELL-133).
 */
public enum UserRole {
    /** 조직 담당자: 자기·자기 조직 범위 */
    ORG_MEMBER,
    /** 경영기획 담당자: 전체 범위, 역할·조직 지정 가능 */
    PLANNER,
    /** 역할 미지정: 로그인만 한 상태 */
    UNASSIGNED
}
