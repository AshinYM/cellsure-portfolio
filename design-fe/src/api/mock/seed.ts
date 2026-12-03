// 합성 시드. 화면 명세 0.2 기준표의 값을 그대로 쓴다. 실제 양식의 셀 위치·값은 쓰지 않는다.
import { REASON_KIND, RESPONSIBILITY, REVIEW_ACTION, ROLE, WORKFLOW, WORKFLOW_SCOPE } from '../../domain/codes'
import type * as S from '../schema'
import { addReviewEvent, addVersion, emptyDb, nextId, type Db, type SheetLine, type SheetSpec } from './db'
import { seedAgentProposals } from './agent'
import { seedAgentMessages } from './agentThreads'
import { aggregateOf, gapsOf } from './engine'

export const CYCLE_ID = 'cycle-2026-11'
const at = (day: string, time: string) => `2026-11-${day}T${time}:00+09:00`

const SALES: SheetSpec = { name: '매출 세부(예시)', role: 'DETAIL', lines: [['S-01', '제품매출', '1000', '1000', '1000', '1000']] }
const opex = (lines: SheetLine[], strayLabels?: Record<string, string>): SheetSpec[] => [{ name: 'OpEx 세부(예시)', role: 'DETAIL', lines, strayLabels }, SALES]
const single = (planAndEstimate: string, estimateApr = planAndEstimate): SheetSpec[] => [
  { name: 'OpEx 세부(예시)', role: 'DETAIL', lines: [['T-01', '외주용역비', planAndEstimate, planAndEstimate, estimateApr, planAndEstimate]] },
]

const A_V1: SheetLine[] = [
  ['T-01', '외주용역비', '100', '100', '100', '100'],
  ['T-02', '지급수수료', '200', '200', '200', '260'],
  ['T-03', '광고선전비', '50', '50', '50', '70'],
  ['T-9X', '(조회 실패)', '30', '30', '30', '30'],
]
const A_V2: SheetLine[] = [['T-01', '외주용역비', '100', '100', '120', '100'], ...A_V1.slice(1)]
const A_V3: SheetLine[] = [
  ['T-01', '외주용역비', '100', '100', '120', '100'],
  ['T-02', '지급수수료', '200', '200', '200', '260'],
  ['T-03', '광고선전비', '50', '50', '80', '70'],
  ['T-9X', '(조회 실패)', '30', '30', '30', '3O'],
]
const A_V3_ISSUES = [
  { sheet: 'OpEx 세부(예시)', range: 'A4', type: 'CODE_NOT_FOUND', message: '코드표에 없는 코드' },
  { sheet: 'OpEx 세부(예시)', range: 'B5', type: 'OUTSIDE_INPUT_CELL', message: '입력 칸이 아닌 곳에 입력' },
  { sheet: 'OpEx 세부(예시)', range: 'F4', type: 'VALUE_NOT_NUMERIC', message: '오타로 보이는 값("3O")' },
]

function user(id: string, name: string, role: string): S.User {
  return { app_user_id: id, app_user_email: `${id}@example.test`, app_user_display_name: name, app_user_role: role, app_user_active: true, app_user_created_at: at('01', '08:00'), app_user_updated_at: at('01', '08:00'), app_user_row_version: 1 }
}

function seedPeople(db: Db): void {
  db.orgs = ['A', 'B', 'C', 'D'].map((key) => ({
    organization_id: `org-${key.toLowerCase()}`, organization_key: `ORG-${key}`, organization_kind: 'TEAM', organization_name: `ORG-${key}`, organization_active: true,
    organization_created_at: at('01', '08:00'), organization_updated_at: at('01', '08:00'), organization_row_version: 1,
  }))
  db.users = [
    user('u-p1', '경영기획 담당자1', ROLE.PLANNING), user('u-p2', '경영기획 담당자2', ROLE.PLANNING),
    ...db.orgs.flatMap((org) => {
      const key = org.organization_key.slice(-1)
      return [user(`u-${key.toLowerCase()}1`, `담당자${key}1`, ROLE.ORG), user(`u-${key.toLowerCase()}2`, `담당자${key}2`, ROLE.ORG)]
    }),
    // 로그인만 한 계정. 경영기획이 역할과 조직을 지정하기 전까지 자료를 보지 못한다(UI-01·UI-02).
    user('u-n1', '신규 사용자1', ROLE.NONE),
  ]
  db.memberships = db.users.filter((u) => u.app_user_role === ROLE.ORG).map((u) => ({
    organization_member_id: `mem-${u.app_user_id}`, organization_id: `org-${u.app_user_id.charAt(2)}`, app_user_id: u.app_user_id,
    organization_member_responsibility: u.app_user_id.endsWith('1') ? RESPONSIBILITY.PRIMARY : RESPONSIBILITY.BACKUP, organization_member_receive_ping: true,
    organization_member_active: true, organization_member_assigned_at: at('01', '08:00'), organization_member_updated_at: at('01', '08:00'), organization_member_row_version: 1,
  }))
}

