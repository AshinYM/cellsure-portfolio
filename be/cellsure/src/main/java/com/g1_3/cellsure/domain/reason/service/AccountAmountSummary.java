package com.g1_3.cellsure.domain.reason.service;

import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

import com.g1_3.cellsure.domain.gap.entity.ComparisonKind;
import com.g1_3.cellsure.domain.reason.dto.AccountAmountResponse;

/**
 * 소명에 묶인 갭 셀의 금액을 계정별로 합친다(FR-M3-08). 금액은 사용자에게 입력받지 않는다.
 * 합산 의미가 D-06 미결이라 AI/Data 제안(threshold_profile.json reporting)을 잠정 규칙으로 쓴다.
 * - 추정 변경(승인본 대비) 차액만 더한다. 계획 대비까지 더하면 지난 회차에 승인받은 변동을 두 번 센다
 * - 계정에 추정 변경 셀이 없거나 단위가 섞여 있으면 금액은 null이다. 0으로 채우지 않는다
 */
public final class AccountAmountSummary {

    static final ComparisonKind BASIS = ComparisonKind.PREVIOUS_VS_CURRENT;

    private AccountAmountSummary() {
    }

    /** 계정은 연결 셀에 처음 나온 순서대로 돌려준다. 계정 키가 없는 셀은 null 계정으로 모은다. */
    public static List<AccountAmountResponse> summarize(List<ReasonCell> cells) {
        Map<String, List<ReasonCell>> byAccount = new LinkedHashMap<>();
        for (ReasonCell cell : cells) {
            byAccount.computeIfAbsent(cell.accountKey(), key -> new ArrayList<>()).add(cell);
        }
        List<AccountAmountResponse> amounts = new ArrayList<>();
        byAccount.forEach((account, accountCells) -> amounts.add(new AccountAmountResponse(account, sum(accountCells))));
        return amounts;
    }

    private static BigDecimal sum(List<ReasonCell> cells) {
        List<ReasonCell> basis = cells.stream()
                .filter(cell -> cell.comparisonKind() == BASIS && cell.deltaValue() != null)
                .toList();
        Set<String> units = new HashSet<>();
        basis.forEach(cell -> units.add(cell.unitCode()));
        if (basis.isEmpty() || units.size() > 1) {
            return null;
        }
        return basis.stream().map(ReasonCell::deltaValue).reduce(BigDecimal.ZERO, BigDecimal::add);
    }
}
