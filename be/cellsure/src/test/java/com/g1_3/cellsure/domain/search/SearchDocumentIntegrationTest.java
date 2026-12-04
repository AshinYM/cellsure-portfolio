package com.g1_3.cellsure.domain.search;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.junit.jupiter.api.Assumptions.assumeFalse;
import static org.junit.jupiter.api.Assumptions.assumeTrue;

import java.sql.Timestamp;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.search.dto.PendingSearchDocument;
import com.g1_3.cellsure.domain.search.dto.SearchDocumentWrite;
import com.g1_3.cellsure.domain.search.dto.SimilarReasonRequest;
import com.g1_3.cellsure.domain.search.dto.SimilarReasonResponse;
import com.g1_3.cellsure.domain.search.service.SearchDocumentService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 소명 검색 문서(ERD search_documents, WBS 4.6.1, RAG 2단계 12/4).
 * - 색인 대상: 승인된 버전의 최신 제출 원문 소명(ORIGINAL). ERD 규칙대로 승인 사건을 함께 적는다(승인본 기본, Q-T3 안 A)
 * - 벡터는 search_document_vectors에 real[]로 둔다. pgvector가 없는 DB(개발·CI의 postgres:17)에서도 마이그레이션·적재가 돈다
 * - 검색은 pgvector가 있을 때만 DB가 거리를 계산하고, 없으면 503(AX는 키워드 검색으로 대체). 경영기획만(API-GP-06과 같다)
 */
@SpringBootTest
@Transactional
class SearchDocumentIntegrationTest {

    static final int YEAR = 2098;
    static final String MODEL = "text-embedding-3-large@1536";

    @Autowired JdbcTemplate jdbc;
    @Autowired SearchDocumentService service;

    long planner;
    long member;
    long ledger;
    long template;
    long policy;
    long september;
    long october;

    @BeforeEach
    void setUp() {
        planner = user("it-search-planner", "PLANNER");
        member = user("it-search-member", "ORG_MEMBER");
        template = jdbc.queryForObject("""
                insert into templates (template_key, template_name, template_subject_kind, template_workflow_scope)
                values ('IT-SEARCH', '첨부1', 'TEAM', 'FULL_REVIEW') returning template_id
                """, Long.class);
        policy = jdbc.queryForObject("""
                insert into gap_policies (gap_policy_revision_no, gap_policy_threshold_operator,
                    gap_policy_exception_rules, gap_policy_ping_rules, app_user_id)
                select coalesce(max(gap_policy_revision_no), 0) + 1, 'OR', '{}'::jsonb, '{}'::jsonb, ?
                from gap_policies returning gap_policy_id
                """, Long.class, planner);
        long organization = jdbc.queryForObject("""
                insert into organizations (organization_key, organization_kind, organization_name)
                values ('IT-SEARCH-A', 'TEAM', '검색A') returning organization_id
                """, Long.class);
        ledger = jdbc.queryForObject("""
                insert into ledgers (organization_id, template_id, ledger_planning_year, ledger_name)
                values (?, ?, ?, 'IT') returning ledger_id
                """, Long.class, organization, template, YEAR);
        september = cycle(policy, 9);
        october = cycle(policy, 10);
    }

    @Test
    void 마이그레이션은_pgvector_없이도_real_배열_칸을_만든다() {
        String type = jdbc.queryForObject("""
                select data_type from information_schema.columns
                where table_name = 'search_document_vectors' and column_name = 'search_document_vector'
                """, String.class);
        assertThat(type).isEqualTo("ARRAY");
    }

    @Test
    void 적재할_소명은_승인된_버전의_최신_제출_원문이다() {
        long reason = reason(september, true, "추석 상여금 지급");
        revise(reason, 2, "추석 상여금 지급(수정)", true);
        revise(reason, 3, "아직 제출 안 한 고친 글", false);
        reason(october, false, "검토 대기 버전의 소명");

        List<PendingSearchDocument> pending = mine(service.pending(MODEL, 100));

        assertThat(pending).singleElement().satisfies(p -> {
            assertThat(p.gapReasonId()).isEqualTo(reason);
            assertThat(p.content()).isEqualTo("추석 상여금 지급(수정)");
            assertThat(p.contentSha256()).hasSize(64);
        });
    }

