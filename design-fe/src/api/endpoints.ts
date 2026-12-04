// OpenAPI의 API ID 순서대로 둔다. 경로·필드는 docs/개발문서/05_API/cellsure-openapi.yaml이 기준이다.
import type { AnnualInsightsData } from './annualInsights'
import type { ExplanationAuditData } from './explanationAudits'
import type { MonthlyCausesData } from './monthlyCauses'
import { download, request, requestList } from './client'
import type { AgentRun, AgentRunInput, CycleCloseInput, CycleWithClosing, ProposalConfirmInput, ProposalDiscardInput, ProposalScope, ProposalStatus } from './agent'
import { COMPANY_ROOM, INBOX_UPDATED_EVENT, type InboxItem, type InboxReadResult } from './inbox'
import type * as S from './schema'
import { replacePrimary } from './userAssignments'

/** API-AG-01. organization_values는 OpenAPI 선택 필드다(BE가 안 주면 합계 줄만 보인다). 생성 타입을 그대로 쓴다. */
export type AggregateView = S.Aggregate
export type ScenarioDetail = S.ScenarioView
/** API-NT-03 입력. 리마인드 일수는 정수 하나 또는 목록(0~60, 최대 7개, CELL-206)이며 OpenAPI ReminderDays와 같다. */
export type PingSettingsInput = S.PingSettingsInput

// 목록의 정렬은 계약에 없다(TBD D-23). 화면은 "마지막이 최신"으로 읽으므로 받는 자리에서 오래된 것부터로 맞춘다.
function ordered<T>(items: T[], key: (item: T) => number): T[] {
  return [...items].sort((a, b) => key(a) - key(b))
}
const time = (value: string) => Date.parse(value)
const orderLineage = <T extends { versions: S.Version[]; review_events: S.ReviewEvent[] }>(value: T): T => ({
  ...value, versions: ordered(value.versions, (v) => v.document_version_version_no), review_events: ordered(value.review_events, (e) => time(e.review_event_acted_at)),
})
const orderReason = (view: S.ReasonView): S.ReasonView => ({ ...view, revisions: ordered(view.revisions, (r) => r.reason_revision_revision_no) })
const orderReasons = (views: S.ReasonView[]) => views.map(orderReason)

/** 경로에 넣는 ID. 예약 문자가 섞여도 다른 경로나 쿼리로 읽히지 않게 한다. */
const id = encodeURIComponent
const list = <T>(path: string, query?: Record<string, string | number | null | undefined>) => requestList<T>(path, query)
const get = <T>(path: string, query?: Record<string, string | number | null | undefined>) => request<T>('GET', path, { query })
const post = <T>(path: string, json: unknown, query?: Record<string, string | number | null | undefined>) => request<T>('POST', path, { json, query })

