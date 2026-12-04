package com.g1_3.cellsure.domain.upload.service;

import java.time.YearMonth;
import java.util.List;
import java.util.Optional;
import java.util.OptionalInt;
import java.util.Set;
import java.util.SortedMap;
import java.util.stream.Collectors;

import org.springframework.stereotype.Component;

import com.g1_3.cellsure.domain.parse.model.ParseWarningCode;
import com.g1_3.cellsure.domain.parse.service.WorkbookLoadService.Prepared;
import com.g1_3.cellsure.domain.upload.repository.UploadQueryRepository.LedgerAttribution;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.error.ErrorDetail;

/**
 * 월별 회차에는 그 달까지 실적이 채워진 파일만 받는다(12/3 PM 가드레일 2, D-18). 회차 YYYY-MM이면 답안지 머리글의
 * 실적 마지막 월도, 제출 때 지정한 해당월도 YYYY-MM이어야 한다. 지정 월로 머리글을 덮어써 다른 달 파일을 올리는 우회도 막는다.
 * 원본 저장·적재 전에 부른다. 회차 없는 기준선 업로드와 첨부2·3은 부르지 않는다.
 * 원장 연도 대조(12/3 연도 전환)는 첨부1 원장의 모든 업로드(기준선 포함)에서 고른 원장 연도의 계획 블록이 파일에 있는지 본다.
 * 올해 파일은 내년 계획 블록도 담아 내년 원장 기준선(F9)으로도 받는다. 월별 회신의 달은 회차 월 대조가 따로 막는다.
 * 원장 조직 대조(서버 QA 12/3, 마케팅본부 원장에 이동통신 파일)는 첨부1 원장의 모든 업로드에서 파일 줄의 사업부코드로 찾은
 * 조직(11/13 결정) 중 고른 원장의 조직이 하나도 없으면 막는다. 앱에 없는 코드는 기존대로 ORGANIZATION_NOT_FOUND 경고로 적재한다.
 */
@Component
public class CycleMonthGuard {

    static final String ORGANIZATION_MISMATCH = "ORGANIZATION_MISMATCH";

    /** 월별 회차 업로드(cycleMonth가 있을 때)만 확인한다. */
    public void require(Optional<YearMonth> cycleMonth, Integer submittedMonth, Prepared prepared) {
        cycleMonth.ifPresent(month -> require(month, submittedMonth, prepared.boundarySheet(), prepared.headerBoundary()));
    }

    /** 첨부1(전체 검토) 원장일 때만 확인한다. ledger가 비면 보지 않는다. */
    public void requireLedgerOrganization(Optional<LedgerAttribution> ledger, Prepared prepared) {
        ledger.ifPresent(l -> requireLedgerOrganization(l, prepared.organizations()));
    }

    /**
     * fileOrganizations: 파일 줄의 조직 id → 사업부코드.
     * shortcut: 원장 조직과 다른 조직이 섞인 파일은 받는다. 혼합 조직 파일 규칙(C-08, Q-C12)이 정해지면 함께 막는다.
     */
    public static void requireLedgerOrganization(LedgerAttribution ledger, SortedMap<Long, String> fileOrganizations) {
        if (fileOrganizations.isEmpty() || fileOrganizations.containsKey(ledger.organizationId())) {
            return;
        }
        String message = "고른 원장은 " + ledger.organizationName() + "(" + ledger.organizationKey()
                + ") 원장인데 파일의 사업부코드는 " + String.join(", ", fileOrganizations.values())
                + "입니다. 이 조직의 파일인지 확인해 주세요.";
        throw new BusinessException(ErrorCode.UPLOAD_BLOCKED, message,
                List.of(new ErrorDetail.UploadBlock(ORGANIZATION_MISMATCH, null, null, message)));
    }

    /** 첨부1(전체 검토) 원장일 때만 확인한다. ledgerYear가 비면 보지 않는다. */
    public void requireLedgerYear(OptionalInt ledgerYear, Prepared prepared) {
        ledgerYear.ifPresent(year -> requireLedgerYear(year, prepared.ledgerYears()));
    }

    public static void requireLedgerYear(int ledgerYear, Set<Integer> ledgerYears) {
        String message = null;
        String issueType = ParseWarningCode.BOUNDARY_MISMATCH.name();
        if (ledgerYears.isEmpty()) {
            issueType = ParseWarningCode.BOUNDARY_UNKNOWN.name();
            message = "블록 머리글에서 파일의 계획 연도를 읽지 못했습니다. 고른 원장은 " + ledgerYear + "년 원장입니다.";
        } else if (!ledgerYears.contains(ledgerYear)) {
            String years = ledgerYears.stream().sorted().map(String::valueOf).collect(Collectors.joining(", "));
            message = "고른 원장은 " + ledgerYear + "년 원장인데 파일에 " + ledgerYear + "년 계획 블록이 없습니다(파일의 계획 연도: "
                    + years + "). 맞는 연도의 원장을 골라 올려 주세요.";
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
