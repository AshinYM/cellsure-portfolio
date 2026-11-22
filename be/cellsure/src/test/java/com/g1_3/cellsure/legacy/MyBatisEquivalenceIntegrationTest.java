// [CELL-154 임시] MyBatis 전환 전·후 구현이 같은 데이터에서 같은 결과를 내는지 본다. 전환 PR 전에 legacy 패키지와 함께 지운다.
package com.g1_3.cellsure.legacy;

import static org.assertj.core.api.Assertions.assertThat;

import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.nio.charset.StandardCharsets;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.time.YearMonth;
import java.time.ZoneOffset;
import java.util.List;
import java.util.Set;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.aggregate.repository.AdjustmentRepository;
import com.g1_3.cellsure.domain.aggregate.repository.AggregateQueryRepository;
import com.g1_3.cellsure.domain.aggregate.repository.ScenarioRepository;
import com.g1_3.cellsure.domain.export.repository.ExportQueryRepository;
import com.g1_3.cellsure.domain.gap.dto.GapAnalysisFilter;
import com.g1_3.cellsure.domain.gap.entity.ComparisonKind;
import com.g1_3.cellsure.domain.gap.repository.GapAnalysisQueryRepository;
import com.g1_3.cellsure.domain.gap.repository.GapContextQueryRepository;
import com.g1_3.cellsure.domain.gap.repository.GapPolicyRepository;
import com.g1_3.cellsure.domain.notification.repository.PingQueryRepository;
import com.g1_3.cellsure.domain.parse.TestWorkbook;
import com.g1_3.cellsure.domain.parse.model.SheetDisplay;
import com.g1_3.cellsure.domain.parse.repository.ParseResultRepository;
import com.g1_3.cellsure.domain.reason.repository.ReasonCellQueryRepository;
import com.g1_3.cellsure.domain.upload.dto.UploadCommand;
import com.g1_3.cellsure.domain.upload.dto.UploadResponse;
import com.g1_3.cellsure.domain.upload.repository.ParseViewQueryRepository;
import com.g1_3.cellsure.domain.upload.repository.UploadQueryRepository;
import com.g1_3.cellsure.domain.upload.service.UploadService;
import com.g1_3.cellsure.domain.version.repository.ParsedDataQueryRepository;
import com.g1_3.cellsure.domain.version.service.ReviewDecisionService;

import tools.jackson.databind.json.JsonMapper;

@SpringBootTest
@Transactional
class MyBatisEquivalenceIntegrationTest {

    static final int YEAR = 2099;
    static final OffsetDateTime NOW = OffsetDateTime.of(2099, 9, 20, 9, 0, 0, 0, ZoneOffset.UTC);

    @Autowired JdbcTemplate jdbc;
    @Autowired JdbcClient jdbcClient;
    @Autowired NamedParameterJdbcTemplate namedJdbc;
    @Autowired JsonMapper jsonMapper;
    @Autowired UploadService uploadService;
    @Autowired ReviewDecisionService reviewDecisionService;

    @Autowired AdjustmentRepository adjustment;
    @Autowired AggregateQueryRepository aggregate;
    @Autowired ScenarioRepository scenario;
    @Autowired ExportQueryRepository export;
    @Autowired GapAnalysisQueryRepository gapAnalysis;
    @Autowired GapContextQueryRepository gapContext;
    @Autowired GapPolicyRepository gapPolicy;
    @Autowired PingQueryRepository ping;
    @Autowired ReasonCellQueryRepository reasonCell;
    @Autowired ParseViewQueryRepository parseView;
    @Autowired UploadQueryRepository uploadQuery;
    @Autowired ParsedDataQueryRepository parsedData;
    @Autowired ParseResultRepository parseResult;

    long planner;
    long uploader;
    long template;
    long revision;
    long policy;
    long organizationA;
    long organizationB;
    long ledgerA;
    long ledgerB;
    long cycle;
    long targetA;
    long targetB;
    UploadResponse baselineA;
    UploadResponse monthlyA;
    UploadResponse latestA;
    UploadResponse monthlyB;
    long approveA;
    long approveB;
    long exceedingGap;
    long adjustmentSet;
    long scenarioId;
    long reasonId;

