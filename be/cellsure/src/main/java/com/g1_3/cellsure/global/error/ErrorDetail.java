package com.g1_3.cellsure.global.error;

/**
 * 오류 응답의 위치별 사유(error.details 한 건). 업로드 차단(UPLOAD_BLOCKED)이 형식 오류 위치를 알릴 때 쓴다.
 * sheet·cell은 파일 전체에 대한 사유면 null이다. message에는 사용자가 올린 파일의 값만 담고 다른 원문은 넣지 않는다.
 */
public record ErrorDetail(String issueType, String sheet, String cell, String message) {
}
