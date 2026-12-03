package com.g1_3.cellsure.domain.parse.service;

import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.nio.file.Path;
import java.time.Clock;
import java.time.OffsetDateTime;
import java.time.YearMonth;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Collections;
import java.util.SortedSet;
import java.util.SortedMap;
import java.util.TreeMap;
import java.util.Map;
import java.util.Optional;
import java.util.function.BiFunction;
import java.util.function.LongFunction;
import java.util.function.Supplier;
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
import com.g1_3.cellsure.global.error.ErrorDetail;

/**
 * 업로드한 파일을 양식 설정대로 해석해 한 실행(parse_runs)으로 적재한다(CELL-65, API-UP-03의 "파싱 시작" 뒤 단계).
 * 숫자마다 파일(버전→file_assets)·시트(version_sheets)·셀(cell_value_source_cell)로 원본을 추적할 수 있다(NFR-03).
 * 해석하지 못한 파일은 아무것도 남기지 않고 UNREADABLE_FILE이다. 확장자·내용 검사는 업로드 때 한다(WorkbookFileCheck).
 * 첨부1은 형식 오류(FileBlockPolicy)가 하나라도 있으면 아무것도 적재하지 않고 UPLOAD_BLOCKED로 위치·사유를 알린다(FN-UP-05).
 * 그 밖의 확인 필요 칸은 적재하고 경고를 parse_issues에 남긴다(FR-M1-12).
 */
@Service
public class WorkbookLoadService {

    /** 2: 인식률 분모(D-08) 정렬·빈 줄 E6 경고·파일 단위 차단 뒤의 적재. 이전 적재본과 구분한다(AI/Data BE-03). */
    public static final String PARSER_VERSION = "workbook-parser/2";
    static final String SUCCEEDED = "SUCCEEDED";
    static final String DETAIL = "DETAIL";
    static final String RECOGNIZED = "RECOGNIZED";
    static final String NEEDS_REVIEW = "NEEDS_REVIEW";
    /** 적재까지 간 경고는 모두 확인 필요(WARNING)다. 막는 형식 오류는 적재 전에 UPLOAD_BLOCKED로 끝난다. */
    static final String WARNING = "WARNING";
    /** 차단 응답에 담는 위치 수 한도. 넘으면 앞에서부터 이만큼만 담고 전체 건수는 메시지로 알린다. */
    static final int MAX_BLOCK_DETAILS = 100;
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

    /**
     * 적재 전에 해석까지 마친 파일. 업로드는 이것을 원장 잠금 트랜잭션 밖에서 만들고 {@link #store}만 트랜잭션 안에서 부른다.
     * 내용은 이 패키지 밖에 드러내지 않는다.
     */
    public static final class Prepared {

        private final long templateRevisionId;
        private final OffsetDateTime startedAt;
        private final List<NormalizedRows.Row> rows;
        private final List<ParseWarning> warnings;
        private final LongFunction<Map<String, Long>> insertSheets;
        private final String boundarySheet;
        private final YearMonth headerBoundary;
        private final SortedSet<Integer> ledgerYears;

        private Prepared(long templateRevisionId, OffsetDateTime startedAt, List<NormalizedRows.Row> rows,
                List<ParseWarning> warnings, LongFunction<Map<String, Long>> insertSheets, String boundarySheet,
                YearMonth headerBoundary, SortedSet<Integer> ledgerYears) {
            this.templateRevisionId = templateRevisionId;
            this.startedAt = startedAt;
            this.rows = List.copyOf(rows);
            this.warnings = List.copyOf(warnings);
            this.insertSheets = insertSheets;
            this.boundarySheet = boundarySheet;
            this.headerBoundary = headerBoundary;
            this.ledgerYears = ledgerYears;
        }

        /** 실적·추정 경계 월을 읽는 시트(첨부1 답안지). 첨부2·3은 null. */
        public String boundarySheet() {
            return boundarySheet;
        }

        /** 답안지 머리글에서 읽은 실적 마지막 월. 제출 때 지정한 월과 무관하다. 못 읽었거나 첨부2·3이면 비어 있다. */
        public Optional<YearMonth> headerBoundary() {
            return Optional.ofNullable(headerBoundary);
        }

        /** 이 파일을 받을 수 있는 원장 연도(계획 블록이 있는 해). 못 읽었거나 첨부2·3이면 비어 있다. */
        public SortedSet<Integer> ledgerYears() {
            return ledgerYears == null ? Collections.emptySortedSet() : ledgerYears;
        }

        /** 줄의 사업부코드로 찾은 조직 id → 사업부코드. 앱에 없는 코드의 줄과 첨부2·3은 빠진다. */
        public SortedMap<Long, String> organizations() {
            TreeMap<Long, String> organizations = rows.stream().filter(row -> row.organizationId() != null)
                    .collect(Collectors.toMap(NormalizedRows.Row::organizationId,
                            row -> row.dimensions().getOrDefault(NormalizedRows.DIVISION_CODE, ""), (a, b) -> a,
                            TreeMap::new));
            return Collections.unmodifiableSortedMap(organizations);
        }
    }

