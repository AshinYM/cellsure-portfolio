// OpenAPI의 API ID 순서대로 둔다. 경로·필드는 docs/개발문서/05_API/cellsure-openapi.yaml이 기준이다.
import { download, request, requestList } from './client'
import type * as S from './schema'

/**
 * 계약 변경 제안: API-AG-01 응답에는 조직별 금액이 없어 화면 명세의 "조직별 월별 금액" 행을 그릴 수 없다.
 * 서버가 organization_values를 주면 보이고, 없으면 합계 줄만 보인다.
 */
export type AggregateView = S.Aggregate & {
  organization_values?: Array<{ ledger_id: string; period_month: string; account_key: string | null; approved_amount: string | null }>
}
export type ScenarioDetail = Omit<S.ScenarioView, 'aggregate'> & { aggregate: AggregateView }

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
  users: () => list<S.Identity>('/users'),
  assignUser: (userId: string, input: S.UserAssignmentInput) => request<S.Identity>('PUT', `/users/${id(userId)}/assignment`, { json: input }),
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
  savePingSettings: (cycleId: string, input: S.PingSettingsInput) => request<S.PingSettings>('PUT', '/ping-settings', { json: input, query: { collection_cycle_id: cycleId } }),
  aggregates: (cycleId: string) => get<AggregateView>('/aggregates', { collection_cycle_id: cycleId }),
  /** 최신 개정이 맨 앞이다. */
  adjustments: (cycleId: string) => list<S.Adjustment>('/adjustments', { collection_cycle_id: cycleId }).then((list) => ordered(list, (a) => -a.set.adjustment_set_revision_no)),
  saveAdjustments: (cycleId: string, input: S.AdjustmentInput) => post<S.Adjustment>(`/cycles/${id(cycleId)}/adjustments`, input),
  scenarios: (cycleId: string) => list<S.Scenario>('/scenarios', { collection_cycle_id: cycleId }),
  saveScenario: (input: S.ScenarioInput) => post<ScenarioDetail>('/scenarios', input),
  scenarioComparison: (left: string, right: string) => get<S.ScenarioDifference>('/scenario-comparisons', { left_scenario_id: left, right_scenario_id: right }),
  exportXlsx: (input: S.ExportInput) => download('POST', '/exports', { json: input }),
  consolidated: (cycleId: string) => get<S.ConsolidatedAggregate>('/consolidated-aggregates', { collection_cycle_id: cycleId }),
  cycles: () => list<S.Cycle>('/cycles').then((list) => ordered(list, (c) => time(c.collection_cycle_collection_month))),
  submissions: (cycleId: string) => list<S.Submission>('/submissions', { collection_cycle_id: cycleId }).then((list) => list.map((s) => ({ ...orderLineage(s), reasons: orderReasons(s.reasons) }))),
  source: (versionId: string) => download('GET', `/versions/${id(versionId)}/source`),
  reviewHistory: (versionId: string) => get<S.ReviewHistory>(`/versions/${id(versionId)}/review-history`),
  validationResults: () => list<S.Metric>('/validation-results'),
}