function seedStructure(db: Db): void {
  db.templates = [
    { template_id: 'tpl-1', template_key: 'ATTACH_1', template_name: '첨부1 매출·OpEx', template_subject_kind: 'TEAM', template_active: true, template_workflow_scope: WORKFLOW_SCOPE.FULL, template_updated_at: at('01', '08:00'), template_row_version: 1 },
    { template_id: 'tpl-2', template_key: 'ATTACH_2', template_name: '첨부2', template_subject_kind: 'COMPANY', template_active: true, template_workflow_scope: WORKFLOW_SCOPE.PARSE_ONLY, template_updated_at: at('01', '08:00'), template_row_version: 1 },
    { template_id: 'tpl-3', template_key: 'ATTACH_3', template_name: '첨부3', template_subject_kind: 'TEAM', template_active: true, template_workflow_scope: WORKFLOW_SCOPE.PARSE_ONLY, template_updated_at: at('01', '08:00'), template_row_version: 1 },
  ]
  db.ledgers = db.orgs.map((org) => ({
    ledger_id: `led-${org.organization_id.slice(-1)}`, organization_id: org.organization_id, template_id: 'tpl-1', ledger_planning_year: 2026, plan_review_event_id: null, current_review_event_id: null,
    ledger_name: `${org.organization_name} · 첨부1 · 2026`, ledger_updated_at: at('01', '08:00'), ledger_row_version: 1,
  }))
  db.policies = [{
    gap_policy_id: 'policy-1', gap_policy_revision_no: 1, gap_policy_rate_threshold: null, gap_policy_amount_threshold: null, gap_policy_threshold_operator: 'OR',
    gap_policy_exception_rules: {}, gap_policy_ping_rules: { remind_after_days: 5, remind_before_due_days: 5 }, app_user_id: 'u-p1', gap_policy_created_at: at('01', '08:00'),
  }]
  db.cycles = [{
    collection_cycle_id: CYCLE_ID, collection_cycle_planning_year: 2026, collection_cycle_collection_month: '2026-11-01', gap_policy_id: 'policy-1', collection_cycle_due_at: null,
    collection_cycle_status: 'OPEN', collection_cycle_closed_at: null, closed_by_app_user_id: null, collection_cycle_updated_at: at('01', '08:00'), collection_cycle_row_version: 1,
  }]
  db.targets = db.ledgers.map((ledger) => ({ cycle_target_id: `target-${ledger.ledger_id}`, collection_cycle_id: CYCLE_ID, ledger_id: ledger.ledger_id, cycle_target_requested_at: at('01', '08:30') }))
}

function upload(db: Db, org: string, day: string, comment: string, sheets: SheetSpec[], cycleTargetId: string | null, issues = [] as typeof A_V3_ISSUES): string {
  const ledgerId = `led-${org}`
  return addVersion(db, { ledgerId, cycleTargetId, uploaderId: `u-${org}1`, comment, createdAt: at(day, '09:00'), fileName: `ORG_${org.toUpperCase()}_회신_예시.xlsx`, sheets, issues, actualThroughMonth: 3 }).version.document_version_id
}

function review(db: Db, versionId: string, action: string, toStatus: string, day: string, comment?: string): S.ReviewEvent {
  return addReviewEvent(db, { versionId, action, toStatus, actorId: 'u-p1', at: at(day, '15:00'), comment })
}