    /** 기존 버전에 다시 적재할 때(시험·샘플 대조). 업로드는 {@link #prepare}와 {@link #store}를 나눠 부른다. */
    @Transactional
    public LoadResult load(long documentVersionId, long templateRevisionId, InputStream file) {
        Integer throughMonth = repository.findVersion(documentVersionId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND))
                .actualThroughMonth();
        return store(documentVersionId, prepare(templateRevisionId, throughMonth, () -> WorkbookParser.open(file)));
    }

    /**
     * 파일을 양식 설정대로 해석하고 정규화한다. DB는 읽기만 하므로(양식 설정·조직 코드) 트랜잭션 없이 부른다.
     * 해석할 수 없거나(UNREADABLE_FILE) 형식 오류로 막히면(UPLOAD_BLOCKED) 여기서 끝난다.
     */
    public Prepared prepare(long templateRevisionId, Integer throughMonth, Path file) {
        return prepare(templateRevisionId, throughMonth, () -> WorkbookParser.open(file));
    }

    private Prepared prepare(long templateRevisionId, Integer throughMonth, Supplier<Workbook> file) {
        String mappingRules = repository.findMappingRules(templateRevisionId)
                .orElseThrow(() -> new BusinessException(ErrorCode.NOT_FOUND));
        OffsetDateTime startedAt = OffsetDateTime.now(clock);
        return switch (TemplateLayout.templateKey(mappingRules)) {
            case Attachment2Layout.TEMPLATE_KEY -> {
                Attachment2Layout layout = Attachment2Layout.fromJson(mappingRules);
                yield prepareParseOnly(templateRevisionId, file, startedAt, layout,
                        (workbook, warnings) -> Attachment2Reader.read(layout, workbook, warnings));
            }
            case Attachment3Layout.TEMPLATE_KEY -> {
                Attachment3Layout layout = Attachment3Layout.fromJson(mappingRules);
                yield prepareParseOnly(templateRevisionId, file, startedAt, layout,
                        (workbook, warnings) -> Attachment3Reader.read(layout, workbook, warnings));
            }
            default -> prepareAttachment1(templateRevisionId, file, startedAt, TemplateLayout.fromJson(mappingRules),
                    throughMonth);
        };
    }

    /** 해석한 결과를 한 파싱 실행으로 적재한다. 호출한 쪽의 트랜잭션(업로드)에 함께 묶인다. */
    @Transactional
    public LoadResult store(long documentVersionId, Prepared prepared) {
        return insert(documentVersionId, prepared.templateRevisionId, prepared.startedAt, prepared.rows,
                prepared.warnings, prepared.insertSheets);
    }

    private Prepared prepareAttachment1(long templateRevisionId, Supplier<Workbook> file, OffsetDateTime startedAt,
            TemplateLayout layout, Integer throughMonth) {
        ParsedWorkbook parsed = parser.parse(layout, file, throughMonth);
        requireTemplateSheets(parsed.sheets());
        List<ParseWarning> warnings = new ArrayList<>(parsed.warnings());
        Map<String, Long> organizationIds = repository.findOrganizationIds(NormalizedRows.divisionCodes(parsed.rows()));
        List<NormalizedRows.Row> rows = NormalizedRows.of(layout, parsed.rows(), organizationIds, warnings);
        requireNotBlocked(warnings);
        return new Prepared(templateRevisionId, startedAt, rows, warnings,
                parseRunId -> insertSheets(parseRunId, layout, parsed),
                layout.boundarySheet() == null ? null : layout.boundarySheet().sheet(), parsed.headerBoundary(),
                parsed.ledgerYears());
    }

    /** 첨부2·3은 승인 흐름이 없어 조직 대조 없이 시트의 줄을 그대로 적재한다(CELL-91, FR-E1-01·04). */
    private Prepared prepareParseOnly(long templateRevisionId, Supplier<Workbook> file, OffsetDateTime startedAt,
            Object layout, BiFunction<Workbook, List<ParseWarning>, FormCells.Read> reader) {
        List<ParseWarning> warnings = new ArrayList<>();
        FormCells.Read read;
        try (Workbook workbook = file.get()) {
            read = reader.apply(workbook, warnings);
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
        requireTemplateSheets(read.sheets());
        return new Prepared(templateRevisionId, startedAt, read.rows(), warnings,
                parseRunId -> read.sheets().stream().collect(Collectors.toMap(ReadSheet::name, sheet -> repository
                        .insertVersionSheet(parseRunId, sheet.name(), sheet.order(), DETAIL, layout, sheet.display()))),
                null, null, null);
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

    private LoadResult insert(long documentVersionId, long templateRevisionId, OffsetDateTime startedAt,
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

    /**
     * FN-UP-05: 형식 오류가 있으면 부분 적재·갭 계산·인식률 측정 없이 끝낸다. 업로드 트랜잭션도 함께 되돌린다.
     * 차단 기준(오류정의서 E 번호)은 첨부1 양식 기준이라 첨부1에만 적용한다. 첨부2·3은 경고 후 적재를 유지한다.
     */
    private static void requireNotBlocked(List<ParseWarning> warnings) {
        List<ParseWarning> blocking = FileBlockPolicy.blocking(warnings);
        if (blocking.isEmpty()) {
            return;
        }
        List<ErrorDetail> details = blocking.stream().limit(MAX_BLOCK_DETAILS)
                .map(w -> (ErrorDetail) new ErrorDetail.UploadBlock(w.code().name(), w.sheet(), w.cell(), w.detail()))
                .toList();
        throw new BusinessException(ErrorCode.UPLOAD_BLOCKED,
                "파일 형식 오류 " + blocking.size() + "건으로 받지 않았습니다. 표시된 위치를 고친 뒤 다시 올리세요.", details);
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