    @BeforeEach
    void setUp() {
        planner = user("it-eq-planner");
        uploader = user("it-eq-uploader");
        template = jdbc.queryForObject("""
                insert into templates (template_key, template_name, template_subject_kind, template_workflow_scope)
                values ('IT-EQ-1', '첨부1', 'TEAM', 'FULL_REVIEW') returning template_id
                """, Long.class);
        revision = jdbc.queryForObject("""
                insert into template_revisions (template_id, template_revision_revision_no,
                    template_revision_mapping_rules, template_revision_status, template_revision_gap_error_rules,
                    created_by_app_user_id)
                values (?, 1, cast(? as jsonb), 'CONFIRMED', '{"rule": 1.50}'::jsonb, ?) returning template_revision_id
                """, Long.class, template, attachment1Layout(), planner);
        long parentCode = jdbc.queryForObject("""
                insert into reference_codes (template_revision_id, reference_code_code_kind, reference_code_code_value,
                    reference_code_label, reference_code_attributes)
                values (?, 'DIVISION', 'D1', '사업부가', '{"level": "D", "n": 1.0}'::jsonb) returning reference_code_id
                """, Long.class, revision);
        jdbc.update("""
                insert into reference_codes (template_revision_id, reference_code_code_kind, reference_code_code_value,
                    reference_code_label, parent_reference_code_id)
                values (?, 'TEAM', 'T01', '팀가', ?)
                """, revision, parentCode);
        policy = jdbc.queryForObject("""
                insert into gap_policies (gap_policy_revision_no, gap_policy_rate_threshold, gap_policy_amount_threshold,
                    gap_policy_threshold_operator, gap_policy_exception_rules, gap_policy_ping_rules, app_user_id)
                select coalesce(max(gap_policy_revision_no), 0) + 1, 0.10, 10, 'OR', '{"skip": []}'::jsonb,
                    '{"reminder_days": [1, 3]}'::jsonb, ?
                from gap_policies returning gap_policy_id
                """, Long.class, planner);
        organizationA = organization("D1");
        organizationB = organization("D2");
        ledgerA = ledger(organizationA);
        ledgerB = ledger(organizationB);
        cycle = jdbc.queryForObject("""
                insert into collection_cycles (collection_cycle_planning_year, collection_cycle_collection_month,
                    gap_policy_id, collection_cycle_due_at, collection_cycle_status)
                values (?, ?, ?, ?, 'OPEN') returning collection_cycle_id
                """, Long.class, YEAR, LocalDate.of(YEAR, 9, 1), policy, NOW);
        targetA = target(ledgerA);
        targetB = target(ledgerB);

        baselineA = upload(ledgerA, null, "T01", 1000, 400);
        approveA = approve(baselineA);
        monthlyA = upload(ledgerA, targetA, "T01", 1500, 400);
        latestA = upload(ledgerA, targetA, "T01", 1800, 450);
        approveB = approve(upload(ledgerB, null, "T02", 700, 300));
        monthlyB = upload(ledgerB, targetB, "T02", 700, 300);

        exceedingGap = jdbc.queryForObject("""
                select min(g.gap_cell_id) from gap_cells g join gap_comparisons m on m.gap_comparison_id = g.gap_comparison_id
                where m.current_parse_run_id = ? and g.gap_cell_exceeds_threshold
                """, Long.class, latestA.parseRun().parseRunId());
        reasonId = jdbc.queryForObject("""
                insert into gap_reasons (document_version_id, app_user_id) values (?, ?) returning gap_reason_id
                """, Long.class, latestA.version().documentVersionId(), uploader);
        long reasonRevision = jdbc.queryForObject("""
                insert into reason_revisions (gap_reason_id, reason_revision_revision_no, reason_revision_reason_kind,
                    reason_revision_content, app_user_id)
                values (?, 1, 'ORIGINAL', '사유', ?) returning reason_revision_id
                """, Long.class, reasonId, uploader);
        jdbc.update("insert into reason_gaps (reason_revision_id, gap_cell_id) values (?, ?)", reasonRevision, exceedingGap);
        long member = jdbc.queryForObject("""
                insert into organization_members (organization_id, app_user_id, organization_member_responsibility)
                values (?, ?, 'PRIMARY') returning organization_member_id
                """, Long.class, organizationA, uploader);
        jdbc.update("""
                insert into notifications (document_version_id, organization_member_id, notification_kind,
                    notification_idempotency_key, notification_status, notification_scheduled_at)
                values (?, ?, 'PING', 'it-eq-ping', 'SENT', ?)
                """, latestA.version().documentVersionId(), member, NOW);
        List<Long> cells = jdbc.queryForList("select cell_value_id from cell_values where parse_run_id = ? order by 1",
                Long.class, latestA.parseRun().parseRunId());
        jdbc.update("""
                insert into cell_contributions (summary_cell_value_id, detail_cell_value_id, cell_contribution_coefficient)
                values (?, ?, 1), (?, ?, -0.5)
                """, cells.get(0), cells.get(1), cells.get(0), cells.get(2));
        adjustmentSet = jdbc.queryForObject("""
                insert into adjustment_sets (collection_cycle_id, adjustment_set_revision_no, app_user_id,
                    adjustment_set_created_at)
                values (?, 1, ?, ?) returning adjustment_set_id
                """, Long.class, cycle, planner, NOW);
        jdbc.update("""
                insert into adjustment_items (adjustment_set_id, adjustment_item_period_month, adjustment_item_account_key,
                    adjustment_item_amount, adjustment_item_reason)
                values (?, ?, null, 12.50, '전사'), (?, ?, '계정가', -3, '계정')
                """, adjustmentSet, LocalDate.of(YEAR, 9, 1), adjustmentSet, LocalDate.of(YEAR, 8, 1));
        scenarioId = jdbc.queryForObject("""
                insert into scenarios (collection_cycle_id, template_id, adjustment_set_id, scenario_name,
                    scenario_validity_status, app_user_id, scenario_created_at, scenario_updated_at)
                values (?, ?, null, '기본', 'VALID', ?, ?, ?) returning scenario_id
                """, Long.class, cycle, template, planner, NOW, NOW);
        jdbc.update("insert into scenario_versions (scenario_id, ledger_id, review_event_id) values (?, ?, ?), (?, ?, ?)",
                scenarioId, ledgerB, approveB, scenarioId, ledgerA, approveA);
        jdbc.update("""
                insert into parse_issues (current_parse_run_id, version_sheet_id, parse_issue_source_range,
                    parse_issue_issue_type, parse_issue_severity, parse_issue_detail)
                values (?, null, null, 'BOUNDARY_UNKNOWN', 'WARNING', '{"a": "b"}'::jsonb)
                """, latestA.parseRun().parseRunId());
    }

