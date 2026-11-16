package com.g1_3.cellsure.domain.parse.service;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import org.apache.poi.ss.usermodel.Row;
import org.apache.poi.ss.usermodel.Sheet;
import org.apache.poi.ss.usermodel.Workbook;

import com.g1_3.cellsure.domain.parse.layout.TemplateLayout.BudgetCodes;
import com.g1_3.cellsure.domain.parse.layout.TemplateLayout.CodeSheets;
import com.g1_3.cellsure.domain.parse.layout.TemplateLayout.OrganizationCodes;
import com.g1_3.cellsure.domain.parse.model.ParseWarning;
import com.g1_3.cellsure.domain.parse.model.ParseWarningCode;
import com.g1_3.cellsure.domain.parse.model.RowOrganization;

/**
 * 업로드 파일 안의 코드표 시트(D-19: 파일 내장). 회색 칸은 엑셀에 저장된 값이 아니라 이 표로 채운다(FR-M1-05).
 * 같은 코드가 여러 줄이면(예산코드는 GL코드마다 한 줄) 첫 줄을 쓴다. 중복 처리 규칙은 미결(D-19).
 */
record CodeBook(
        Map<String, RowOrganization> teamsByCode,
        Map<String, String> divisionCodesByName,
        Map<String, String> accountsByBudgetCode) {

    static CodeBook read(Workbook workbook, CodeSheets layout, List<ParseWarning> warnings) {
        Map<String, RowOrganization> teams = new HashMap<>();
        Map<String, String> divisions = new HashMap<>();
        Map<String, String> accounts = new HashMap<>();
        OrganizationCodes org = layout.organization();
        for (Row row : rows(workbook, org.sheet(), org.firstRow(), warnings)) {
            String teamCode = CellTexts.text(row, org.teamCodeColumn());
            String divisionCode = CellTexts.text(row, org.divisionCodeColumn());
            String divisionName = CellTexts.text(row, org.divisionNameColumn());
            if (teamCode != null) {
                teams.putIfAbsent(teamCode, new RowOrganization(divisionCode, divisionName,
                        CellTexts.text(row, org.headquartersCodeColumn()), CellTexts.text(row, org.headquartersNameColumn()),
                        teamCode, CellTexts.text(row, org.teamNameColumn())));
            }
            if (divisionName != null && divisionCode != null) {
                divisions.putIfAbsent(divisionName, divisionCode);
            }
        }
        BudgetCodes budget = layout.budget();
        for (Row row : rows(workbook, budget.sheet(), budget.firstRow(), warnings)) {
            String budgetCode = CellTexts.text(row, budget.budgetCodeColumn());
            String account = CellTexts.text(row, budget.accountColumn());
            if (budgetCode != null && account != null) {
                accounts.putIfAbsent(budgetCode, account);
            }
        }
        return new CodeBook(Map.copyOf(teams), Map.copyOf(divisions), Map.copyOf(accounts));
    }

    Optional<RowOrganization> team(String teamCode) {
        return Optional.ofNullable(teamsByCode.get(teamCode));
    }

    Optional<String> divisionCode(String divisionName) {
        return Optional.ofNullable(divisionCodesByName.get(divisionName));
    }

    Optional<String> account(String budgetCode) {
        return Optional.ofNullable(accountsByBudgetCode.get(budgetCode));
    }

    private static List<Row> rows(Workbook workbook, String sheetName, int firstRow, List<ParseWarning> warnings) {
        Sheet sheet = workbook.getSheet(sheetName);
        if (sheet == null) {
            warnings.add(new ParseWarning(ParseWarningCode.SHEET_MISSING, sheetName, null, "코드표 시트가 없습니다."));
            return List.of();
        }
        List<Row> rows = new ArrayList<>();
        for (Row row : sheet) {
            if (row.getRowNum() >= firstRow - 1) {
                rows.add(row);
            }
        }
        return rows;
    }
}