function notify(db: Db, versionId: string, memberId: string, kind: string, day: string, eventId: string | null = null): void {
  db.notifications = [...db.notifications, {
    notification_id: nextId(db, 'noti'), document_version_id: versionId, organization_member_id: memberId, review_event_id: eventId, app_user_id: null, notification_kind: kind,
    notification_status: 'SENT', notification_attempt_count: 1, notification_scheduled_at: at(day, '16:00'), notification_sent_at: at(day, '16:00'), gap_comparison_id: null,
    notification_updated_at: at(day, '16:00'), notification_row_version: 1,
  }]
}

function addReason(db: Db, versionId: string, content: string, addresses: string[]): void {
  const version = db.versions.find((v) => v.document_version_id === versionId)!
  const run = db.parseRuns.find((r) => r.document_version_id === versionId)!
  const firstSheet = db.sheets.find((s) => s.parse_run_id === run.parse_run_id)!
  const rowIds = new Set(db.rows.filter((r) => r.version_sheet_id === firstSheet.version_sheet_id).map((r) => r.data_row_id))
  const cellIds = new Set(db.cells.filter((c) => rowIds.has(c.data_row_id) && addresses.includes(c.cell_value_source_cell)).map((c) => c.cell_value_id))
  const reason: S.Reason = { gap_reason_id: nextId(db, 'reason'), document_version_id: versionId, app_user_id: version.app_user_id, gap_reason_created_at: at('08', '10:00') }
  const revision: S.ReasonRevision = {
    reason_revision_id: nextId(db, 'rr'), gap_reason_id: reason.gap_reason_id, reason_revision_revision_no: 1, reason_revision_reason_kind: REASON_KIND.ORIGINAL, based_on_reason_revision_id: null,
    reason_revision_content: content, app_user_id: version.app_user_id, reason_revision_written_at: at('08', '10:00'), reason_revision_submitted_at: null,
    reason_revision_updated_at: at('08', '10:00'), reason_revision_row_version: 1,
  }
  db.reasons = [...db.reasons, reason]
  db.revisions = [...db.revisions, revision]
  db.links = [...db.links, ...gapsOf(db, version).gaps.filter((g) => cellIds.has(g.current_cell_value_id ?? '')).map((g) => ({ reason_gap_id: nextId(db, 'rg'), reason_revision_id: revision.reason_revision_id, gap_cell_id: g.gap_cell_id }))]
}

function adjustment(db: Db, day: string, amount: string, reason: string): string {
  const set: S.AdjustmentSet = { adjustment_set_id: nextId(db, 'adj'), collection_cycle_id: CYCLE_ID, adjustment_set_revision_no: db.adjustmentSets.length + 1, app_user_id: 'u-p1', adjustment_set_created_at: at(day, '17:00') }
  db.adjustmentSets = [...db.adjustmentSets, set]
  db.adjustmentItems = [...db.adjustmentItems, { adjustment_item_id: nextId(db, 'adji'), adjustment_set_id: set.adjustment_set_id, adjustment_item_period_month: '2026-04', adjustment_item_account_key: null, adjustment_item_amount: amount, adjustment_item_reason: reason }]
  return set.adjustment_set_id
}

function scenario(db: Db, name: string, day: string, adjustmentSetId: string): void {
  const aggregate = aggregateOf(db, CYCLE_ID, undefined, adjustmentSetId)
  const id = nextId(db, 'scn')
  db.scenarios = [...db.scenarios, {
    scenario: { scenario_id: id, collection_cycle_id: CYCLE_ID, template_id: 'tpl-1', adjustment_set_id: adjustmentSetId, scenario_name: name, scenario_validity_status: 'VALID', app_user_id: 'u-p1', scenario_created_at: at(day, '18:00'), scenario_updated_at: at(day, '18:00'), scenario_row_version: 1 },
    versions: aggregate.used_versions.filter((u) => u.review_event).map((u) => ({ scenario_version_id: nextId(db, 'scv'), scenario_id: id, ledger_id: u.ledger.ledger_id, review_event_id: u.review_event!.review_event_id })),
    adjustment: { set: db.adjustmentSets.find((s) => s.adjustment_set_id === adjustmentSetId)!, items: db.adjustmentItems.filter((i) => i.adjustment_set_id === adjustmentSetId) },
    aggregate,
  }]
}

