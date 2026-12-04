// 목 서버의 메모리 DB. 백엔드가 붙기 전까지 화면 흐름을 확인하는 용도다. 값은 모두 합성이다(화면 명세 0.2 기준표).
import { RECOGNITION, VALUE_TYPE, WORKFLOW, WORKFLOW_SCOPE } from '../../domain/codes'
import type { SheetLayout } from '../../domain/grid'
import type * as S from '../schema'
import type { AgentRun, CycleWithClosing } from '../agent'
import type { ScenarioDetail } from '../endpoints'
import { MOCK_SAMPLES } from './shared'

/** 목 알림 행. BE처럼 경영기획 직접 수신 알림(검토 요청 도착·Agent 제안)은 조직 배정 없이 recipient_app_user_id로 받는다(12/4) */
export type MockNotification = Omit<S.Notification, 'organization_member_id' | 'document_version_id'> & {
  organization_member_id: string | null
  document_version_id: string | null
  recipient_app_user_id?: string | null
  agent_proposal_id?: string | null
}

export interface Db {
  seq: number
  users: S.User[]
  memberships: S.Membership[]
  orgs: S.Organization[]
  templates: S.Template[]
  ledgers: S.Ledger[]
  files: S.FileAsset[]
  versions: S.Version[]
  parseRuns: S.ParseRun[]
  sheets: S.Sheet[]
  rows: S.DataRow[]
  cells: S.Cell[]
  issues: S.ParseIssue[]
  reviewEvents: S.ReviewEvent[]
  reasons: S.Reason[]
  revisions: S.ReasonRevision[]
  links: S.ReasonGap[]
  cycles: CycleWithClosing[]
  targets: S.CycleTarget[]
  policies: S.GapPolicy[]
  plannedPolicyId: string | null
  adjustmentSets: S.AdjustmentSet[]
  adjustmentItems: S.AdjustmentItem[]
  scenarios: ScenarioDetail[]
  notifications: MockNotification[]
  metrics: S.Metric[]
  auditEvents: S.AuditEvent[]
  agentProposals: S.AgentProposal[]
  agentRuns: AgentRun[]
  agentMessages: S.AgentMessage[]
  /** 받은 알림함 읽음 시각(notification_id → 시각). 예전에 저장된 목 DB에는 없을 수 있다 */
  inboxReads?: Record<string, string>
}

export function emptyDb(): Db {
  return {
    seq: 0, users: [], memberships: [], orgs: [], templates: [], ledgers: [], files: [], versions: [], parseRuns: [], sheets: [], rows: [], cells: [], issues: [],
    reviewEvents: [], reasons: [], revisions: [], links: [], cycles: [], targets: [], policies: [], plannedPolicyId: null, adjustmentSets: [], adjustmentItems: [],
    scenarios: [], notifications: [], metrics: [], auditEvents: [], agentProposals: [], agentRuns: [], agentMessages: [], inboxReads: {},
  }
}

export function nextId(db: Db, prefix: string): string {
  db.seq += 1
  return `${prefix}-${db.seq}`
}

/** 한 줄 = [팀 코드, 계정, 4월 계획, 5월 계획, 4월 추정, 5월 추정] */
export type SheetLine = [code: string, account: string, planApr: string, planMay: string, estApr: string, estMay: string]

export interface SheetSpec {
  name: string
  role: string
  lines: SheetLine[]
  /** 줄에 속하지 않는 글자 칸(입력 칸이 아닌 곳에 쓴 메모 등) */
  strayLabels?: Record<string, string>
}

export interface IssueSpec {
  sheet: string
  range: string
  type: string
  message: string
}

const VALUE_COLUMNS = [
  { column: 'C', type: VALUE_TYPE.PLAN, month: '2026-04' },
  { column: 'D', type: VALUE_TYPE.PLAN, month: '2026-05' },
  { column: 'E', type: VALUE_TYPE.ESTIMATE, month: '2026-04' },
  { column: 'F', type: VALUE_TYPE.ESTIMATE, month: '2026-05' },
] as const
const MONTH_END: Record<string, string> = { '2026-04': '2026-04-30', '2026-05': '2026-05-31' }
const NUMERIC = /^-?\d+(\.\d+)?$/