export const api = {
  me: () => get<S.Identity>('/me'),
  /** 로그아웃(API-AUTH-08). 세션이 없어도 성공한다. */
  logout: () => request<null>('POST', '/auth/logout'),
  users: () => list<S.Identity>('/users'),
  assignUser: (userId: string, input: S.UserAssignmentInput) => request<S.Identity>('PUT', `/users/${id(userId)}/assignment`, { json: input }),
  replacePrimary,
  deleteUser: (userId: string) => request<{ app_user_id: string }>('DELETE', `/users/${id(userId)}`),
  organizations: () => list<S.Organization>('/organizations'),
  templates: () => get<S.Template[]>('/templates'),
  upload: (form: FormData) => request<S.UploadResult>('POST', '/uploads', { form }),
  recognition: (versionId: string) => get<S.Recognition>(`/versions/${id(versionId)}/recognition`),
  grid: (parseRunId: string) => get<S.Grid>(`/parse-runs/${id(parseRunId)}/grid`),
  ledgers: (query: { organization_id?: string; template_id?: string; ledger_planning_year?: number } = {}) => list<S.Ledger>('/ledgers', query),
  lineage: (ledgerId: string) => get<S.Lineage>(`/ledgers/${id(ledgerId)}/lineage`).then(orderLineage),
  approvals: (ledgerId: string) => list<S.ReviewEvent>(`/ledgers/${id(ledgerId)}/approvals`),
  baseline: (ledgerId: string, reviewEventId?: string) => get<S.ApprovedView>(`/ledgers/${id(ledgerId)}/baseline`, { review_event_id: reviewEventId }),
  compare: (left: string, right: string) => list<S.Difference>('/version-comparisons', { left_document_version_id: left, right_document_version_id: right }),
  gaps: (versionId: string) => get<S.GapView>(`/versions/${id(versionId)}/gaps`),
  gapPolicies: (cycleId: string) => get<S.PolicyView>('/gap-policies', { collection_cycle_id: cycleId }),
  saveGapPolicy: (cycleId: string, input: S.PolicyInput) => post<S.GapPolicy>('/gap-policies', input, { collection_cycle_id: cycleId }),
  gapAnalysis: (query: { collection_cycle_id: string; organization_id?: string; period_month?: string; comparison_kind?: string; comparison_basis?: string }) => get<S.GapOverview>('/gap-analysis', query),
  gapAnalysisReasons: (cycleId: string, month?: string) => list<S.ReasonView>('/gap-analysis/reasons', { collection_cycle_id: cycleId, period_month: month }).then(orderReasons),
  reasons: (versionId: string) => get<S.ReasonView[]>(`/versions/${id(versionId)}/reasons`).then(orderReasons),
  saveReason: (versionId: string, input: S.ReasonInput) => post<S.ReasonView>(`/versions/${id(versionId)}/reasons`, input),
  /** API-RS-03. 원문을 덮어쓰지 않고 새 개정과 새 셀 묶음을 추가한다. */
  reviseReason: (reasonId: string, input: S.ReasonInput) => post<S.ReasonView>(`/reasons/${id(reasonId)}/revisions`, input).then(orderReason),
  requestReview: (versionId: string, input: S.SubmitInput) => post<S.ReviewResult>(`/versions/${id(versionId)}/review-requests`, input),
  savePlanningRevision: (reasonId: string, input: S.PlanningInput) => post<S.ReasonView>(`/reasons/${id(reasonId)}/planning-revisions`, input),
  approve: (versionId: string, input: S.ApprovalInput) => post<S.ReviewResult>(`/versions/${id(versionId)}/approvals`, input),
  reject: (versionId: string, input: S.RejectionInput) => post<S.ReviewResult>(`/versions/${id(versionId)}/rejections`, input),
  revoke: (versionId: string, input: S.RevokeInput) => post<S.ReviewResult>(`/versions/${id(versionId)}/revocations`, input),
  ping: (input: S.PingInput) => post<S.Notification[]>('/pings', input),
  pingSettings: (cycleId: string) => get<S.PingSettings>('/ping-settings', { collection_cycle_id: cycleId }),
  savePingSettings: (cycleId: string, input: PingSettingsInput) => request<S.PingSettings>('PUT', '/ping-settings', { json: input, query: { collection_cycle_id: cycleId } }),
  annualInsights: (cycleId: string) => get<AnnualInsightsData>('/annual-insights', { collection_cycle_id: cycleId }),
  explanationAudits: (cycleId: string) => get<ExplanationAuditData>('/explanation-audits', { collection_cycle_id: cycleId }),
  /** API-GP-09. 회차 월의 영업이익 차이를 원인 → 조직 → 계정으로 나눈 분석 결과 */
  monthlyCauses: (cycleId: string) => get<MonthlyCausesData>('/monthly-causes', { collection_cycle_id: cycleId }),
  aggregates: (cycleId: string) => get<AggregateView>('/aggregates', { collection_cycle_id: cycleId }),
  /** 최신 개정이 맨 앞이다. */
  adjustments: (cycleId: string) => list<S.Adjustment>('/adjustments', { collection_cycle_id: cycleId }).then((list) => ordered(list, (a) => -a.set.adjustment_set_revision_no)),
  saveAdjustments: (cycleId: string, input: S.AdjustmentInput) => post<S.Adjustment>(`/cycles/${id(cycleId)}/adjustments`, input),
  scenarios: (cycleId: string) => list<S.Scenario>('/scenarios', { collection_cycle_id: cycleId }),
  saveScenario: (input: S.ScenarioInput) => post<ScenarioDetail>('/scenarios', input),
  scenario: (scenarioId: string) => get<ScenarioDetail>(`/scenarios/${id(scenarioId)}`),
  scenarioComparison: (left: string, right: string) => get<S.ScenarioDifference>('/scenario-comparisons', { left_scenario_id: left, right_scenario_id: right }),
  exportXlsx: (input: S.ExportInput) => download('POST', '/exports', { json: input }),
  consolidated: (cycleId: string) => get<S.ConsolidatedAggregate>('/consolidated-aggregates', { collection_cycle_id: cycleId }),
  cycles: () => list<CycleWithClosing>('/cycles').then((list) => ordered(list, (c) => time(c.collection_cycle_collection_month))),
  submissions: (cycleId: string) => list<S.Submission>('/submissions', { collection_cycle_id: cycleId }).then((list) => list.map((s) => ({ ...orderLineage(s), reasons: orderReasons(s.reasons) }))),
  source: (versionId: string) => download('GET', `/versions/${id(versionId)}/source`),
  reviewHistory: (versionId: string) => get<S.ReviewHistory>(`/versions/${id(versionId)}/review-history`),
  /** API-SY-05·06(BE 계약 초안 3.2). 경영기획만. 마감 회차에는 쓰기가 막힌다. */
  closeCycle: (cycleId: string, input: CycleCloseInput) => post<CycleWithClosing>(`/cycles/${id(cycleId)}/close`, input),
  reopenCycle: (cycleId: string, input: CycleCloseInput) => post<CycleWithClosing>(`/cycles/${id(cycleId)}/reopen`, input),
  /** API-SY-07. 경영기획만. 활성 조직별 첨부1 원장·1~12월 미개시 회차·제출 대상 중 빠진 것만 만든다. 만들 것이 없으면 409. */
  openPlanningYear: (input: S.PlanningYearOpenRequest) => post<S.PlanningYearResult>('/planning-years', input),
  /** API-AX-02. scope=team은 계약 초안 3.1(OpenAPI에 아직 없음). 최신 제안이 맨 앞이다. */
  agentProposals: (scope: ProposalScope = 'mine', status?: ProposalStatus) => list<S.AgentProposal>('/agent-proposals', { scope, status }).then((items) => ordered(items, (p) => -time(p.agent_proposal_created_at))),
  agentProposal: (proposalId: string) => get<S.AgentProposal>(`/agent-proposals/${id(proposalId)}`),
  confirmAgentProposal: (proposalId: string, input: ProposalConfirmInput = {}) => post<S.AgentProposal>(`/agent-proposals/${id(proposalId)}/confirm`, input),
  discardAgentProposal: (proposalId: string, input: ProposalDiscardInput = {}) => post<S.AgentProposal>(`/agent-proposals/${id(proposalId)}/discard`, input),
  /** API-AX-07~09(BE 계약 초안 3.3). 요청은 대기열에 쌓이고 AX가 가져가 처리한다. 결과는 조회(폴링)로 받는다. */
  createAgentRun: (input: AgentRunInput) => post<AgentRun>('/agent-runs', input),
  agentRuns: (status?: AgentRun['agent_run_status']) => list<AgentRun>('/agent-runs', { status }),
  agentRun: (runId: string) => get<AgentRun>(`/agent-runs/${id(runId)}`),
  /** API-AX-13. 확인 대기가 있는 방이 먼저, 그다음 최신순(서버 정렬). 경영기획은 전체, 조직 담당자는 자기 조직. */
  agentThreads: () => list<S.AgentThread>('/agent-threads'),
  /** API-AX-14. 메시지는 시간순, 제안은 확정할 수 있는 것의 모든 상태. */
  agentThread: (kind: 'version' | 'cycle', threadId: string) => get<S.AgentThreadDetail>(`/agent-threads/${kind}/${id(threadId)}`),
  /** 받은 알림함(BE 계약 초안, OpenAPI 반영 전). 최신순. unreadOnly면 안 읽은 것만. */
  inbox: ({ unreadOnly = false }: { unreadOnly?: boolean } = {}) => list<InboxItem>('/notifications/inbox', { unread_only: unreadOnly ? 'true' : undefined }),
  /** 그 조직 방의 내 알림을 모두 읽음으로. 전사 방(COMPANY_ROOM)은 조직 없이 company_wide로 보낸다 */
  markInboxRead: async (roomId: string) => {
    const body = roomId === COMPANY_ROOM ? { company_wide: true } : { organization_id: roomId }
    const result = await post<InboxReadResult>('/notifications/inbox/read', body)
    window.dispatchEvent(new Event(INBOX_UPDATED_EVENT))
    return result
  },
  validationResults: () => list<S.Metric>('/validation-results'),
}
