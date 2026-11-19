package com.g1_3.cellsure.domain.parse.service;

import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.time.Clock;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.function.BiFunction;
import java.util.function.LongFunction;
import java.util.stream.Collectors;

import org.apache.poi.ss.usermodel.Workbook;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.parse.layout.Attachment2Layout;
import com.g1_3.cellsure.domain.parse.layout.Attachment3Layout;
import com.g1_3.cellsure.domain.parse.layout.TemplateLayout;
import com.g1_3.cellsure.domain.parse.layout.TemplateLayout.DataSheet;
import com.g1_3.cellsure.domain.parse.model.ParseWarning;
import com.g1_3.cellsure.domain.parse.model.ParsedWorkbook;
import com.g1_3.cellsure.domain.parse.model.ParsedWorkbook.ReadSheet;
import com.g1_3.cellsure.domain.parse.repository.ParseResultRepository;
import com.g1_3.cellsure.domain.parse.repository.ParseResultRepository.NewCellValue;
import com.g1_3.cellsure.domain.parse.repository.ParseResultRepository.NewDataRow;
import com.g1_3.cellsure.domain.parse.repository.ParseResultRepository.NewParseIssue;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 업로드한 파일을 양식 설정대로 해석해 한 실행(parse_runs)으로 적재한다(CELL-65, API-UP-03의 "파싱 시작" 뒤 단계).
 * 숫자마다 파일(버전→file_assets)·시트(version_sheets)·셀(cell_value_source_cell)로 원본을 추적할 수 있다(NFR-03).
 * 해석하지 못한 파일은 아무것도 남기지 않고 UNREADABLE_FILE이다. 확장자·내용 검사는 업로드 때 한다(WorkbookFileCheck).
 * 확인 필요 칸은 적재하고 경고를 parse_issues에 남긴다(FR-M1-12).
 */
@Service
public class WorkbookLoadService {

    public static final String PARSER_VERSION = "workbook-parser/1";
    static final String SUCCEEDED = "SUCCEEDED";
    static final String DETAIL = "DETAIL";
    static final String RECOGNIZED = "RECOGNIZED";
    static final String NEEDS_REVIEW = "NEEDS_REVIEW";
    /** 확인 필요 칸은 경고만 하고 적재를 막지 않는다(FR-M1-12). 차단할 형식 오류 판정은 CELL-90이 한다. */
    static final String WARNING = "WARNING";
    static final String DETAIL_MESSAGE = "message";
    /** 시트 누락처럼 저장된 시트가 없는 경고도 어느 시트인지 알 수 있게 이름을 남긴다. */
    static final String DETAIL_SHEET = "sheet";

    private final WorkbookParser parser;
    private final ParseResultRepository repository;
    private final Clock clock;

    public WorkbookLoadService(WorkbookParser parser, ParseResultRepository repository, Clock clock) {
        this.parser = parser;
        this.repository = repository;
        this.clock = clock;
    }

    /** warnings는 파서와 적재가 남긴 경고이며 parse_issues에 같은 내용이 저장된다. */
    public record LoadResult(long parseRunId, int candidateCellCount, int recognizedCellCount,
            List<ParseWarning> warnings) {

        public LoadResult {
            warnings = List.copyOf(warnings);
        }
    }

    @Transactional
    public LoadResult load(long documentVersionId, long templateRevisionId, InputStream file) {
        Integer throughMonth = repository.findVersion(documentVersionId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND))
                .actualThroughMonth();
        String mappingRules = repository.findMappingRules(templateRevisionId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        OffsetDateTime startedAt = OffsetDateTime.now(clock);
        return switch (TemplateLayout.templateKey(mappingRules)) {
            case Attachment2Layout.TEMPLATE_KEY -> {
                Attachment2Layout layout = Attachment2Layout.fromJson(mappingRules);
                yield loadParseOnly(documentVersionId, templateRevisionId, file, startedAt, layout,
                        (workbook, warnings) -> Attachment2Reader.read(layout, workbook, warnings));
            }
            case Attachment3Layout.TEMPLATE_KEY -> {
                Attachment3Layout layout = Attachment3Layout.fromJson(mappingRules);
                yield loadParseOnly(documentVersionId, templateRevisionId, file, startedAt, layout,
                        (workbook, warnings) -> Attachment3Reader.read(layout, workbook, warnings));
            }
            default -> loadAttachment1(documentVersionId, templateRevisionId, file, startedAt,
                    TemplateLayout.fromJson(mappingRules), throughMonth);
        };
    }

    private LoadResult loadAttachment1(long documentVersionId, long templateRevisionId, InputStream file,
            OffsetDateTime startedAt, TemplateLayout layout, Integer throughMonth) {
        ParsedWorkbook parsed = parser.parse(layout, file, throughMonth);
        requireTemplateSheets(parsed.sheets());
        List<ParseWarning> warnings = new ArrayList<>(parsed.warnings());
        Map<String, Long> organizationIds = repository.findOrganizationIds(NormalizedRows.divisionCodes(parsed.rows()));
        List<NormalizedRows.Row> rows = NormalizedRows.of(layout, parsed.rows(), organizationIds, warnings);
        return store(documentVersionId, templateRevisionId, startedAt, rows, warnings,
                parseRunId -> insertSheets(parseRunId, layout, parsed));
    }