function layoutOf(spec: SheetSpec): SheetLayout {
  const labels: Record<string, string> = { ...(spec.strayLabels ?? {}) }
  spec.lines.forEach(([code, account], index) => {
    labels[`A${index + 1}`] = code
    labels[`B${index + 1}`] = account
  })
  return {
    columns: ['A', 'B', 'C', 'D', 'E', 'F'],
    header_rows: [
      [{ label: '팀 코드' }, { label: '계정' }, { label: '2026 계획', span: 2 }, { label: '2026 실적·추정', span: 2 }],
      [{ label: '' }, { label: '' }, { label: '4월' }, { label: '5월' }, { label: '4월(추정)' }, { label: '5월(추정)' }],
    ],
    labels,
    auto_filled: spec.lines.map((_, index) => `B${index + 1}`),
  }
}

/** 시트 명세를 시트·행·셀 레코드로 푼다. 숫자로 읽히지 않는 값은 확인 필요로 둔다. */
function buildSheets(db: Db, parseRunId: string, organizationId: string, specs: SheetSpec[]): { sheets: S.Sheet[]; rows: S.DataRow[]; cells: S.Cell[] } {
  const sheets: S.Sheet[] = []
  const rows: S.DataRow[] = []
  const cells: S.Cell[] = []
  specs.forEach((spec, order) => {
    const sheet: S.Sheet = {
      version_sheet_id: nextId(db, 'sheet'), parse_run_id: parseRunId, version_sheet_sheet_name: spec.name, version_sheet_sheet_order: order + 1,
      version_sheet_sheet_role: spec.role, version_sheet_layout_snapshot: layoutOf(spec) as unknown as Record<string, unknown>,
    }
    sheets.push(sheet)
    spec.lines.forEach((line, index) => {
      const [code, account] = line
      const row: S.DataRow = {
        data_row_id: nextId(db, 'row'), parse_run_id: parseRunId, version_sheet_id: sheet.version_sheet_id, organization_id: organizationId,
        data_row_source_row: index + 1, data_row_business_key: `${spec.name}|${code}|${account}`, data_row_account_key: account, data_row_account_path: account,
        data_row_row_role: 'DETAIL', data_row_dimensions: { team_code: code }, data_row_calculation_basis: null,
      }
      rows.push(row)
      VALUE_COLUMNS.forEach(({ column, type, month }, valueIndex) => {
        const raw = line[valueIndex + 2]
        const recognized = NUMERIC.test(raw)
        cells.push({
          cell_value_id: nextId(db, 'cell'), parse_run_id: parseRunId, data_row_id: row.data_row_id, cell_value_source_cell: `${column}${index + 1}`,
          cell_value_period_start: `${month}-01`, cell_value_period_end: MONTH_END[month], cell_value_period_kind: 'MONTH', cell_value_value_type: type,
          cell_value_value_kind: 'AMOUNT', cell_value_unit_code: 'KRW_THOUSAND', cell_value_normalized_value: recognized ? raw : null, cell_value_raw_value: raw,
          cell_value_unit_multiplier: '1000', cell_value_recognition_status: recognized ? RECOGNITION.RECOGNIZED : RECOGNITION.NEEDS_REVIEW,
        })
      })
    })
  })
  return { sheets, rows, cells }
}

export interface NewVersionInput {
  ledgerId: string
  uploaderId: string
  comment: string
  createdAt: string
  fileName: string
  cycleTargetId: string | null
  sheets: SheetSpec[]
  issues?: IssueSpec[]
  actualThroughMonth?: number | null
}

