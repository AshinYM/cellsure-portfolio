package com.g1_3.cellsure.domain.parse.layout;

import java.io.IOException;
import java.io.InputStream;
import java.math.BigDecimal;
import java.util.List;
import java.util.Map;
import java.util.Objects;

import tools.jackson.core.JacksonException;
import tools.jackson.databind.DeserializationFeature;
import tools.jackson.databind.PropertyNamingStrategies;
import tools.jackson.databind.json.JsonMapper;

/**
 * 양식마다 "읽는 법"을 적은 양식 설정(FR-M1-01, FN-UP-02).
 * 설정 필드의 물리 구조가 미정이라 우선 JSON 파일로 두고, 같은 JSON을 template_revisions.mapping_rules에 넣을 수 있게 한다.
 * 행 번호는 엑셀에 보이는 1부터, 열은 엑셀 열 문자(A, B, ...)로 적는다.
 */
public record TemplateLayout(
        String templateKey,
        CodeSheets codeSheets,
        BoundarySheet boundarySheet,
        List<DataSheet> dataSheets) {

    private static final JsonMapper JSON = JsonMapper.builder()
            .propertyNamingStrategy(PropertyNamingStrategies.SNAKE_CASE)
            .enable(DeserializationFeature.FAIL_ON_UNKNOWN_PROPERTIES)
            .build();

    public TemplateLayout {
        Objects.requireNonNull(templateKey, "template_key");
        Objects.requireNonNull(codeSheets, "code_sheets");
        dataSheets = List.copyOf(dataSheets);
    }

    public static TemplateLayout fromClasspath(String resource) {
        try (InputStream in = TemplateLayout.class.getClassLoader().getResourceAsStream(resource)) {
            if (in == null) {
                throw new IllegalStateException("양식 설정 파일이 없습니다: " + resource);
            }
            return JSON.readValue(in, TemplateLayout.class);
        } catch (IOException e) {
            throw new IllegalStateException("양식 설정 파일을 읽지 못했습니다: " + resource, e);
        }
    }

    /** mapping_rules의 template_key(ATTACHMENT_1·2·3). 형식이 틀리면 IllegalArgumentException. */
    public static String templateKey(String mappingRules) {
        try {
            return String.valueOf(JSON.readValue(mappingRules, Map.class).get("template_key"));
        } catch (JacksonException | NullPointerException e) {
            throw new IllegalArgumentException("양식 설정을 읽지 못했습니다.", e);
        }
    }

    /** 첨부1 외 양식 설정(Attachment2Layout 등)을 같은 규칙(snake_case, 모르는 필드 거부)으로 읽는다. */
    static <T> T read(String mappingRules, Class<T> type) {
        try {
            return JSON.readValue(mappingRules, type);
        } catch (JacksonException | NullPointerException e) {
            throw new IllegalArgumentException("양식 설정을 읽지 못했습니다.", e);
        }
    }

    /** template_revisions.mapping_rules에 저장된 설정을 읽는다. 형식이 틀리면 IllegalArgumentException. */
    public static TemplateLayout fromJson(String mappingRules) {
        try {
            return JSON.readValue(mappingRules, TemplateLayout.class);
        } catch (JacksonException | NullPointerException e) {
            throw new IllegalArgumentException("양식 설정을 읽지 못했습니다.", e);
        }
    }

    /** 회색 칸을 채울 때 조회하는 코드표. 원천은 업로드 파일 안의 코드표 시트다(D-19, 파일 내장으로 결정). */
    public record CodeSheets(OrganizationCodes organization, BudgetCodes budget) {
        public CodeSheets {
            Objects.requireNonNull(organization, "organization");
            Objects.requireNonNull(budget, "budget");
        }
    }

    public record OrganizationCodes(
            String sheet,
            int firstRow,
            String divisionCodeColumn,
            String divisionNameColumn,
            String headquartersCodeColumn,
            String headquartersNameColumn,
            String teamCodeColumn,
            String teamNameColumn) {
    }

    public record BudgetCodes(String sheet, int firstRow, String budgetCodeColumn, String accountColumn) {
    }

    /** 실적·추정 경계 월을 읽는 머리글(FR-M1-07). 연도·종류·월이 칸마다 적혀 있다. */
    public record BoundarySheet(String sheet, int yearRow, int kindRow, int monthRow) {
    }

    /**
     * 값을 읽는 시트. blockRow의 "'26년 실적" 같은 머리글이 연도 블록의 시작(연간 칸)이고,
     * monthRow의 "1월"~"12월"이 그 블록의 월이다(FR-M1-06).
     * unitMultiplier는 입력값을 정규 단위 천원으로 바꾸는 배수다(천원 입력 1, 억원 입력 100000). 없으면 1(AD-09).
     * labelRow는 열 이름이 적힌 행이다. 데이터 줄에서 이 행에 이름이 없는 열에 값이 있으면 입력 칸이 아닌 곳의 입력이다(E24).
     * 열 이름이 여러 행에 나뉜 시트는 비워 두며, 그러면 이 검사를 하지 않는다.
     * extraKeyColumns는 rowKey의 두 칸 뒤에 원문 그대로 더해 줄 키를 만드는 열이다(GD-9, 11/18 PM 결정).
     * 첨부1은 OpEx 실행과제Code(H), 매출 중분류·소분류(C·D). 없으면 rowKey의 두 칸만 쓴다(그 전에 확정한 양식 개정).
     * lastDataRow는 답안지가 합산하는 마지막 행이다. 그 아래 줄은 읽지도 오류로 보지도 않는다(E5, FR-M1-14). 없으면 끝까지 읽는다.
     * lookups는 입력 코드 열과 그 코드로 조회하는 수식 열이다. 조회 결과가 일부 줄에서만 #N/A이면 누락·오입력으로 본다
     * (11/18 PM 합의, FN-UP-05). 없으면 이 검사를 하지 않는다.
     */
    public record DataSheet(
            String sheet,
            int blockRow,
            int monthRow,
            int firstDataRow,
            RowKey rowKey,
            String teamCodeColumn,
            String budgetCodeColumn,
            String organizationNameColumn,
            String accountColumn,
            BigDecimal unitMultiplier,
            Integer labelRow,
            List<String> extraKeyColumns,
            Integer lastDataRow,
            List<Lookup> lookups) {

        public DataSheet {
            Objects.requireNonNull(sheet, "sheet");
            Objects.requireNonNull(rowKey, "row_key");
            extraKeyColumns = extraKeyColumns == null ? List.of() : List.copyOf(extraKeyColumns);
            lookups = lookups == null ? List.of() : List.copyOf(lookups);
            if (lastDataRow != null && lastDataRow < firstDataRow) {
                throw new IllegalArgumentException(sheet + ": last_data_row는 first_data_row보다 작을 수 없습니다.");
            }
            unitMultiplier = unitMultiplier == null ? BigDecimal.ONE : unitMultiplier;
            if (unitMultiplier.signum() <= 0) {
                throw new IllegalArgumentException(sheet + ": unit_multiplier는 0보다 커야 합니다.");
            }
            boolean complete = switch (rowKey) {
                case TEAM_BUDGET_CODE -> teamCodeColumn != null && budgetCodeColumn != null;
                case ORGANIZATION_ACCOUNT_LABEL -> organizationNameColumn != null && accountColumn != null;
            };
            if (!complete) {
                throw new IllegalArgumentException(sheet + ": " + rowKey + "에 필요한 열이 설정되지 않았습니다.");
            }
        }

        public DataSheet(String sheet, int blockRow, int monthRow, int firstDataRow, RowKey rowKey,
                String teamCodeColumn, String budgetCodeColumn, String organizationNameColumn, String accountColumn,
                BigDecimal unitMultiplier, Integer labelRow) {
            this(sheet, blockRow, monthRow, firstDataRow, rowKey, teamCodeColumn, budgetCodeColumn,
                    organizationNameColumn, accountColumn, unitMultiplier, labelRow, null);
        }

        public DataSheet(String sheet, int blockRow, int monthRow, int firstDataRow, RowKey rowKey,
                String teamCodeColumn, String budgetCodeColumn, String organizationNameColumn, String accountColumn,
                BigDecimal unitMultiplier, Integer labelRow, List<String> extraKeyColumns) {
            this(sheet, blockRow, monthRow, firstDataRow, rowKey, teamCodeColumn, budgetCodeColumn,
                    organizationNameColumn, accountColumn, unitMultiplier, labelRow, extraKeyColumns, null, null);
        }

        /** 1부터 센 행 번호가 읽을 범위 안인지(E5). */
        public boolean inRange(int sourceRow) {
            return sourceRow >= firstDataRow && (lastDataRow == null || sourceRow <= lastDataRow);
        }
    }

    /** 입력 코드 열(codeColumn)과 그 코드로 코드표를 조회하는 수식 열(resultColumns). 예: 팀Code F → 사업부명·실본부명·팀명 D·E·G. */
    public record Lookup(String codeColumn, List<String> resultColumns) {

        public Lookup {
            Objects.requireNonNull(codeColumn, "code_column");
            resultColumns = resultColumns == null ? List.of() : List.copyOf(resultColumns);
        }
    }

    /** 한 줄의 조직·계정을 무엇으로 알아보는지. */
    public enum RowKey {
        /** 팀코드와 예산코드를 코드표에서 조회한다(OpEx 세부). */
        TEAM_BUDGET_CODE,
        /** 조직명으로 사업부코드를 조회하고, 관리분류 라벨을 계정으로 쓴다(매출 세부). */
        ORGANIZATION_ACCOUNT_LABEL
    }
}
