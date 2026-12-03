package com.g1_3.cellsure.domain.search;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.junit.jupiter.api.Assumptions.assumeFalse;
import static org.junit.jupiter.api.Assumptions.assumeTrue;

import java.sql.Timestamp;
import java.time.LocalDate;
import java.util.ArrayList;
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
    long september;
    long october;

    @BeforeEach
    void setUp() {
        planner = user("it-search-planner", "PLANNER");
        member = user("it-search-member", "ORG_MEMBER");
        long template = jdbc.queryForObject("""
                insert into templates (template_key, template_name, template_subject_kind, template_workflow_scope)
                values ('IT-SEARCH', '첨부1', 'TEAM', 'FULL_REVIEW') returning template_id
                """, Long.class);
        long policy = jdbc.queryForObject("""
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

    // ---- 준비 ----

    private SimilarReasonRequest request(List<Float> embedding, String month) {
        return new SimilarReasonRequest(embedding, MODEL, month, month, null, 20);
    }

    private List<Long> ourReasons() {
        return jdbc.queryForList("""
                select r.gap_reason_id from gap_reasons r join document_versions v using (document_version_id)
                where v.ledger_id = ?
                """, Long.class, ledger);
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