/** 새 버전을 만들고 파싱 결과(시트·행·셀·확인 필요)를 적재한다. 같은 원장의 검토 대기본은 대체됨이 된다(FR-M3-20). */
export function addVersion(db: Db, input: NewVersionInput): { version: S.Version; parseRun: S.ParseRun } {
  const ledger = db.ledgers.find((l) => l.ledger_id === input.ledgerId)!
  const template = db.templates.find((t) => t.template_id === ledger.template_id)!
  const siblings = db.versions.filter((v) => v.ledger_id === ledger.ledger_id)
  const previous = siblings.at(-1) ?? null
  const fullReview = template.template_workflow_scope === WORKFLOW_SCOPE.FULL

  const file: S.FileAsset = {
    file_asset_id: nextId(db, 'file'), file_asset_original_name: input.fileName, file_asset_file_format: input.fileName.split('.').pop() ?? '',
    file_asset_size_bytes: '20480', app_user_id: input.uploaderId, file_asset_uploaded_at: input.createdAt,
  }
  const version: S.Version = {
    document_version_id: nextId(db, 'ver'), ledger_id: ledger.ledger_id, file_asset_id: file.file_asset_id,
    cycle_target_id: input.cycleTargetId,
    document_version_version_no: siblings.length + 1, comparison_baseline_review_event_id: ledger.current_review_event_id,
    document_version_upload_comment: input.comment, document_version_actual_through_month: input.actualThroughMonth ?? null,
    document_version_workflow_status: fullReview ? WORKFLOW.PENDING : null, app_user_id: input.uploaderId, document_version_created_at: input.createdAt,
    previous_document_version_id: previous?.document_version_id ?? null, superseded_by_document_version_id: null,
    plan_baseline_review_event_id: ledger.plan_review_event_id, document_version_updated_at: input.createdAt, document_version_row_version: 1,
  }
  db.versions = db.versions.map((v) =>
    v.ledger_id === ledger.ledger_id && v.document_version_workflow_status === WORKFLOW.PENDING
      ? { ...v, document_version_workflow_status: WORKFLOW.SUPERSEDED, superseded_by_document_version_id: version.document_version_id, document_version_row_version: v.document_version_row_version + 1 }
      : v,
  )

  const parseRunId = nextId(db, 'run')
  const { sheets, rows, cells } = buildSheets(db, parseRunId, ledger.organization_id, input.sheets)
  const parseRun: S.ParseRun = {
    parse_run_id: parseRunId, document_version_id: version.document_version_id, template_revision_id: 'rev-2', parse_run_parser_version: 'mock-0',
    parse_run_status: 'SUCCEEDED', parse_run_candidate_cell_count: cells.length,
    parse_run_recognized_cell_count: cells.filter((c) => c.cell_value_recognition_status === RECOGNITION.RECOGNIZED).length,
    parse_run_started_at: input.createdAt, parse_run_completed_at: input.createdAt,
  }
  const issues: S.ParseIssue[] = (input.issues ?? []).map((issue) => ({
    parse_issue_id: nextId(db, 'issue'), current_parse_run_id: parseRunId,
    version_sheet_id: sheets.find((s) => s.version_sheet_sheet_name === issue.sheet)?.version_sheet_id ?? null,
    parse_issue_source_range: issue.range, parse_issue_issue_type: issue.type, parse_issue_severity: 'WARNING', parse_issue_detail: { message: issue.message }, baseline_parse_run_id: null,
  }))

  db.files = [...db.files, file]
  db.versions = [...db.versions, version]
  db.parseRuns = [...db.parseRuns, parseRun]
  db.sheets = [...db.sheets, ...sheets]
  db.rows = [...db.rows, ...rows]
  db.cells = [...db.cells, ...cells]
  db.issues = [...db.issues, ...issues]
  return { version, parseRun }
}

/** 이미 적재된 버전의 시트를 SheetSpec으로 되돌린다. 목 업로드는 파일을 읽지 못해 직전 버전 값을 복제한다. */
export function specsOf(db: Db, versionId: string): { sheets: SheetSpec[]; issues: IssueSpec[] } {
  const run = db.parseRuns.find((r) => r.document_version_id === versionId)
  if (!run) return { sheets: [], issues: [] }
  const sheets = db.sheets.filter((s) => s.parse_run_id === run.parse_run_id)
  return {
    sheets: sheets.map((sheet) => {
      const layout = sheet.version_sheet_layout_snapshot as unknown as SheetLayout
      const rows = db.rows.filter((r) => r.version_sheet_id === sheet.version_sheet_id)
      const lineLabels = new Set(rows.flatMap((r) => [`A${r.data_row_source_row}`, `B${r.data_row_source_row}`]))
      return {
        name: sheet.version_sheet_sheet_name,
        role: sheet.version_sheet_sheet_role,
        lines: rows.map((row) => {
          const value = (column: string) => db.cells.find((c) => c.data_row_id === row.data_row_id && c.cell_value_source_cell === `${column}${row.data_row_source_row}`)?.cell_value_raw_value ?? ''
          return [layout.labels[`A${row.data_row_source_row}`] ?? '', layout.labels[`B${row.data_row_source_row}`] ?? '', value('C'), value('D'), value('E'), value('F')] as SheetLine
        }),
        strayLabels: Object.fromEntries(Object.entries(layout.labels).filter(([address]) => !lineLabels.has(address))),
      }
    }),
    issues: db.issues.filter((i) => i.current_parse_run_id === run.parse_run_id).map((issue) => ({
      sheet: sheets.find((s) => s.version_sheet_id === issue.version_sheet_id)?.version_sheet_sheet_name ?? '',
      range: issue.parse_issue_source_range ?? '', type: issue.parse_issue_issue_type, message: String((issue.parse_issue_detail as { message?: string }).message ?? ''),
    })),
  }
}

