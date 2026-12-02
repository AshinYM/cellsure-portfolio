package com.g1_3.cellsure.domain.user.dto;

/**
 * 책임 정 교체 요청(12/3 계약 확정, API 번호는 PM 확정 예정). 기존 정 해제와 새 정 지정을 한 번에 처리한다.
 * 기존 정이 있으면 current_primary_* 세 값을 모두 보내고, 없으면 모두 비운다. 일부만 보내면 INVALID_REQUEST,
 * 기존 정이 있는데 모두 비우면 CONFLICT라 기존 정을 덮어쓸 수 없다.
 */
public record PrimaryReplacementRequest(
        /** 새 정 */
        Long appUserId,
        Integer appUserRowVersion,
        /** 화면이 본 기존 정. 지금 활성 정과 다르면 CONFLICT */
        Long currentPrimaryAppUserId,
        Integer currentPrimaryOrganizationMemberRowVersion,
        /** 기존 정을 해제(RELEASE)할지 부(BACKUP)로 내릴지 */
        PreviousPrimaryAfter currentPrimaryAfter) {

    public enum PreviousPrimaryAfter {
        RELEASE,
        BACKUP
    }
}
