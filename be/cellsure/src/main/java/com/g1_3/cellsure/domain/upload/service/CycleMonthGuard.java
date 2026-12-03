package com.g1_3.cellsure.domain.upload.service;

import java.time.YearMonth;
import java.util.List;
import java.util.Optional;
import java.util.OptionalInt;

import org.springframework.stereotype.Component;

import com.g1_3.cellsure.domain.parse.model.ParseWarningCode;
import com.g1_3.cellsure.domain.parse.service.WorkbookLoadService.Prepared;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.error.ErrorDetail;

/**
 * 월별 회차에는 그 달까지 실적이 채워진 파일만 받는다(12/3 PM 가드레일 2, D-18). 회차 YYYY-MM이면 답안지 머리글의
 * 실적 마지막 월도, 제출 때 지정한 해당월도 YYYY-MM이어야 한다. 지정 월로 머리글을 덮어써 다른 달 파일을 올리는 우회도 막는다.
 * 원본 저장·적재 전에 부른다. 회차 없는 기준선 업로드와 첨부2·3은 부르지 않는다.
 * 원장 연도 대조(12/3 연도 전환)는 첨부1 원장의 모든 업로드(기준선 포함)에서 블록 머리글의 원장 연도가 고른 원장의 연도와 같은지 본다.
 */
@Component
public class CycleMonthGuard {

    /** 월별 회차 업로드(cycleMonth가 있을 때)만 확인한다. */
    public void require(Optional<YearMonth> cycleMonth, Integer submittedMonth, Prepared prepared) {
        cycleMonth.ifPresent(month -> require(month, submittedMonth, prepared.boundarySheet(), prepared.headerBoundary()));
    }

    /** 첨부1(전체 검토) 원장일 때만 확인한다. ledgerYear가 비면 보지 않는다. */
    public void requireLedgerYear(OptionalInt ledgerYear, Prepared prepared) {
        ledgerYear.ifPresent(year -> requireLedgerYear(year, prepared.fileYear()));
    }

    public static void requireLedgerYear(int ledgerYear, Optional<Integer> fileYear) {
        String message = null;
        String issueType = ParseWarningCode.BOUNDARY_MISMATCH.name();
        if (fileYear.isEmpty()) {
            issueType = ParseWarningCode.BOUNDARY_UNKNOWN.name();
            message = "블록 머리글에서 파일의 계획 연도를 정하지 못했습니다(같은 해의 계획·실적 블록이 하나여야 합니다). 고른 원장은 "
                    + ledgerYear + "년 원장입니다.";
        } else if (fileYear.get() != ledgerYear) {
            message = "고른 원장은 " + ledgerYear + "년 원장인데 파일은 " + fileYear.get() + "년 계획·실적 파일입니다. "
                    + fileYear.get() + "년 원장을 골라 올려 주세요.";
        }
        if (message != null) {
            throw new BusinessException(ErrorCode.UPLOAD_BLOCKED, message,
                    List.of(new ErrorDetail.UploadBlock(issueType, null, null, message)));
        }
    }

    public static void require(YearMonth cycleMonth, Integer submittedMonth, String sheet, Optional<YearMonth> header) {
        String message = null;
        String issueType = ParseWarningCode.BOUNDARY_MISMATCH.name();
        if (submittedMonth != null && submittedMonth != cycleMonth.getMonthValue()) {
            message = "제출 회차는 " + cycleMonth + "인데 지정한 해당월은 " + submittedMonth + "월입니다.";
        } else if (header.isEmpty()) {
            issueType = ParseWarningCode.BOUNDARY_UNKNOWN.name();
            message = "답안지 머리글에서 실적 마지막 월을 읽지 못했습니다. 제출 회차 " + cycleMonth + " 파일인지 확인해 주세요.";
        } else if (!header.get().equals(cycleMonth)) {
            message = "제출 회차는 " + cycleMonth + "인데 파일 답안지 머리글의 실적 마지막 월은 " + header.get() + "입니다.";
        }
        if (message != null) {
            throw new BusinessException(ErrorCode.UPLOAD_BLOCKED, message + " 회차 월까지 실적이 채워진 파일을 올려 주세요.",
                    List.of(new ErrorDetail.UploadBlock(issueType, sheet, null, message)));
        }
    }
}