    @Test
    void 조정_조회가_같다() {
        LegacyAdjustmentRepository legacy = new LegacyAdjustmentRepository(jdbcClient);

        same(legacy.findSets(cycle), adjustment.findSets(cycle));
        same(legacy.findSets(-1), adjustment.findSets(-1));
        same(legacy.findLatestSet(cycle), adjustment.findLatestSet(cycle));
        same(legacy.findLatestSet(-1), adjustment.findLatestSet(-1));
        same(legacy.findSet(adjustmentSet), adjustment.findSet(adjustmentSet));
        same(legacy.findItems(List.of(adjustmentSet, -1L)), adjustment.findItems(List.of(adjustmentSet, -1L)));
        same(legacy.findItems(List.of()), adjustment.findItems(List.of()));
        nonEmpty(adjustment.findItems(List.of(adjustmentSet)));
    }

    @Test
    void 조정_추가가_같다() {
        LegacyAdjustmentRepository legacy = new LegacyAdjustmentRepository(jdbcClient);

        var legacySet = legacy.insertSet(cycle, planner, NOW);
        var currentSet = adjustment.insertSet(cycle, planner, NOW);
        assertThat(currentSet.adjustmentSetRevisionNo()).isEqualTo(legacySet.adjustmentSetRevisionNo() + 1);
        same(legacySet.toString().replaceAll("adjustmentSetId=\\d+", "").replaceAll("RevisionNo=\\d+", ""),
                currentSet.toString().replaceAll("adjustmentSetId=\\d+", "").replaceAll("RevisionNo=\\d+", ""));
        var legacyItem = legacy.insertItem(legacySet.adjustmentSetId(), YearMonth.of(YEAR, 7), new java.math.BigDecimal("1.230"), "r");
        var currentItem = adjustment.insertItem(legacySet.adjustmentSetId(), YearMonth.of(YEAR, 7), new java.math.BigDecimal("1.230"), "r");
        same(legacyItem.toString().replaceAll("adjustmentItemId=\\d+", ""),
                currentItem.toString().replaceAll("adjustmentItemId=\\d+", ""));
    }

    @Test
    void 집계_조회가_같다() {
        LegacyAggregateQueryRepository legacy = new LegacyAggregateQueryRepository(jdbcClient);
        List<Long> events = List.of(approveA, approveB);

        same(legacy.findLedgerIds(YEAR), aggregate.findLedgerIds(YEAR));
        nonEmpty(aggregate.sumApproved(events, null, null));
        same(legacy.sumApproved(events, null, null), aggregate.sumApproved(events, null, null));
        nonEmpty(aggregate.sumApproved(events, "계정가", YearMonth.of(2026, 10)));
        same(legacy.sumApproved(events, "계정가", null), aggregate.sumApproved(events, "계정가", null));
        same(legacy.sumApproved(events, null, YearMonth.of(2026, 9)), aggregate.sumApproved(events, null, YearMonth.of(2026, 9)));
        same(legacy.sumApproved(events, "계정나", YearMonth.of(2026, 8)), aggregate.sumApproved(events, "계정나", YearMonth.of(2026, 8)));
        same(legacy.sumApproved(List.of(), null, null), aggregate.sumApproved(List.of(), null, null));
        nonEmpty(aggregate.sumApprovedBySheet(events, null));
        same(legacy.sumApprovedBySheet(events, null), aggregate.sumApprovedBySheet(events, null));
        same(legacy.sumApprovedBySheet(events, YearMonth.of(2026, 9)), aggregate.sumApprovedBySheet(events, YearMonth.of(2026, 9)));
        same(legacy.sumApprovedBySheet(List.of(), null), aggregate.sumApprovedBySheet(List.of(), null));
        same(legacy.sumLatestAttachment2("IT-EQ-1", YEAR, "x", List.of("계정가"), null),
                aggregate.sumLatestAttachment2("IT-EQ-1", YEAR, "x", List.of("계정가"), null));
        same(legacy.sumLatestAttachment2("IT-EQ-1", YEAR, "x", List.of(), null),
                aggregate.sumLatestAttachment2("IT-EQ-1", YEAR, "x", List.of(), null));
    }

    @Test
    void 연결_자회사분_합계가_같다() {
        jdbc.update("update data_rows set data_row_dimensions = '{\"section\": \"S1\"}'::jsonb where parse_run_id = ?",
                latestA.parseRun().parseRunId());
        LegacyAggregateQueryRepository legacy = new LegacyAggregateQueryRepository(jdbcClient);

        nonEmpty(aggregate.sumLatestAttachment2("IT-EQ-1", YEAR, "S1", List.of("계정가", "계정나"), null));
        same(legacy.sumLatestAttachment2("IT-EQ-1", YEAR, "S1", List.of("계정가", "계정나"), null),
                aggregate.sumLatestAttachment2("IT-EQ-1", YEAR, "S1", List.of("계정가", "계정나"), null));
        same(legacy.sumLatestAttachment2("IT-EQ-1", YEAR, "S1", List.of("계정가"), YearMonth.of(2026, 9)),
                aggregate.sumLatestAttachment2("IT-EQ-1", YEAR, "S1", List.of("계정가"), YearMonth.of(2026, 9)));
    }

