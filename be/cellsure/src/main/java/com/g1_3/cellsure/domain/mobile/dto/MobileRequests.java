package com.g1_3.cellsure.domain.mobile.dto;

/** 앱 로그인·기기 요청(CELL-216). */
public final class MobileRequests {

    private MobileRequests() {
    }

    /** 딥링크로 받은 일회용 코드 */
    public record Exchange(String code) {
    }

    /** 개발 전용: Google 없이 이 사용자로 */
    public record DevToken(Long appUserId) {
    }

    /** 푸시 받을 기기. platform은 ANDROID만 */
    public record Device(String pushToken, String platform) {
    }
}