/** 시연 흐름: ORG-A v3은 소명 2건을 쓰다 만 검토 대기, ORG-B는 반려, ORG-C는 이번 회차 승인, ORG-D는 미제출. */
export function createSeed(): Db {
  const db = emptyDb()
  seedPeople(db)
  seedStructure(db)

  for (const [org, sheets] of [['a', opex(A_V1)], ['b', single('200')], ['c', single('300')]] as const) {
    review(db, upload(db, org, '01', '연초 계획 기준선(예시)', sheets, null), REVIEW_ACTION.APPROVE, WORKFLOW.APPROVED, '01')
  }
  const aV2 = upload(db, 'a', '05', '4월 추정 수정', opex(A_V2), 'target-led-a')
  review(db, aV2, REVIEW_ACTION.REJECT, WORKFLOW.REJECTED, '06', '5월 지급수수료 근거 부족(예시)')
  const bV2 = upload(db, 'b', '06', '4월 추정 하향', single('200', '185'), 'target-led-b')

  // S1(11-07 저장): A v1 · B v1 · C v1 → 600, Contingency -20 → 580
  scenario(db, 'S1 11-07 시점(예시)', '07', adjustment(db, '07', '-20', '(이력) 이전 값'))

  const bRejected = review(db, bV2, REVIEW_ACTION.REJECT, WORKFLOW.REJECTED, '07', '4월 외주용역비 근거 보완 후 재제출(예시)')
  notify(db, bV2, 'mem-u-b1', 'REJECTED', '07', bRejected.review_event_id)
  review(db, upload(db, 'c', '07', '4월 추정 상향', single('300', '340'), 'target-led-c'), REVIEW_ACTION.APPROVE, WORKFLOW.APPROVED, '08')
  const aV3 = upload(db, 'a', '08', '반려 사유 반영', opex(A_V3, { B5: '메모 글' }), 'target-led-a', A_V3_ISSUES)
  addReason(db, aV3, '외주 일정 앞당김(예시)', ['E1'])
  addReason(db, aV3, '수수료율 변경(예시)', ['F2'])
  notify(db, aV3, 'mem-u-a1', 'PING', '08')

  // S2(11-08 저장): A v1 · B v1 · C v2 → 640, Contingency -25 → 615
  scenario(db, 'S2 11-08 시점(예시)', '08', adjustment(db, '08', '-25', '(예시) 전사 유보'))

  seedAgentProposals(db, aV3, CYCLE_ID, at)
  seedAgentMessages(db, aV3, CYCLE_ID, at)

  const measured = ([['recognition_rate', 480, 500], ['read_accuracy', 495, 500], ['unit_conversion_accuracy', 100, 100]] as const).map(([metric_name, numerator, denominator]): S.Metric => ({
    dataset_id: '합성 세트 S1', mlflow_run_id: null, metric_name, template_id: 'tpl-1', document_version_id: aV3,
    numerator, denominator, ratio: String(numerator / denominator), measured_at: at('10', '11:00'), status: 'measured', note: null,
  }))
  // 음수 변환은 이 세트에 사례가 없어 비율이 없다. 상태와 설명으로 구분해 보인다.
  db.metrics = [...measured, { dataset_id: '합성 세트 S1', mlflow_run_id: null, metric_name: 'negative_conversion_accuracy', template_id: 'tpl-1', document_version_id: aV3, numerator: 0, denominator: 0, ratio: null, measured_at: at('10', '11:00'), status: 'no_case', note: '이 세트에는 음수 표기 칸이 없습니다.' }]
  db.auditEvents = [{ audit_event_id: 'audit-1', app_user_id: 'u-p1', audit_event_action: 'USER_ASSIGNMENT_UPDATED', audit_event_target_type: 'APP_USER', audit_event_target_key: 'u-b1', audit_event_redacted_detail: null, audit_event_occurred_at: at('07', '10:00') }]
  return db
}