    @Test
    void 시나리오_조회와_추가가_같다() {
        LegacyScenarioRepository legacy = new LegacyScenarioRepository(jdbcClient);

        same(legacy.findTemplateWorkflowScope(template), scenario.findTemplateWorkflowScope(template));
        same(legacy.findTemplateWorkflowScope(-1), scenario.findTemplateWorkflowScope(-1));
        same(legacy.find(scenarioId), scenario.find(scenarioId));
        same(legacy.findByCycle(cycle), scenario.findByCycle(cycle));
        same(legacy.findVersions(scenarioId), scenario.findVersions(scenarioId));
        nonEmpty(scenario.findVersions(scenarioId));

        var legacyNew = legacy.insert(cycle, template, null, "n", "VALID", planner, NOW);
        var currentNew = scenario.insert(cycle, template, null, "n", "VALID", planner, NOW);
        same(legacyNew.toString().replaceAll("scenarioId=\\d+", ""), currentNew.toString().replaceAll("scenarioId=\\d+", ""));
        var withSet = scenario.insert(cycle, template, adjustmentSet, "s", "VALID", planner, NOW);
        assertThat(withSet.adjustmentSetId()).isEqualTo(adjustmentSet);
        legacy.insertCurrentVersions(legacyNew.scenarioId(), template, YEAR);
        scenario.insertCurrentVersions(currentNew.scenarioId(), template, YEAR);
        same(legacy.findVersions(legacyNew.scenarioId()).toString().replaceAll("scenarioVersionId=\\d+, scenarioId=\\d+", ""),
                scenario.findVersions(currentNew.scenarioId()).toString().replaceAll("scenarioVersionId=\\d+, scenarioId=\\d+", ""));
        nonEmpty(scenario.findVersions(currentNew.scenarioId()));
    }

    @Test
    void 내보내기_조회가_같다() {
        LegacyExportQueryRepository legacy = new LegacyExportQueryRepository(jdbcClient);

        same(legacy.findSource(approveA), export.findSource(approveA));
        same(legacy.findSource(-1), export.findSource(-1));
        nonEmpty(export.findCells(baselineA.parseRun().parseRunId()));
        same(legacy.findCells(baselineA.parseRun().parseRunId()), export.findCells(baselineA.parseRun().parseRunId()));
    }

    @Test
    void 갭_분석_조회가_같다() {
        LegacyGapAnalysisQueryRepository legacy = new LegacyGapAnalysisQueryRepository(jdbcClient);
        List<GapAnalysisFilter> filters = List.of(
                new GapAnalysisFilter(cycle, null, null, null, null),
                new GapAnalysisFilter(cycle, organizationA, null, null, null),
                new GapAnalysisFilter(cycle, organizationB, null, null, null),
                new GapAnalysisFilter(cycle, null, "계정가", null, null),
                new GapAnalysisFilter(cycle, null, null, YearMonth.of(2026, 10), null),
                new GapAnalysisFilter(cycle, null, null, YearMonth.of(2026, 9), null),
                new GapAnalysisFilter(cycle, null, "계정나", YearMonth.of(2026, 10), ComparisonKind.PLAN_VS_CURRENT),
                new GapAnalysisFilter(cycle, organizationA, "계정가", YearMonth.of(2026, 10), ComparisonKind.PREVIOUS_VS_CURRENT),
                new GapAnalysisFilter(cycle, organizationA, null, null, ComparisonKind.PLAN_VS_CURRENT),
                new GapAnalysisFilter(-1, null, null, null, null));

        nonEmpty(gapAnalysis.findExceedingGaps(filters.getFirst(), null, null));
        nonEmpty(gapAnalysis.findReasonIds(filters.getFirst(), null, null));
        nonEmpty(gapAnalysis.findExceedingGaps(new GapAnalysisFilter(cycle, organizationA, "계정가", YearMonth.of(2026, 10), ComparisonKind.PREVIOUS_VS_CURRENT), null, null));
        nonEmpty(gapAnalysis.findReasonIds(new GapAnalysisFilter(cycle, organizationA, "계정가", YearMonth.of(2026, 10), null), null, null));
        for (GapAnalysisFilter filter : filters) {
            same(legacy.findExceedingGaps(filter, null, null), gapAnalysis.findExceedingGaps(filter, null, null));
            same(legacy.findExceedingGaps(filter, exceedingGap, 1), gapAnalysis.findExceedingGaps(filter, exceedingGap, 1));
            same(legacy.findExceedingGaps(filter, null, 2), gapAnalysis.findExceedingGaps(filter, null, 2));
            same(legacy.findReasonIds(filter, null, null), gapAnalysis.findReasonIds(filter, null, null));
            same(legacy.findReasonIds(filter, reasonId, 5), gapAnalysis.findReasonIds(filter, reasonId, 5));
        }
        long summary = jdbc.queryForObject("select min(summary_cell_value_id) from cell_contributions where summary_cell_value_id in "
                + "(select cell_value_id from cell_values where parse_run_id = ?)", Long.class, latestA.parseRun().parseRunId());
        nonEmpty(gapAnalysis.findContributions(summary, null, null));
        same(legacy.findContributions(summary, null, null), gapAnalysis.findContributions(summary, null, null));
        same(legacy.findContributions(summary, null, 1), gapAnalysis.findContributions(summary, null, 1));
        long first = gapAnalysis.findContributions(summary, null, 1).getFirst().cellContributionId();
        same(legacy.findContributions(summary, first, null), gapAnalysis.findContributions(summary, first, null));
    }