    @Test
    void 저장하면_READY_검색_문서가_되고_다시_내주지_않는다() {
        reason(september, true, "신규 인력 입사");
        PendingSearchDocument p = mine(service.pending(MODEL, 100)).getFirst();

        service.save(List.of(new SearchDocumentWrite(p.reasonRevisionId(), MODEL, p.contentSha256(), vector(0))));

        assertThat(mine(service.pending(MODEL, 100))).isEmpty();
        assertThat(jdbc.queryForObject("""
                select search_document_index_status || '/' || search_document_source_kind || '/'
                       || (approval_review_event_id is not null)
                from search_documents where reason_revision_id = ?
                """, String.class, p.reasonRevisionId())).isEqualTo("READY/ORIGINAL/true");
        assertThat(mine(service.pending("other-model@1536", 100))).hasSize(1);   // 임베딩 버전이 다르면 다시
    }

    @Test
    void 차원이_다르거나_본문_해시가_다르면_저장하지_않는다() {
        reason(september, true, "신규 인력 입사");
        PendingSearchDocument p = mine(service.pending(MODEL, 100)).getFirst();

        assertThatThrownBy(() -> service.save(List.of(
                new SearchDocumentWrite(p.reasonRevisionId(), MODEL, p.contentSha256(), List.of(1f, 0f)))))
                .isInstanceOfSatisfying(BusinessException.class,
                        e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.INVALID_REQUEST));
        assertThatThrownBy(() -> service.save(List.of(
                new SearchDocumentWrite(p.reasonRevisionId(), MODEL, "0".repeat(64), vector(0)))))
                .isInstanceOfSatisfying(BusinessException.class,
                        e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.CONFLICT));
    }

    @Test
    void pgvector가_없으면_검색은_503이다() {
        assumeFalse(vectorAvailable(), "pgvector가 있는 DB에서는 건너뛴다");
        assertThatThrownBy(() -> service.similar(planner, request(vector(0), null)))
                .isInstanceOfSatisfying(BusinessException.class,
                        e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.VECTOR_SEARCH_UNAVAILABLE));
    }

    @Test
    void 경영기획이_아니면_검색할_수_없다() {
        assertThatThrownBy(() -> service.similar(member, request(vector(0), null)))
                .isInstanceOfSatisfying(BusinessException.class,
                        e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.FORBIDDEN));
    }

    @Test
    void 비슷한_순서로_회차를_넘어_찾는다() {
        assumeTrue(enableVector(), "pgvector가 없는 DB에서는 건너뛴다");
        long bonus = indexed(reason(september, true, "추석 상여금 지급"), 0);
        long hire = indexed(reason(october, true, "신규 인력 입사"), 1);

        List<SimilarReasonResponse> found = mineFound(service.similar(planner, request(blend(0, 1, 0.9f), null)));

        assertThat(found).extracting(r -> r.reason().reason().gapReasonId()).containsExactly(bonus, hire);
        assertThat(found.getFirst().score()).isGreaterThan(found.get(1).score());
        assertThat(found.getFirst().collectionMonth()).isEqualTo("2098-09");
        assertThat(found.getFirst().organizationName()).isEqualTo("검색A");
    }

    @Test
    void 승인이_철회된_버전의_소명은_찾지_않는다() {
        assumeTrue(enableVector(), "pgvector가 없는 DB에서는 건너뛴다");
        long reason = indexed(reason(september, true, "추석 상여금 지급"), 0);
        jdbc.update("""
                update document_versions set document_version_workflow_status = 'PENDING_REVIEW'
                where document_version_id = (select document_version_id from gap_reasons where gap_reason_id = ?)
                """, reason);

        assertThat(mineFound(service.similar(planner, request(vector(0), null)))).isEmpty();
    }

    @Test
    void 기간을_주면_그_달_회차의_소명만_찾는다() {
        assumeTrue(enableVector(), "pgvector가 없는 DB에서는 건너뛴다");
        indexed(reason(september, true, "추석 상여금 지급"), 0);
        long hire = indexed(reason(october, true, "신규 인력 입사"), 1);

        List<SimilarReasonResponse> found = mineFound(service.similar(planner, request(vector(0), "2098-10")));

        assertThat(found).extracting(r -> r.reason().reason().gapReasonId()).containsExactly(hire);
    }

    @Test
    void 빈_본문_소명은_적재하지_않고_이전_개정으로_대신하지도_않는다() {
        long reason = reason(september, true, "추석 상여금 지급");
        revise(reason, 2, "   ", true);          // 최신 제출 개정이 공백뿐
        long other = reason(october, true, "   ");
        long tabsOnly = reason(october, true, "\t\n");
        long crlfOnly = reason(september, true, " \r\n\t ");

        assertThat(mine(service.pending(MODEL, 100))).isEmpty();
        assertThat(ourReasons()).contains(reason, other, tabsOnly, crlfOnly);
    }

    @Test
    void 조직_계정_필터가_잘못되면_pgvector_확인_전에_400이다() {
        assertInvalid(filtered(null, Arrays.asList(1L, null), null));      // null 원소
        assertInvalid(filtered(null, List.of(), null));                    // 빈 배열: 전체 조직이 열리면 안 된다
        assertInvalid(filtered(7L, List.of(), null));                      // 단건이 함께 있어도 빈 배열은 무시하지 않고 거절
        assertInvalid(filtered(null, null, List.of()));                    // 빈 계정 배열
        assertInvalid(filtered(null, null, Arrays.asList("A", null)));     // null 원소
        assertInvalid(filtered(null, null, List.of("A", "  ")));           // 공백뿐인 키
        assertInvalid(filtered(null, null, List.of("A", "\u3000")));       // 전각 공백뿐인 키(isBlank와 같은 기준)
    }

    @Test
    void 조직_필터_정규화는_단건과_목록을_합쳐_중복을_없앤다() {
        assertThat(SearchDocumentService.organizationFilter(null, null)).isNull();
        assertThat(SearchDocumentService.organizationFilter(7L, null)).containsExactly(7L);
        assertThat(SearchDocumentService.organizationFilter(7L, List.of(7L, 8L))).containsExactly(7L, 8L);
        assertThatThrownBy(() -> SearchDocumentService.organizationFilter(7L, List.of()))
                .isInstanceOfSatisfying(BusinessException.class,
                        e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.INVALID_REQUEST));
        assertThat(SearchDocumentService.accountFilter(null)).isNull();
        assertThat(SearchDocumentService.accountFilter(List.of(" 4100 ", "4100", "5200"))).containsExactly("4100", "5200");
        assertThat(SearchDocumentService.accountFilter(List.of("\u30004100\u3000"))).containsExactly("4100");   // 전각 공백도 자른다
    }

    @Test
    void 영벡터로는_검색하거나_저장할_수_없다() {
        assertInvalid(new SimilarReasonRequest(Collections.nCopies(SearchDocumentService.DIMENSIONS, 0f), MODEL,
                null, null, null, 20, null, null));
        reason(september, true, "신규 인력 입사");
        PendingSearchDocument p = mine(service.pending(MODEL, 100)).getFirst();
        assertThatThrownBy(() -> service.save(List.of(new SearchDocumentWrite(p.reasonRevisionId(), MODEL,
                p.contentSha256(), Collections.nCopies(SearchDocumentService.DIMENSIONS, 0f)))))
                .isInstanceOfSatisfying(BusinessException.class,
                        e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.INVALID_REQUEST));
    }

    @Test
    void 조직_필터는_더_비슷한_다른_조직_소명이_있어도_limit_전에_걸러_대상_조직을_돌려준다() {
        assumeTrue(enableVector(), "pgvector가 없는 DB에서는 건너뛴다");
        long orgA = organizationOf(ledger);
        long ledgerB = newLedger("IT-SEARCH-B", "검색B");
        long orgB = organizationOf(ledgerB);
        long inA = indexed(reason(september, ledger, true, "추석 상여금 지급"), 0);   // 질문(axis 0)과 가장 비슷
        long inB = indexed(reason(october, ledgerB, true, "신규 인력 입사"), 1);

        assertThat(ids(mineFound(service.similar(planner, filtered(null, List.of(orgB), null, 1))))).containsExactly(inB);
        assertThat(ids(mineFound(service.similar(planner, filtered(orgB, null, null, 1))))).containsExactly(inB);  // 기존 단건 호환
        assertThat(ids(mineFound(service.similar(planner, filtered(orgB, List.of(orgB), null, 1))))).containsExactly(inB);
        assertThat(ids(mineFound(service.similar(planner, filtered(orgA, List.of(orgB), null)))))
                .containsExactly(inA, inB);                                                                    // 합침, 비슷한 순
        assertThat(ids(mineFound(service.similar(planner, filtered(null, null, null, 1))))).containsExactly(inA); // 필터 없으면 거르지 않는다
    }

    @Test
    void 계정_필터는_더_비슷한_다른_계정_소명이_있어도_limit_전에_걸러_당월_키_없으면_기준_키로_찾는다() {
        assumeTrue(enableVector(), "pgvector가 없는 DB에서는 건너뛴다");
        long other = indexed(reason(september, true, "다른 계정 소명"), 0);          // 질문과 가장 비슷
        long unlinked = indexed(reason(september, true, "갭 셀에 묶이지 않은 소명"), 0);
        long current = indexed(reason(september, true, "당월 셀 계정 소명"), 1);
        long baselineOnly = indexed(reason(october, true, "삭제된 행(기준 셀만) 소명"), 2);
        linkAccount(other, "7000", "7000");
        linkAccount(current, "4100", "9999");       // 당월 키가 우선, 기준 키(9999)는 쓰이지 않는다
        linkAccount(baselineOnly, null, "5200");    // 당월 셀이 없으면 기준 셀 키

        assertThat(ids(mineFound(service.similar(planner, filtered(null, null, List.of("4100"), 1))))).containsExactly(current);
        assertThat(ids(mineFound(service.similar(planner, filtered(null, null, List.of("5200"), 1))))).containsExactly(baselineOnly);
        assertThat(ids(mineFound(service.similar(planner, filtered(null, null, List.of("9999")))))).isEmpty();
        assertThat(ids(mineFound(service.similar(planner, filtered(null, null, List.of("4100", "5200"))))))
                .containsExactly(current, baselineOnly);
        assertThat(ids(mineFound(service.similar(planner, filtered(null, null, null)))))
                .containsExactlyInAnyOrder(other, unlinked, current, baselineOnly);
    }

    @Test
    void 조직과_계정_필터를_함께_주면_둘_다_맞는_소명만_돌려준다() {
        assumeTrue(enableVector(), "pgvector가 없는 DB에서는 건너뛴다");
        long orgA = organizationOf(ledger);
        long ledgerB = newLedger("IT-SEARCH-B", "검색B");
        long orgB = organizationOf(ledgerB);
        long aWith4100 = indexed(reason(september, ledger, true, "A조직 4100 소명"), 0);
        long aWith5200 = indexed(reason(september, ledger, true, "A조직 5200 소명"), 0);   // 조직은 맞고 계정이 다름
        long bWith4100 = indexed(reason(october, ledgerB, true, "B조직 4100 소명"), 0);    // 계정은 맞고 조직이 다름
        linkAccount(aWith4100, "4100", "4100");
        linkAccount(aWith5200, "5200", "5200");
        linkAccount(bWith4100, "4100", "4100");

        assertThat(ids(mineFound(service.similar(planner, filtered(null, List.of(orgA), List.of("4100"), 1)))))
                .containsExactly(aWith4100);
        assertThat(ids(mineFound(service.similar(planner, filtered(orgB, null, List.of("4100"), 1)))))
                .containsExactly(bWith4100);
        assertThat(ids(mineFound(service.similar(planner, filtered(null, List.of(orgA, orgB), List.of("4100")))))).
                containsExactly(aWith4100, bWith4100);
        assertThat(ids(mineFound(service.similar(planner, filtered(null, List.of(orgB), List.of("5200")))))).isEmpty();
    }

    @Test
    void 소명이_여러_계정에_묶여도_계정_필터에_둘_다_맞으면_한_건만_돌려준다() {
        assumeTrue(enableVector(), "pgvector가 없는 DB에서는 건너뛴다");
        long multi = indexed(reason(september, true, "두 계정에 걸친 소명"), 0);
        long single = indexed(reason(october, true, "한 계정 소명"), 1);
        linkAccount(multi, "4100", "4100");
        linkAccount(multi, "5200", "5200");
        linkAccount(single, "4100", "4100");

        assertThat(ids(mineFound(service.similar(planner, filtered(null, null, List.of("4100", "5200"))))))
                .containsExactly(multi, single);                       // multi는 두 번 나오지 않는다
        assertThat(ids(mineFound(service.similar(planner, filtered(null, null, List.of("5200")))))).containsExactly(multi);
    }

    // ---- 준비 ----

    private SimilarReasonRequest request(List<Float> embedding, String month) {
        return new SimilarReasonRequest(embedding, MODEL, month, month, null, 20, null, null);
    }

    private SimilarReasonRequest filtered(Long organizationId, List<Long> organizationIds, List<String> accountKeys) {
        return filtered(organizationId, organizationIds, accountKeys, 20);
    }

    /** 질문 벡터는 항상 axis 0. 필터는 순위·limit 전에 걸려야 하므로 limit을 좁혀 검증한다 */
    private SimilarReasonRequest filtered(Long organizationId, List<Long> organizationIds, List<String> accountKeys,
            int limit) {
        return new SimilarReasonRequest(vector(0), MODEL, null, null, organizationId, limit, organizationIds, accountKeys);
    }

    private void assertInvalid(SimilarReasonRequest request) {
        assertThatThrownBy(() -> service.similar(planner, request))
                .isInstanceOfSatisfying(BusinessException.class,
                        e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.INVALID_REQUEST));
    }

    private List<Long> ourReasons() {
        return jdbc.queryForList("""
                select r.gap_reason_id from gap_reasons r join document_versions v using (document_version_id)
                join ledgers l on l.ledger_id = v.ledger_id join organizations o on o.organization_id = l.organization_id
                where o.organization_key like 'IT-SEARCH%'
                """, Long.class);
    }

    /** 이 시험이 만든 소명만(같은 DB에 다른 시험·개발 데이터가 있을 수 있다) */
    private List<PendingSearchDocument> mine(List<PendingSearchDocument> all) {
        List<Long> ours = ourReasons();
        return all.stream().filter(p -> ours.contains(p.gapReasonId())).toList();
    }

    private List<SimilarReasonResponse> mineFound(List<SimilarReasonResponse> all) {
        List<Long> ours = ourReasons();
        return all.stream().filter(r -> ours.contains(r.reason().reason().gapReasonId())).toList();
    }

    private List<Long> ids(List<SimilarReasonResponse> found) {
        return found.stream().map(r -> r.reason().reason().gapReasonId()).toList();
    }

    private long organizationOf(long ledgerId) {
        return jdbc.queryForObject("select organization_id from ledgers where ledger_id = ?", Long.class, ledgerId);
    }

    private long newLedger(String key, String name) {
        long organization = jdbc.queryForObject("""
                insert into organizations (organization_key, organization_kind, organization_name)
                values (?, 'TEAM', ?) returning organization_id
                """, Long.class, key, name);
        return jdbc.queryForObject("""
                insert into ledgers (organization_id, template_id, ledger_planning_year, ledger_name)
                values (?, ?, ?, 'IT') returning ledger_id
                """, Long.class, organization, template, YEAR);
    }

    /** 소명(의 최신 개정)을 갭 셀 하나에 묶는다. 당월·기준 셀의 계정 키는 null이면 그 셀이 없는 것으로 둔다 */
    private void linkAccount(long reason, String currentKey, String baselineKey) {
        long version = jdbc.queryForObject("select document_version_id from gap_reasons where gap_reason_id = ?",
                Long.class, reason);
        long revision = jdbc.queryForObject("""
                select reason_revision_id from reason_revisions where gap_reason_id = ? order by reason_revision_revision_no desc limit 1
                """, Long.class, reason);
        long target = jdbc.queryForObject("select cycle_target_id from document_versions where document_version_id = ?",
                Long.class, version);
        long templateRevision = jdbc.queryForObject("""
                insert into template_revisions (template_id, template_revision_revision_no, template_revision_mapping_rules,
                    template_revision_status, template_revision_gap_error_rules, created_by_app_user_id)
                select ?, coalesce(max(template_revision_revision_no), 0) + 1, '{}'::jsonb, 'DRAFT', '{}'::jsonb, ?
                from template_revisions where template_id = ? returning template_revision_id
                """, Long.class, template, planner, template);
        long currentRun = parseRun(version, templateRevision);
        long baselineRun = parseRun(version, templateRevision);
        Long currentCell = currentKey == null ? null : cell(currentRun, currentKey);
        Long baselineCell = baselineKey == null ? null : cell(baselineRun, baselineKey);
        long comparison = jdbc.queryForObject("""
                insert into gap_comparisons (cycle_target_id, current_parse_run_id, baseline_parse_run_id,
                    gap_comparison_comparison_kind, gap_comparison_engine_version)
                values (?, ?, ?, 'PLAN_VS_CURRENT', 'it') returning gap_comparison_id
                """, Long.class, target, currentRun, baselineRun);
        long gapCell = jdbc.queryForObject("""
                insert into gap_cells (gap_comparison_id, baseline_cell_value_id, current_cell_value_id, gap_cell_match_key,
                    gap_cell_change_kind, gap_cell_exceeds_threshold)
                values (?, ?, ?, 'k', 'CHANGED', true) returning gap_cell_id
                """, Long.class, comparison, baselineCell, currentCell);
        jdbc.update("insert into reason_gaps (reason_revision_id, gap_cell_id) values (?, ?)", revision, gapCell);
    }

    private long parseRun(long version, long templateRevision) {
        return jdbc.queryForObject("""
                insert into parse_runs (document_version_id, template_revision_id, parse_run_parser_version, parse_run_status)
                values (?, ?, 'it', 'SUCCEEDED') returning parse_run_id
                """, Long.class, version, templateRevision);
    }

    private long cell(long run, String accountKey) {
        long sheet = jdbc.queryForObject("""
                insert into version_sheets (parse_run_id, version_sheet_sheet_name, version_sheet_sheet_order,
                    version_sheet_sheet_role, version_sheet_layout_snapshot)
                values (?, 's', 1, 'DETAIL', '{}'::jsonb) returning version_sheet_id
                """, Long.class, run);
        long row = jdbc.queryForObject("""
                insert into data_rows (parse_run_id, version_sheet_id, data_row_source_row, data_row_account_key,
                    data_row_row_role, data_row_dimensions)
                values (?, ?, 1, ?, 'DETAIL', '{}'::jsonb) returning data_row_id
                """, Long.class, run, sheet, accountKey);
        return jdbc.queryForObject("""
                insert into cell_values (parse_run_id, data_row_id, cell_value_source_cell, cell_value_recognition_status)
                values (?, ?, 'A1', 'RECOGNIZED') returning cell_value_id
                """, Long.class, run, row);
    }

    private long indexed(long reason, int axis) {
        PendingSearchDocument p = mine(service.pending(MODEL, 100)).stream()
                .filter(x -> x.gapReasonId() == reason).findFirst().orElseThrow();
        service.save(List.of(new SearchDocumentWrite(p.reasonRevisionId(), MODEL, p.contentSha256(), vector(axis))));
        return reason;
    }

    private long cycle(long policy, int month) {
        return jdbc.queryForObject("""
                insert into collection_cycles (collection_cycle_planning_year, collection_cycle_collection_month,
                    gap_policy_id, collection_cycle_status)
                values (?, ?, ?, 'OPEN') returning collection_cycle_id
                """, Long.class, YEAR, LocalDate.of(YEAR, month, 1), policy);
    }

    /** 회차마다 제출 대상·버전 하나, 그 버전에 소명 하나(원문 개정 1, 제출됨). approved면 승인 사건도 둔다 */
    private long reason(long cycle, boolean approved, String content) {
        return reason(cycle, ledger, approved, content);
    }

    private long reason(long cycle, long ledger, boolean approved, String content) {
        long target = jdbc.query("select cycle_target_id from cycle_targets where collection_cycle_id = ? and ledger_id = ?",
                (rs, i) -> rs.getLong(1), cycle, ledger).stream().findFirst().orElseGet(() -> jdbc.queryForObject(
                "insert into cycle_targets (collection_cycle_id, ledger_id) values (?, ?) returning cycle_target_id",
                Long.class, cycle, ledger));
        long file = jdbc.queryForObject("""
                insert into file_assets (file_asset_storage_key, file_asset_original_name, file_asset_file_format,
                    file_asset_sha256, file_asset_size_bytes, file_asset_data_origin, app_user_id)
                values (gen_random_uuid()::text, 'it.xlsx', 'XLSX', repeat('a', 64), 1, 'SYNTHETIC', ?)
                returning file_asset_id
                """, Long.class, planner);
        int versionNo = jdbc.queryForObject("select coalesce(max(document_version_version_no), 0) + 1 "
                + "from document_versions where ledger_id = ?", Integer.class, ledger);
        long version = jdbc.queryForObject("""
                insert into document_versions (ledger_id, file_asset_id, cycle_target_id, document_version_version_no,
                    document_version_upload_comment, document_version_workflow_status, app_user_id)
                values (?, ?, ?, ?, '', ?, ?) returning document_version_id
                """, Long.class, ledger, file, target, versionNo, approved ? "APPROVED" : "PENDING_REVIEW", planner);
        if (approved) {
            jdbc.update("""
                    insert into review_events (document_version_id, review_event_action, review_event_from_status,
                        review_event_to_status, app_user_id)
                    values (?, 'APPROVE', 'PENDING_REVIEW', 'APPROVED', ?)
                    """, version, planner);
        }
        long reason = jdbc.queryForObject("""
                insert into gap_reasons (document_version_id, app_user_id) values (?, ?) returning gap_reason_id
                """, Long.class, version, planner);
        revise(reason, 1, content, true);
        return reason;
    }

    private void revise(long reason, int no, String content, boolean submitted) {
        jdbc.update("""
                insert into reason_revisions (gap_reason_id, reason_revision_revision_no, reason_revision_reason_kind,
                    reason_revision_content, app_user_id, reason_revision_submitted_at)
                values (?, ?, 'ORIGINAL', ?, ?, ?)
                """, reason, no, content, planner, submitted ? Timestamp.valueOf("2098-09-30 00:00:00") : null);
    }

    private long user(String key, String role) {
        return jdbc.queryForObject("""
                insert into app_users (app_user_oauth_subject, app_user_email, app_user_display_name, app_user_role)
                values (?, ?, ?, ?) returning app_user_id
                """, Long.class, key, key + "@example.com", key, role);
    }

    private boolean vectorAvailable() {
        return Boolean.TRUE.equals(jdbc.queryForObject(
                "select exists (select 1 from pg_extension where extname = 'vector')", Boolean.class));
    }

    /** 시험 DB에 pgvector가 설치돼 있으면 켠다(운영은 Infra가 켠다). 없으면 false */
    private boolean enableVector() {
        Boolean installable = jdbc.queryForObject(
                "select exists (select 1 from pg_available_extensions where name = 'vector')", Boolean.class);
        if (!Boolean.TRUE.equals(installable)) {
            return false;
        }
        jdbc.execute("create extension if not exists vector");
        return true;
    }

    /** axis 자리만 1인 벡터 */
    static List<Float> vector(int axis) {
        return blend(axis, axis, 1f);
    }

    /** a 자리에 w, b 자리에 1 - w (a == b면 1) */
    static List<Float> blend(int a, int b, float w) {
        List<Float> v = new ArrayList<>(Collections.nCopies(SearchDocumentService.DIMENSIONS, 0f));
        v.set(b, a == b ? 1f : 1f - w);
        v.set(a, w);
        return v;
    }
}