    /** 첨부2·3은 승인 흐름이 없어 조직 대조 없이 시트의 줄을 그대로 적재한다(CELL-91, FR-E1-01·04). */
    private LoadResult loadParseOnly(long documentVersionId, long templateRevisionId, InputStream file,
            OffsetDateTime startedAt, Object layout, BiFunction<Workbook, List<ParseWarning>, FormCells.Read> reader) {
        List<ParseWarning> warnings = new ArrayList<>();
        FormCells.Read read;
        try (Workbook workbook = WorkbookParser.open(file)) {
            read = reader.apply(workbook, warnings);
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
        requireTemplateSheets(read.sheets());
        return store(documentVersionId, templateRevisionId, startedAt, read.rows(), warnings,
                parseRunId -> read.sheets().stream().collect(Collectors.toMap(ReadSheet::name, sheet -> repository
                        .insertVersionSheet(parseRunId, sheet.name(), sheet.order(), DETAIL, layout, sheet.display()))));
    }

    /**
     * 양식 판별(FR-E1-02): 업로드 때 고른 양식의 데이터 시트가 파일에 하나도 없으면 다른 양식 파일로 보고 거부한다.
     * 일부만 없으면 시트 누락 경고로 적재한다. 자동 판별 여부는 미결(C-06)이라 사용자가 고른 양식을 확인만 한다.
     */
    private static void requireTemplateSheets(List<ReadSheet> sheets) {
        if (sheets.isEmpty()) {
            throw new BusinessException(ErrorCode.UNREADABLE_FILE,
                    "선택한 양식의 시트가 파일에 없습니다. 양식 종류를 확인하세요.");
        }
    }

    private LoadResult store(long documentVersionId, long templateRevisionId, OffsetDateTime startedAt,
            List<NormalizedRows.Row> rows, List<ParseWarning> warnings, LongFunction<Map<String, Long>> insertSheets) {
        // 인식률(D-08) = 후보 칸 가운데 조직·계정·기간·단위를 확정한 칸 / 후보 칸. 후보가 아닌 칸도 적재는 한다.
        List<NormalizedRows.Cell> candidates = rows.stream().flatMap(row -> row.cells().stream())
                .filter(NormalizedRows.Cell::candidate).toList();
        int recognized = (int) candidates.stream().filter(NormalizedRows.Cell::recognized).count();
        long parseRunId = repository.insertParseRun(documentVersionId, templateRevisionId, PARSER_VERSION, SUCCEEDED,
                candidates.size(), recognized, startedAt, OffsetDateTime.now(clock));
        Map<String, Long> sheetIds = insertSheets.apply(parseRunId);
        insertRows(parseRunId, rows, sheetIds);
        repository.insertParseIssues(parseRunId, warnings.stream().map(w -> new NewParseIssue(sheetIds.get(w.sheet()),
                w.cell(), w.code().name(), WARNING, detail(w))).toList());
        return new LoadResult(parseRunId, candidates.size(), recognized, warnings);
    }

    private static Map<String, String> detail(ParseWarning warning) {
        return warning.sheet() == null
                ? Map.of(DETAIL_MESSAGE, warning.detail())
                : Map.of(DETAIL_MESSAGE, warning.detail(), DETAIL_SHEET, warning.sheet());
    }

    private Map<String, Long> insertSheets(long parseRunId, TemplateLayout layout, ParsedWorkbook parsed) {
        Map<String, DataSheet> layouts = new HashMap<>();
        layout.dataSheets().forEach(sheet -> layouts.put(sheet.sheet(), sheet));
        Map<String, Long> ids = new HashMap<>();
        for (ParsedWorkbook.ReadSheet sheet : parsed.sheets()) {
            ids.put(sheet.name(), repository.insertVersionSheet(parseRunId, sheet.name(), sheet.order(), DETAIL,
                    layouts.get(sheet.name()), sheet.display()));
        }
        return ids;
    }

    private void insertRows(long parseRunId, List<NormalizedRows.Row> rows, Map<String, Long> sheetIds) {
        List<NewCellValue> cellValues = new ArrayList<>();
        for (NormalizedRows.Row row : rows) {
            long dataRowId = repository.insertDataRow(parseRunId, new NewDataRow(sheetIds.get(row.sheet()),
                    row.organizationId(), row.sourceRow(), row.businessKey(), row.accountKey(), row.rowRole(),
                    row.dimensions()));
            for (NormalizedRows.Cell cell : row.cells()) {
                cellValues.add(new NewCellValue(dataRowId, cell.sourceCell(), cell.periodStart(), cell.periodEnd(),
                        cell.periodKind(), cell.valueType(), cell.valueKind(), cell.unitCode(), cell.normalizedValue(),
                        cell.rawValue(), cell.unitMultiplier(), cell.recognized() ? RECOGNIZED : NEEDS_REVIEW));
            }
        }
        repository.insertCellValues(parseRunId, cellValues);
    }
}