    @Test
    void 갭_문맥_조회가_같다() {
        LegacyGapContextQueryRepository legacy = new LegacyGapContextQueryRepository(jdbcClient, jsonMapper);
        long run = latestA.parseRun().parseRunId();

        same(legacy.findPolicyForCycleTarget(targetA), gapContext.findPolicyForCycleTarget(targetA));
        same(legacy.findPolicyForCycleTarget(-1L), gapContext.findPolicyForCycleTarget(-1L));
        same(legacy.findPolicyForCycle(cycle), gapContext.findPolicyForCycle(cycle));
        same(legacy.findPolicyForCycle(-1L), gapContext.findPolicyForCycle(-1L));
        nonEmpty(gapContext.findIssues(run));
        same(legacy.findIssues(run), gapContext.findIssues(run));
        same(legacy.findIssues(monthlyA.parseRun().parseRunId()), gapContext.findIssues(monthlyA.parseRun().parseRunId()));
    }

    @Test
    void 갭_기준_조회와_추가가_같다() {
        LegacyGapPolicyRepository legacy = new LegacyGapPolicyRepository(jdbcClient, jsonMapper);
        int revisionNo = gapPolicy.findPolicy(policy).orElseThrow().gapPolicyRevisionNo();

        same(legacy.findPolicy(policy), gapPolicy.findPolicy(policy));
        same(legacy.findPolicy(-1), gapPolicy.findPolicy(-1));
        same(legacy.findLatestPolicy(), gapPolicy.findLatestPolicy());
        same(legacy.findLatestPolicyAfter(revisionNo - 1), gapPolicy.findLatestPolicyAfter(revisionNo - 1));
        same(legacy.findLatestPolicyAfter(revisionNo), gapPolicy.findLatestPolicyAfter(revisionNo));

        long legacyId = legacy.insert(new LegacyGapPolicyRepository.NewGapPolicy(revisionNo + 1, null,
                new java.math.BigDecimal("5.0"), "AND", "{\"x\": 1}", "{}", planner, NOW));
        long currentId = gapPolicy.insert(new GapPolicyRepository.NewGapPolicy(revisionNo + 2, null,
                new java.math.BigDecimal("5.0"), "AND", "{\"x\": 1}", "{}", planner, NOW));
        same(legacy.findPolicy(legacyId).toString().replaceAll("gapPolicyId=\\d+, gapPolicyRevisionNo=\\d+", ""),
                gapPolicy.findPolicy(currentId).toString().replaceAll("gapPolicyId=\\d+, gapPolicyRevisionNo=\\d+", ""));
    }

    @Test
    void 핑_조회가_같다() {
        LegacyPingQueryRepository legacy = new LegacyPingQueryRepository(jdbcClient);
        Long latest = latestA.version().documentVersionId();
        Long other = monthlyB.version().documentVersionId();

        same(legacy.hasExceedingGap(latest), ping.hasExceedingGap(latest));
        same(legacy.hasExceedingGap(other), ping.hasExceedingGap(other));
        assertThat(ping.hasExceedingGap(latest)).isTrue();
        nonEmpty(ping.findReminderCandidates());
        same(legacy.findReminderCandidates(), ping.findReminderCandidates());
        same(legacy.findCycleOrganizationIds(cycle), ping.findCycleOrganizationIds(cycle));
        same(legacy.findCycleOrganizationIds(-1L), ping.findCycleOrganizationIds(-1L));
    }

    @Test
    void 소명_셀_조회가_같다() {
        LegacyReasonCellQueryRepository legacy = new LegacyReasonCellQueryRepository(jdbcClient);
        List<Long> ids = jdbc.queryForList("select gap_cell_id from gap_cells order by 1 desc limit 5", Long.class);

        nonEmpty(reasonCell.findCells(ids));
        same(legacy.findCells(ids), reasonCell.findCells(ids));
        same(legacy.findCells(Set.of(-1L)), reasonCell.findCells(Set.of(-1L)));
        same(legacy.findCells(List.of()), reasonCell.findCells(List.of()));
    }

