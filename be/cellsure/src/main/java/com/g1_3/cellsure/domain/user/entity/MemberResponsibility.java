package com.g1_3.cellsure.domain.user.entity;

/** 담당 조직의 책임 정·부 구분. 코드 문자열은 ERD 설계안 값이며 전송 코드는 TBD(D-20). */
public enum MemberResponsibility {
    /** 정 */
    PRIMARY,
    /** 부 */
    BACKUP
}
