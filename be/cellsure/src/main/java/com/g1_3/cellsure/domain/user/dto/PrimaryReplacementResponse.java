package com.g1_3.cellsure.domain.user.dto;

/** 책임 정 교체 결과. 화면이 두 사람의 새 row_version을 바로 쓸 수 있게 둘 다 내린다. 기존 정이 없었으면 null이다. */
public record PrimaryReplacementResponse(
        IdentityResponse primary,
        IdentityResponse previousPrimary) {
}