    @Test
    void 인식_결과_조회가_같다() {
        LegacyParseViewQueryRepository legacy = new LegacyParseViewQueryRepository(jdbcClient, jsonMapper);
        long run = latestA.parseRun().parseRunId();
        List<Long> rows = jdbc.queryForList("select data_row_id from data_rows where parse_run_id = ? order by 1", Long.class, run);
        long sheet = jdbc.queryForObject("select min(version_sheet_id) from version_sheets where parse_run_id = ?", Long.class, run);
        List<Long> cells = jdbc.queryForList("select cell_value_id from cell_values where parse_run_id = ? order by 1 desc limit 4",
                Long.class, run);

        same(legacy.findTemplates(), parseView.findTemplates());
        same(legacy.findTemplate(template), parseView.findTemplate(template));
        same(legacy.findTemplate(-1), parseView.findTemplate(-1));
        same(legacy.findTemplateRevision(revision), parseView.findTemplateRevision(revision));
        same(legacy.findTemplateRevision(-1), parseView.findTemplateRevision(-1));
        nonEmpty(parseView.findReferenceCodes(revision));
        same(legacy.findReferenceCodes(revision), parseView.findReferenceCodes(revision));
        same(legacy.findLatestParseRunId(latestA.version().documentVersionId()),
                parseView.findLatestParseRunId(latestA.version().documentVersionId()));
        same(legacy.findLatestParseRunId(-1), parseView.findLatestParseRunId(-1));
        nonEmpty(parseView.findSheets(run, null));
        same(legacy.findSheets(run, null), parseView.findSheets(run, null));
        same(legacy.findSheets(run, sheet), parseView.findSheets(run, sheet));
        nonEmpty(rows);
        same(legacy.findRows(run, null, null, null), parseView.findRows(run, null, null, null));
        same(legacy.findRows(run, sheet, null, null), parseView.findRows(run, sheet, null, null));
        same(legacy.findRows(run, null, rows.getFirst(), 1), parseView.findRows(run, null, rows.getFirst(), 1));
        same(legacy.findRows(run, sheet, null, 1), parseView.findRows(run, sheet, null, 1));
        same(legacy.findRow(rows.getFirst()), parseView.findRow(rows.getFirst()));
        same(legacy.findRow(-1), parseView.findRow(-1));
        nonEmpty(parseView.findCellsOfRows(run, rows));
        same(legacy.findCellsOfRows(run, rows), parseView.findCellsOfRows(run, rows));
        same(legacy.findCellsOfRows(run, List.of()), parseView.findCellsOfRows(run, List.of()));
        same(legacy.findCellsByIds(Set.copyOf(cells)), parseView.findCellsByIds(Set.copyOf(cells)));
        same(legacy.findCellsByIds(List.of()), parseView.findCellsByIds(List.of()));
        same(legacy.findRowsByIds(Set.copyOf(rows)), parseView.findRowsByIds(Set.copyOf(rows)));
        same(legacy.findRowsByIds(List.of()), parseView.findRowsByIds(List.of()));
        same(legacy.findCell(cells.getFirst()), parseView.findCell(cells.getFirst()));
        same(legacy.findCell(-1), parseView.findCell(-1));
    }

    @Test
    void 업로드_조회가_같다() {
        LegacyUploadQueryRepository legacy = new LegacyUploadQueryRepository(jdbcClient);

        same(legacy.findLatestConfirmedTemplateRevisionId(template), uploadQuery.findLatestConfirmedTemplateRevisionId(template));
        same(legacy.findLatestConfirmedTemplateRevisionId(-1L), uploadQuery.findLatestConfirmedTemplateRevisionId(-1L));
        same(legacy.findLedgerAttribution(ledgerA), uploadQuery.findLedgerAttribution(ledgerA));
        same(legacy.findLedgerAttribution(-1L), uploadQuery.findLedgerAttribution(-1L));
        same(legacy.findTargetAttribution(targetA), uploadQuery.findTargetAttribution(targetA));
        same(legacy.findTargetAttribution(-1L), uploadQuery.findTargetAttribution(-1L));
    }

    @Test
    void 파싱_데이터_조회가_같다() {
        LegacyParsedDataQueryRepository legacy = new LegacyParsedDataQueryRepository(jdbcClient);
        Long version = latestA.version().documentVersionId();
        Long run = latestA.parseRun().parseRunId();

        same(legacy.findLatestSucceededParseRunId(version), parsedData.findLatestSucceededParseRunId(version));
        same(legacy.findLatestSucceededParseRunId(-1L), parsedData.findLatestSucceededParseRunId(-1L));
        same(legacy.findParseRun(run), parsedData.findParseRun(run));
        same(legacy.findParseRun(-1L), parsedData.findParseRun(-1L));
        nonEmpty(parsedData.findCells(run, null, null));
        same(legacy.findCells(run, null, null), parsedData.findCells(run, null, null));
        nonEmpty(parsedData.findCells(run, "계정가", YearMonth.of(2026, 10)));
        same(legacy.findCells(run, "계정가", null), parsedData.findCells(run, "계정가", null));
        same(legacy.findCells(run, null, YearMonth.of(2026, 9)), parsedData.findCells(run, null, YearMonth.of(2026, 9)));
        same(legacy.findCells(run, "계정나", YearMonth.of(2026, 8)), parsedData.findCells(run, "계정나", YearMonth.of(2026, 8)));
    }