type Specs = { sheets: SheetSpec[]; issues: IssueSpec[] }
const [REVIEW_SAMPLE, CLEAN_SAMPLE] = MOCK_SAMPLES
const ESTIMATE_FROM = 4 // SheetLine에서 추정 값이 시작하는 자리. 같은 달 계획 값은 두 칸 앞이다.

/** 합성 파일 이름에 맞춰 직전 버전 값을 바꾼다. 정상은 못 읽은 추정 값을 계획 값으로 메우고, 확인 필요는 마지막 줄 5월 추정을 오타로 만든다. */
export function applySample(base: Specs, fileName: string): Specs {
  if (fileName === CLEAN_SAMPLE.name) {
    const readable = (line: SheetLine) => line.map((value, index) => (index >= ESTIMATE_FROM && !NUMERIC.test(value) ? line[index - 2] : value)) as SheetLine
    return { sheets: base.sheets.map((sheet) => ({ ...sheet, lines: sheet.lines.map(readable), strayLabels: undefined })), issues: [] }
  }
  const [first, ...rest] = base.sheets
  if (fileName !== REVIEW_SAMPLE.name || base.issues.length > 0 || !first || first.lines.length === 0) return base
  const lastNo = first.lines.length
  const lines = first.lines.map((line, index) => (index === lastNo - 1 ? ([...line.slice(0, -1), line[5].slice(0, -1) + 'O'] as SheetLine) : line))
  return { sheets: [{ ...first, lines }, ...rest], issues: [{ sheet: first.name, range: `F${lastNo}`, type: 'VALUE_NOT_NUMERIC', message: '오타로 보이는 값' }] }
}

export interface ReviewInput {
  versionId: string
  action: string
  toStatus: string
  actorId: string
  at: string
  comment?: string | null
  revokedEventId?: string | null
}

/** 판단 사건을 남기고 버전 상태와 원장의 현재 반영 버전을 바꾼다. */
export function addReviewEvent(db: Db, input: ReviewInput): S.ReviewEvent {
  const version = db.versions.find((v) => v.document_version_id === input.versionId)!
  const ledger = db.ledgers.find((l) => l.ledger_id === version.ledger_id)!
  const event: S.ReviewEvent = {
    review_event_id: nextId(db, 'ev'), document_version_id: version.document_version_id,
    parse_run_id: db.parseRuns.find((r) => r.document_version_id === version.document_version_id)?.parse_run_id ?? null,
    review_event_action: input.action, review_event_from_status: version.document_version_workflow_status ?? '', review_event_to_status: input.toStatus,
    previous_approval_review_event_id: input.action === 'APPROVE' ? ledger.current_review_event_id : null, revoked_review_event_id: input.revokedEventId ?? null,
    review_event_review_comment: input.comment ?? null, app_user_id: input.actorId, review_event_acted_at: input.at,
  }
  db.reviewEvents = [...db.reviewEvents, event]
  db.versions = db.versions.map((v) =>
    v.document_version_id === version.document_version_id
      ? { ...v, document_version_workflow_status: input.toStatus, document_version_updated_at: input.at, document_version_row_version: v.document_version_row_version + 1 }
      : v,
  )
  if (input.action === 'APPROVE') {
    db.ledgers = db.ledgers.map((l) =>
      l.ledger_id === ledger.ledger_id ? { ...l, current_review_event_id: event.review_event_id, plan_review_event_id: l.plan_review_event_id ?? event.review_event_id, ledger_row_version: l.ledger_row_version + 1 } : l,
    )
  }
  if (input.action === 'REVOKE') {
    const revoked = db.reviewEvents.find((e) => e.review_event_id === input.revokedEventId)
    db.ledgers = db.ledgers.map((l) =>
      l.ledger_id === ledger.ledger_id && l.current_review_event_id === input.revokedEventId
        ? { ...l, current_review_event_id: revoked?.previous_approval_review_event_id ?? null, ledger_row_version: l.ledger_row_version + 1 }
        : l,
    )
  }
  return event
}