    @Test
    void 파싱_결과_조회가_같다() {
        LegacyParseResultRepository legacy = new LegacyParseResultRepository(jdbcClient, namedJdbc, jsonMapper);
        Long version = latestA.version().documentVersionId();
        jdbc.update("update document_versions set document_version_actual_through_month = null where document_version_id = ?",
                monthlyB.version().documentVersionId());

        same(legacy.findVersion(version), parseResult.findVersion(version));
        same(legacy.findVersion(monthlyB.version().documentVersionId()), parseResult.findVersion(monthlyB.version().documentVersionId()));
        assertThat(parseResult.findVersion(monthlyB.version().documentVersionId())).isPresent();
        same(legacy.findVersion(-1), parseResult.findVersion(-1));
        same(legacy.findMappingRules(revision), parseResult.findMappingRules(revision));
        same(legacy.findMappingRules(-1), parseResult.findMappingRules(-1));
        same(new java.util.TreeMap<>(legacy.findOrganizationIds(List.of("D1", "D2", "없음"))),
                new java.util.TreeMap<>(parseResult.findOrganizationIds(List.of("D1", "D2", "없음"))));
        same(legacy.findOrganizationIds(List.of()), parseResult.findOrganizationIds(List.of()));
    }

    @Test
    void 파싱_결과_적재가_같다() {
        LegacyParseResultRepository legacy = new LegacyParseResultRepository(jdbcClient, namedJdbc, jsonMapper);
        Long version = latestA.version().documentVersionId();

        long legacyRun = loadWithLegacy(legacy, version);
        long currentRun = loadWithCurrent(version);

        for (String table : List.of("parse_runs", "version_sheets", "data_rows", "cell_values", "parse_issues")) {
            same(snapshot(table, legacyRun), snapshot(table, currentRun));
        }
        assertThat(jdbc.queryForObject("select count(*) from cell_values where parse_run_id = ?", Integer.class, currentRun))
                .isEqualTo(2_500);
        assertThat(jdbc.queryForObject("select count(*) from parse_issues where current_parse_run_id = ?", Integer.class, currentRun))
                .isEqualTo(4);
    }

    /** 실행·시트·줄 id는 실행마다 다르므로 빼고, 넣은 순서(id 순)로 비교한다. */
    private List<String> snapshot(String table, long run) {
        String where = switch (table) {
            case "parse_runs" -> "parse_run_id = ?";
            case "parse_issues" -> "current_parse_run_id = ?";
            default -> "parse_run_id = ?";
        };
        String id = table.substring(0, table.length() - 1) + "_id";
        return jdbc.queryForList("select (to_jsonb(t) - '" + id + "' - 'parse_run_id' - 'current_parse_run_id' - 'version_sheet_id'"
                + " - 'data_row_id' - 'baseline_parse_run_id')::text from " + table + " t where " + where + " order by " + id,
                String.class, run);
    }

    private long loadWithLegacy(LegacyParseResultRepository repository, Long version) {
        long run = repository.insertParseRun(version, revision, "eq/1", "SUCCEEDED", 10, 9, NOW, null);
        long sheet = repository.insertVersionSheet(run, "시트", 0, "DETAIL", java.util.Map.of("sheet", "x", "n", 2), display());
        long row = repository.insertDataRow(run, new LegacyParseResultRepository.NewDataRow(sheet, organizationA, 6, "k", "계정가", "DETAIL", java.util.Map.of("section", "S")));
        long row2 = repository.insertDataRow(run, new LegacyParseResultRepository.NewDataRow(sheet, null, 7, "k2", null, "DETAIL", java.util.Map.of()));
        repository.insertCellValues(run, java.util.stream.IntStream.range(0, 2_500).mapToObj(i -> new LegacyParseResultRepository.NewCellValue(
                i % 2 == 0 ? row : row2, "A" + i, i % 3 == 0 ? null : LocalDate.of(2026, 1 + i % 12, 1), i % 3 == 0 ? null : LocalDate.of(2026, 1 + i % 12, 1),
                "MONTH", "ACTUAL", "AMOUNT", i % 5 == 0 ? null : "KRW_THOUSAND", i % 7 == 0 ? null : new java.math.BigDecimal(i + ".50"),
                i % 4 == 0 ? null : "raw" + i, java.math.BigDecimal.ONE, "RECOGNIZED")).toList());
        repository.insertConfirmedValueChanges(run, baselineA.parseRun().parseRunId(), List.of(
                new LegacyParseResultRepository.ConfirmedValueChange(row2, "B7", java.util.Map.of("m", "x")),
                new LegacyParseResultRepository.ConfirmedValueChange(-1, "B8", java.util.Map.of()),
                new LegacyParseResultRepository.ConfirmedValueChange(row, "B6", java.util.Map.of("m", "y"))));
        repository.insertParseIssues(run, List.of(
                new LegacyParseResultRepository.NewParseIssue(sheet, "C1", "CODE_TYPO", "WARNING", java.util.Map.of("a", "1")),
                new LegacyParseResultRepository.NewParseIssue(null, null, "BOUNDARY_UNKNOWN", "WARNING", java.util.Map.of())));
        repository.insertCellValues(run, List.of());
        repository.insertConfirmedValueChanges(run, baselineA.parseRun().parseRunId(), List.of());
        repository.insertParseIssues(run, List.of());
        return run;
    }

    private long loadWithCurrent(Long version) {
        long run = parseResult.insertParseRun(version, revision, "eq/1", "SUCCEEDED", 10, 9, NOW, null);
        long sheet = parseResult.insertVersionSheet(run, "시트", 0, "DETAIL", java.util.Map.of("sheet", "x", "n", 2), display());
        long row = parseResult.insertDataRow(run, new ParseResultRepository.NewDataRow(sheet, organizationA, 6, "k", "계정가", "DETAIL", java.util.Map.of("section", "S")));
        long row2 = parseResult.insertDataRow(run, new ParseResultRepository.NewDataRow(sheet, null, 7, "k2", null, "DETAIL", java.util.Map.of()));
        parseResult.insertCellValues(run, java.util.stream.IntStream.range(0, 2_500).mapToObj(i -> new ParseResultRepository.NewCellValue(
                i % 2 == 0 ? row : row2, "A" + i, i % 3 == 0 ? null : LocalDate.of(2026, 1 + i % 12, 1), i % 3 == 0 ? null : LocalDate.of(2026, 1 + i % 12, 1),
                "MONTH", "ACTUAL", "AMOUNT", i % 5 == 0 ? null : "KRW_THOUSAND", i % 7 == 0 ? null : new java.math.BigDecimal(i + ".50"),
                i % 4 == 0 ? null : "raw" + i, java.math.BigDecimal.ONE, "RECOGNIZED")).toList());
        parseResult.insertConfirmedValueChanges(run, baselineA.parseRun().parseRunId(), List.of(
                new ParseResultRepository.ConfirmedValueChange(row2, "B7", java.util.Map.of("m", "x")),
                new ParseResultRepository.ConfirmedValueChange(-1, "B8", java.util.Map.of()),
                new ParseResultRepository.ConfirmedValueChange(row, "B6", java.util.Map.of("m", "y"))));
        parseResult.insertParseIssues(run, List.of(
                new ParseResultRepository.NewParseIssue(sheet, "C1", "CODE_TYPO", "WARNING", java.util.Map.of("a", "1")),
                new ParseResultRepository.NewParseIssue(null, null, "BOUNDARY_UNKNOWN", "WARNING", java.util.Map.of())));
        parseResult.insertCellValues(run, List.of());
        parseResult.insertConfirmedValueChanges(run, baselineA.parseRun().parseRunId(), List.of());
        parseResult.insertParseIssues(run, List.of());
        return run;
    }

    private static SheetDisplay display() {
        return new SheetDisplay(List.of("A", "B"), List.of(List.of(new SheetDisplay.Header("h", 2))), java.util.Map.of("A", "a"), List.of("B"));
    }

    private static void same(Object legacy, Object current) {
        assertThat(String.valueOf(current)).isEqualTo(String.valueOf(legacy));
    }

    private static void nonEmpty(List<?> values) {
        assertThat(values).as("비교할 데이터가 있어야 한다").isNotEmpty();
    }

    private UploadResponse upload(long ledger, Long target, String team, int september, int august) {
        byte[] workbook = TestWorkbook.withCodeSheets().answerBoundary(YearMonth.of(2026, 9))
                .block(TestWorkbook.OPEX, 4, 5, "AS", "'26년 실적", "연간 추정")
                .set(TestWorkbook.OPEX, "F6", team).set(TestWorkbook.OPEX, "J6", "B100")
                .set(TestWorkbook.OPEX, "BA6", august).set(TestWorkbook.OPEX, "BB6", september)
                .set(TestWorkbook.OPEX, "F7", team).set(TestWorkbook.OPEX, "J7", "B200")
                .set(TestWorkbook.OPEX, "BB7", september / 2)
                // 9월까지 실적이라 10월(BC)은 추정 칸이다. 추정이 바뀌어야 갭이 생긴다.
                .set(TestWorkbook.OPEX, "BC6", september * 2).set(TestWorkbook.OPEX, "BC7", september / 4)
                .bytes();
        return uploadService.upload(uploader, new UploadCommand("it-eq.xlsx", workbook, ledger, template, "", null, target));
    }

    private long approve(UploadResponse uploaded) {
        reviewDecisionService.approve(uploaded.version().documentVersionId(), uploaded.parseRun().parseRunId(),
                uploaded.version().documentVersionRowVersion(), planner);
        return jdbc.queryForObject("""
                select max(review_event_id) from review_events where document_version_id = ?
                """, Long.class, uploaded.version().documentVersionId());
    }

    private long user(String key) {
        return jdbc.queryForObject("""
                insert into app_users (app_user_oauth_subject, app_user_email, app_user_display_name, app_user_role)
                values (?, ?, ?, 'PLANNER') returning app_user_id
                """, Long.class, key, key + "@example.com", key);
    }

    private long organization(String key) {
        return jdbc.queryForObject("""
                insert into organizations (organization_key, organization_kind, organization_name)
                values (?, 'TEAM', ?) returning organization_id
                """, Long.class, key, key);
    }

    private long ledger(long organization) {
        return jdbc.queryForObject("""
                insert into ledgers (organization_id, template_id, ledger_planning_year, ledger_name)
                values (?, ?, ?, 'IT') returning ledger_id
                """, Long.class, organization, template, YEAR);
    }

    private long target(long ledger) {
        return jdbc.queryForObject("""
                insert into cycle_targets (collection_cycle_id, ledger_id) values (?, ?) returning cycle_target_id
                """, Long.class, cycle, ledger);
    }

    private static String attachment1Layout() {
        try (InputStream in = MyBatisEquivalenceIntegrationTest.class.getClassLoader()
                .getResourceAsStream("template-layouts/attachment1.json")) {
            return new String(in.readAllBytes(), StandardCharsets.UTF_8);
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }
}
