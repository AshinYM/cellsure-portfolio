// fetch 자리에 끼우는 목 서버. OpenAPI 경로·봉투·오류 코드를 따른다. 파일을 실제로 읽거나 만들지는 않는다.
import { GAP_KIND, REASON_KIND, RESPONSIBILITY, REVIEW_ACTION, ROLE, WORKFLOW, WORKFLOW_SCOPE } from '../../domain/codes'
import { exceedingGaps, isResubmittable, REVIEW_STAGE, reviewStage, revocationBlock } from '../../domain/reviewStage'
import { API_BASE } from '../client'
import type * as S from '../schema'
import { addReviewEvent, addVersion, applySample, nextId, specsOf, type Db, type MockNotification } from './db'
import { aggregateDifferences, aggregateOf, dec, gapsOf, reasonView } from './engine'
import { agentRoutes } from './agent'
import { checkMonthlyUpload, requireCycleWritable } from './cycleGuards'
import { agentThreadRoutes } from './agentThreads'
import { inboxRoutes } from './inbox'
import { primaryReplacementRoutes } from './primaryReplacement'
import { fail, isPlanning, MockError, myOrgIds, now, requirePlanning, type Ctx, type Route } from './context'
import { planningYearRoutes } from './planningYears'
import { createSeed } from './seed'
import { MOCK_DB_KEY, MOCK_USER_KEY } from './shared'

const SUBSIDIARY_SAMPLE = { month: '2026-04-01', account: '외주용역비', amount: 120 } // 0.2 기준표: 자회사(첨부2) 120

function visibleLedgers({ db, me }: Ctx): S.Ledger[] {
  if (isPlanning(me)) return db.ledgers
  const orgs = myOrgIds(db, me)
  return db.ledgers.filter((l) => orgs.has(l.organization_id))
}

function ledgerOf(ctx: Ctx, ledgerId: string | null): S.Ledger {
  const ledger = ctx.db.ledgers.find((l) => l.ledger_id === ledgerId) ?? fail(404, 'NOT_FOUND', '원장을 찾을 수 없습니다.')
  if (!visibleLedgers(ctx).includes(ledger)) fail(403, 'FORBIDDEN', '다른 조직의 원장입니다.')
  return ledger
}

function versionOf(ctx: Ctx, versionId: string | null): S.Version {
  const version = ctx.db.versions.find((v) => v.document_version_id === versionId) ?? fail(404, 'NOT_FOUND', '버전을 찾을 수 없습니다.')
  ledgerOf(ctx, version.ledger_id)
  return version
}

function identity(db: Db, user: S.User): S.Identity {
  const memberships = db.memberships.filter((m) => m.app_user_id === user.app_user_id)
  const organizations = db.orgs.filter((o) => memberships.some((m) => m.organization_member_active && m.organization_id === o.organization_id))
  return { user, memberships, organizations }
}

function runOf(db: Db, versionId: string): S.ParseRun {
  return db.parseRuns.find((r) => r.document_version_id === versionId)!
}

function lineage(db: Db, ledger: S.Ledger): S.Lineage {
  const versions = db.versions.filter((v) => v.ledger_id === ledger.ledger_id)
  const ids = new Set(versions.map((v) => v.document_version_id))
  return { ledger, versions, review_events: db.reviewEvents.filter((e) => ids.has(e.document_version_id)), files: db.files.filter((f) => versions.some((v) => v.file_asset_id === f.file_asset_id)) }
}

function reviewResult(db: Db, event: S.ReviewEvent): S.ReviewResult {
  const version = db.versions.find((v) => v.document_version_id === event.document_version_id)!
  return { event, version, ledger: db.ledgers.find((l) => l.ledger_id === version.ledger_id)! }
}

/** 판단 공통 검사: 경영기획, 올린 사람 아님(P M3-10), 기대 상태·검토 큐, 낙관적 잠금. */
function checkDecision(ctx: Ctx, expectedStatus: string, blockSelf: boolean): S.Version {
  requirePlanning(ctx)
  const version = versionOf(ctx, ctx.params[0])
  if (blockSelf && version.app_user_id === ctx.me.app_user_id) fail(403, 'SELF_REVIEW_FORBIDDEN', '올린 사람은 승인·반려할 수 없습니다. 다른 경영기획 담당자가 처리합니다.')
  if (version.document_version_workflow_status !== expectedStatus) fail(409, 'CONFLICT', '버전 상태가 바뀌었습니다. 새로 고친 뒤 다시 확인하세요.')
  if (ctx.json.document_version_row_version !== version.document_version_row_version) fail(409, 'CONFLICT', '다른 사람이 먼저 처리했습니다. 새로 고친 뒤 다시 확인하세요.')
  if (expectedStatus === WORKFLOW.PENDING && reviewStage(version, ctx.db.reviewEvents, gapsOf(ctx.db, version).gaps) !== REVIEW_STAGE.IN_QUEUE) {
    fail(409, 'CONFLICT', '검토 큐에 있는 버전만 승인·반려할 수 있습니다.')
  }
  return version
}

function notifyMembers(db: Db, version: S.Version, kind: string, eventId: string | null, senderId: string | null): S.Notification[] {
  const ledger = db.ledgers.find((l) => l.ledger_id === version.ledger_id)!
  const created = db.memberships.filter((m) => m.organization_id === ledger.organization_id && m.organization_member_active && m.organization_member_receive_ping).map((member): S.Notification => ({
    notification_id: nextId(db, 'noti'), document_version_id: version.document_version_id, organization_member_id: member.organization_member_id, review_event_id: eventId, app_user_id: senderId,
    notification_kind: kind, notification_status: 'SENT', notification_attempt_count: 1, notification_scheduled_at: now(), notification_sent_at: now(), gap_comparison_id: null,
    notification_updated_at: now(), notification_row_version: 1,
  }))
  db.notifications = [...db.notifications, ...created]
  return created
}

function latestVersion(db: Db, ledgerId: string): S.Version | undefined {
  return db.versions.filter((v) => v.ledger_id === ledgerId).at(-1)
}

/** 회차 제출 대상에 연결된 가장 최신 버전. BE는 원장의 최신이 아니라 cycle_target_id로 이어진 버전만 회차 화면에 쓴다. */
function latestVersionOfTarget(db: Db, target: S.CycleTarget): S.Version | undefined {
  return db.versions.filter((v) => v.cycle_target_id === target.cycle_target_id).at(-1)
}

function cyclePolicy(db: Db, cycleId: string | null): { cycle: S.Cycle; policy: S.GapPolicy } {
  const cycle = db.cycles.find((c) => c.collection_cycle_id === cycleId) ?? fail(404, 'NOT_FOUND', '회차를 찾을 수 없습니다.')
  return { cycle, policy: db.policies.find((p) => p.gap_policy_id === cycle.gap_policy_id)! }
}

function pingSettings(db: Db, cycleId: string | null): S.PingSettings {
  return { memberships: db.memberships, policy: cyclePolicy(db, cycleId).policy, audit_events: db.auditEvents }
}

function audit(db: Db, me: S.User, action: string, target: string, targetType = 'SETTINGS'): void {
  db.auditEvents = [{ audit_event_id: nextId(db, 'audit'), app_user_id: me.app_user_id, audit_event_action: action, audit_event_target_type: targetType, audit_event_target_key: target, audit_event_redacted_detail: null, audit_event_occurred_at: now() }, ...db.auditEvents]
}

function upload(ctx: Ctx): S.UploadResult {
  const { db, form, me } = ctx
  const file = form?.get('file')
  if (!(file instanceof File)) return fail(400, 'INVALID_REQUEST', '파일을 고르세요.')
  if (file.size === 0) fail(400, 'INVALID_REQUEST', '업로드할 파일이 비어 있습니다.')
  if (!/\.xlsx$/i.test(file.name)) fail(422, 'UNREADABLE_FILE', '파일을 읽을 수 없습니다. .xlsx 파일만 받습니다.')
  const ledger = ledgerOf(ctx, String(form?.get('ledger_id') ?? ''))
  if (form?.get('template_id') !== ledger.template_id) fail(400, 'INVALID_REQUEST', '선택한 양식이 원장의 양식과 다릅니다.')
  const cycleTargetId = String(form?.get('cycle_target_id') ?? '') || null
  if (cycleTargetId) {
    const target = db.targets.find((item) => item.cycle_target_id === cycleTargetId)
    if (target?.ledger_id !== ledger.ledger_id) fail(400, 'INVALID_REQUEST', '회차 제출 대상이 선택한 원장의 것이 아닙니다.')
    const cycle = db.cycles.find((item) => item.collection_cycle_id === target?.collection_cycle_id)
    if (cycle?.collection_cycle_planning_year !== ledger.ledger_planning_year) fail(400, 'INVALID_REQUEST', '회차 제출 대상의 회차 연도가 원장의 계획 연도와 다릅니다.')
  }
  if (db.templates.find((template) => template.template_id === ledger.template_id)?.template_workflow_scope === WORKFLOW_SCOPE.FULL) {
    if (ledger.plan_review_event_id != null && !cycleTargetId) fail(400, 'INVALID_REQUEST', '월별 회신은 회차 제출 대상을 지정해 올립니다.')
    if (ledger.plan_review_event_id == null && cycleTargetId) fail(400, 'INVALID_REQUEST', '계획 기준선이 승인되기 전에는 월별 회신을 받지 않습니다.')
  }
  const month = checkMonthlyUpload(db, ledger, cycleTargetId, file, form!)
  const previous = latestVersion(db, ledger.ledger_id)
  const base = applySample(specsOf(db, (previous ?? db.versions[0]).document_version_id), file.name)
  const created = addVersion(db, {
    ledgerId: ledger.ledger_id, cycleTargetId, uploaderId: me.app_user_id, comment: String(form?.get('document_version_upload_comment') ?? ''), createdAt: now(), fileName: file.name,
    sheets: base.sheets, issues: base.issues, actualThroughMonth: month != null && month >= 1 && month <= 12 ? month : null,
  })
  return { version: created.version, parse_run: created.parseRun }
}

const STALE = '다른 사람이 먼저 바꿨습니다. 새로 고친 뒤 다시 시도하세요.'

const MIN_ACTIVE_PLANNERS = 2

/** 최소 인원 규칙(API-AUTH-05): 활성 경영기획 2명 이상, 변경 대상 조직의 활성 책임 정 1명 이상. 부는 필수가 아니다(12/1 PM 결정). */
function activePrimaryOrganizations(users: S.User[], memberships: S.Membership[]): Set<string> {
  const orgMemberIds = new Set(users.filter((u) => u.app_user_active && u.app_user_role === ROLE.ORG).map((u) => u.app_user_id))
  return new Set(memberships.filter((m) => m.organization_member_active && m.organization_member_responsibility === RESPONSIBILITY.PRIMARY && orgMemberIds.has(m.app_user_id)).map((m) => m.organization_id))
}

function checkMinimumStaffing(db: Db, nextUsers: S.User[], nextMemberships: S.Membership[]): void {
  const activePlanners = nextUsers.filter((u) => u.app_user_active && u.app_user_role === ROLE.PLANNING).length
  if (activePlanners < MIN_ACTIVE_PLANNERS) fail(409, 'CONFLICT', `활성 경영기획 담당자는 최소 ${MIN_ACTIVE_PLANNERS}명 이상이어야 합니다.`)
  const after = activePrimaryOrganizations(nextUsers, nextMemberships)
  for (const orgId of activePrimaryOrganizations(db.users, db.memberships)) {
    if (!after.has(orgId)) {
      const orgName = db.orgs.find((o) => o.organization_id === orgId)?.organization_name ?? orgId
      fail(409, 'CONFLICT', `${orgName}의 활성 책임 정은 최소 1명 이상이어야 합니다.`)
    }
  }
}

/** 역할·담당 조직·책임 정·부 지정(API-AUTH-05). 입력에 없는 조직 배정은 그대로 둔다(암묵 삭제 금지). */
function assignUser(ctx: Ctx): S.Identity {
  requirePlanning(ctx)
  const { db, json } = ctx
  const user = db.users.find((u) => u.app_user_id === ctx.params[0]) ?? fail(404, 'NOT_FOUND', '사용자를 찾을 수 없습니다.')
  if (json.app_user_row_version !== user.app_user_row_version) fail(409, 'CONFLICT', STALE)
  const role = String(json.app_user_role ?? '')
  const inputs = (Array.isArray(json.memberships) ? json.memberships : []) as S.RoleAssignment[]
  const responsibilities: string[] = Object.values(RESPONSIBILITY)
  const valid = (input: S.RoleAssignment) => db.orgs.some((o) => o.organization_id === input.organization_id) && responsibilities.includes(input.organization_member_responsibility)
  if ((role !== ROLE.ORG && role !== ROLE.PLANNING) || !inputs.every(valid)) fail(400, 'INVALID_REQUEST', '역할과 담당 조직을 다시 확인하세요.')
  const inputFor = (member: S.Membership) => (member.app_user_id === user.app_user_id ? inputs.find((i) => i.organization_id === member.organization_id) : undefined)
  const assigned = db.memberships.filter((m) => inputFor(m))
  if (assigned.some((m) => (inputFor(m)!.organization_member_row_version ?? m.organization_member_row_version) !== m.organization_member_row_version)) fail(409, 'CONFLICT', STALE)

  const at = now()
  const nextUsers = db.users.map((u) => (u.app_user_id === user.app_user_id ? { ...u, app_user_role: role, app_user_updated_at: at, app_user_row_version: u.app_user_row_version + 1 } : u))
  const updated = db.memberships.map((m) => {
    const input = inputFor(m)
    return input ? { ...m, organization_member_responsibility: input.organization_member_responsibility, organization_member_active: input.organization_member_active, organization_member_updated_at: at, organization_member_row_version: m.organization_member_row_version + 1 } : m
  })
  const added = inputs.filter((i) => !assigned.some((m) => m.organization_id === i.organization_id)).map((input): S.Membership => ({
    organization_member_id: nextId(db, 'mem'), organization_id: input.organization_id, app_user_id: user.app_user_id, organization_member_responsibility: input.organization_member_responsibility,
    organization_member_receive_ping: true, organization_member_active: input.organization_member_active, organization_member_assigned_at: at, organization_member_updated_at: at, organization_member_row_version: 1,
  }))
  const nextMemberships = [...updated, ...added]
  checkMinimumStaffing(db, nextUsers, nextMemberships)
  db.users = nextUsers
  db.memberships = nextMemberships
  audit(db, ctx.me, 'USER_ASSIGNMENT_UPDATED', user.app_user_id, 'APP_USER')
  return identity(db, db.users.find((u) => u.app_user_id === user.app_user_id)!)
}

/** 역할 미지정 사용자 삭제(API-AUTH-07). */
function deleteUser(ctx: Ctx): { app_user_id: string } {
  requirePlanning(ctx)
  const { db, me, params: [userId] } = ctx
  const user = db.users.find((u) => u.app_user_id === userId) ?? fail(404, 'NOT_FOUND', '사용자를 찾을 수 없습니다.')
  if (user.app_user_role !== ROLE.NONE) fail(409, 'CONFLICT', '역할이 지정된 사용자는 삭제할 수 없습니다. 역할을 바꾸세요.')

  // shortcut: 목 DB의 최상위 행만 검사한다. 중첩 참조를 시험할 때 해당 행의 검사도 추가한다.
  const userKeys = ['app_user_id', 'created_by_app_user_id', 'confirmed_by_app_user_id']
  const referenced = Object.entries(db).some(([name, rows]) =>
    name !== 'users' && Array.isArray(rows) && rows.some((row) => userKeys.some((key) => row[key] === userId)),
  )
  if (referenced) fail(409, 'CONFLICT', '다른 기록이 이 사용자를 참조해 삭제할 수 없습니다.')

  db.users = db.users.filter((u) => u.app_user_id !== userId)
  audit(db, me, '사용자 삭제', userId, 'APP_USER')
  return { app_user_id: userId }
}

function compare({ db, query, ...rest }: Ctx): S.Difference[] {
  const ctx = { db, query, ...rest }
  const [left, right] = ['left_document_version_id', 'right_document_version_id'].map((name) => versionOf(ctx, query.get(name)))
  const keyed = (version: S.Version) => {
    const run = runOf(db, version.document_version_id)
    const rows = new Map(db.rows.filter((r) => r.parse_run_id === run.parse_run_id).map((r) => [r.data_row_id, r]))
    return new Map(db.cells.filter((c) => rows.has(c.data_row_id)).map((c) => [`${rows.get(c.data_row_id)!.data_row_business_key}|${c.cell_value_period_start}|${c.cell_value_value_type}`, c]))
  }
  const [a, b] = [keyed(left), keyed(right)]
  return [...new Set([...a.keys(), ...b.keys()])].flatMap((key) => {
    const [left_cell, right_cell] = [a.get(key) ?? null, b.get(key) ?? null]
    if (left_cell?.cell_value_raw_value === right_cell?.cell_value_raw_value) return []
    const numeric = left_cell?.cell_value_normalized_value != null && right_cell?.cell_value_normalized_value != null
    return [{ left_cell, right_cell, delta: numeric ? dec(Number(right_cell!.cell_value_normalized_value) - Number(left_cell!.cell_value_normalized_value)) : null }]
  })
}

/** 조직 소명을 쓰고 고치고 검토를 요청할 수 있는 버전: 소명 전 또는 제출 대상의 최신 반려본(BE ReasonService·ReviewRequestService). */
function writableGaps(db: Db, version: S.Version, message: string): S.GapCell[] {
  const { gaps } = gapsOf(db, version)
  const siblings = db.versions.filter((v) => v.ledger_id === version.ledger_id)
  if (reviewStage(version, db.reviewEvents, gaps) !== REVIEW_STAGE.REASON_PENDING && !isResubmittable(version, siblings, gaps)) fail(409, 'CONFLICT', message)
  return gaps
}

const WRITE_CONFLICT = '소명 전이거나 제출 대상의 최신 반려본에서만 소명을 쓰고 고칠 수 있습니다. 검토 요청 뒤에는 고칠 수 없습니다.'

/** 연결 셀 검사: 이 버전의 기준 초과 갭만, 한 셀은 소명 하나의 최신 개정에만(D-17). 고치는 소명(excludeReasonId) 자신의 연결은 빼고 본다. */
function linkableGapIds({ db, json }: Ctx, version: S.Version, gaps: S.GapCell[], excludeReasonId?: string): { content: string; gapIds: string[] } {
  const content = String(json.reason_revision_content ?? '').trim()
  const gapIds = Array.isArray(json.gap_cell_ids) ? json.gap_cell_ids.map(String) : []
  const known = new Set(exceedingGaps(gaps).map((g) => g.gap_cell_id))
  if (!content || gapIds.length === 0 || gapIds.some((id) => !known.has(id))) fail(400, 'INVALID_REQUEST', '갭 셀을 고르고 소명을 적으세요.')
  const taken = new Set(db.reasons.filter((r) => r.document_version_id === version.document_version_id && r.gap_reason_id !== excludeReasonId).flatMap((r) => reasonView(db, r).links.map((l) => l.gap_cell_id)))
  if (gapIds.some((id) => taken.has(id))) fail(409, 'DECISION_REQUIRED', '다른 소명에 연결된 셀입니다. 그 소명에서 먼저 빼세요(D-17).')
  return { content, gapIds }
}

function addOriginalRevision(db: Db, me: S.User, reasonId: string, content: string, gapIds: string[]): void {
  const revisionNo = db.revisions.filter((r) => r.gap_reason_id === reasonId).length + 1
  const revision: S.ReasonRevision = {
    reason_revision_id: nextId(db, 'rr'), gap_reason_id: reasonId, reason_revision_revision_no: revisionNo, reason_revision_reason_kind: REASON_KIND.ORIGINAL, based_on_reason_revision_id: null,
    reason_revision_content: content, app_user_id: me.app_user_id, reason_revision_written_at: now(), reason_revision_submitted_at: null, reason_revision_updated_at: now(), reason_revision_row_version: 1,
  }
  db.revisions = [...db.revisions, revision]
  db.links = [...db.links, ...gapIds.map((gap_cell_id) => ({ reason_gap_id: nextId(db, 'rg'), reason_revision_id: revision.reason_revision_id, gap_cell_id }))]
}

function saveReason(ctx: Ctx): S.ReasonView {
  const { db, me } = ctx
  const version = versionOf(ctx, ctx.params[0])
  if (me.app_user_role !== ROLE.ORG) fail(403, 'FORBIDDEN', '소명은 조직 담당자가 씁니다.')
  const { content, gapIds } = linkableGapIds(ctx, version, writableGaps(db, version, WRITE_CONFLICT))
  const reason: S.Reason = { gap_reason_id: nextId(db, 'reason'), document_version_id: version.document_version_id, app_user_id: me.app_user_id, gap_reason_created_at: now() }
  db.reasons = [...db.reasons, reason]
  addOriginalRevision(db, me, reason.gap_reason_id, content, gapIds)
  return reasonView(db, reason)
}

/** API-RS-03. 원문을 덮어쓰지 않고 새 개정과 새 셀 묶음을 더한다. */
function reviseReason(ctx: Ctx): S.ReasonView {
  const { db, me } = ctx
  const reason = db.reasons.find((r) => r.gap_reason_id === ctx.params[0]) ?? fail(404, 'NOT_FOUND', '소명을 찾을 수 없습니다.')
  const version = versionOf(ctx, reason.document_version_id)
  if (me.app_user_role !== ROLE.ORG) fail(403, 'FORBIDDEN', '소명은 조직 담당자가 고칩니다.')
  const { content, gapIds } = linkableGapIds(ctx, version, writableGaps(db, version, WRITE_CONFLICT), reason.gap_reason_id)
  addOriginalRevision(db, me, reason.gap_reason_id, content, gapIds)
  return reasonView(db, reason)
}

function savePlanningRevision(ctx: Ctx): S.ReasonView {
  requirePlanning(ctx)
  const { db, me, json } = ctx
  const reason = db.reasons.find((r) => r.gap_reason_id === ctx.params[0]) ?? fail(404, 'NOT_FOUND', '소명을 찾을 수 없습니다.')
  const version = versionOf(ctx, reason.document_version_id)
  if (reviewStage(version, db.reviewEvents, gapsOf(db, version).gaps) !== REVIEW_STAGE.IN_QUEUE) fail(409, 'CONFLICT', '검토 요청을 받은 버전에만 소명 정리본을 쓸 수 있습니다.')
  const content = String(json.reason_revision_content ?? '').trim()
  if (!content) fail(400, 'INVALID_REQUEST', '소명 정리본을 적으세요.')
  const revisionNo = db.revisions.filter((r) => r.gap_reason_id === reason.gap_reason_id).length + 1
  db.revisions = [...db.revisions, {
    reason_revision_id: nextId(db, 'rr'), gap_reason_id: reason.gap_reason_id, reason_revision_revision_no: revisionNo, reason_revision_reason_kind: REASON_KIND.PLANNING,
    based_on_reason_revision_id: String(json.based_on_reason_revision_id), reason_revision_content: content, app_user_id: me.app_user_id, reason_revision_written_at: now(),
    reason_revision_submitted_at: null, reason_revision_updated_at: now(), reason_revision_row_version: 1,
  }]
  return reasonView(db, reason)
}

function requestReview(ctx: Ctx): S.ReviewResult {
  const { db, me, json } = ctx
  const version = versionOf(ctx, ctx.params[0])
  if (me.app_user_role !== ROLE.ORG) fail(403, 'FORBIDDEN', '검토는 조직 담당자가 요청합니다.')
  const gaps = writableGaps(db, version, '소명 전이거나 제출 대상의 최신 반려본에서만 검토를 요청할 수 있습니다.')
  if (json.document_version_row_version !== version.document_version_row_version) fail(409, 'CONFLICT', STALE)

  const requestedIds = new Set(Array.isArray(json.reason_revision_ids) ? json.reason_revision_ids : [])
  const reasonIds = new Set(db.reasons.filter((r) => r.document_version_id === version.document_version_id).map((r) => r.gap_reason_id))
  const originals = db.revisions.filter((r) => r.reason_revision_reason_kind === REASON_KIND.ORIGINAL && reasonIds.has(r.gap_reason_id))
  const latestIds = new Set(originals.filter((r) => !originals.some((o) => o.gap_reason_id === r.gap_reason_id && o.reason_revision_revision_no > r.reason_revision_revision_no)).map((r) => r.reason_revision_id))
  if (originals.some((r) => requestedIds.has(r.reason_revision_id) && !latestIds.has(r.reason_revision_id))) fail(409, 'CONFLICT', '더 새 원문 개정이 있습니다. 최신 소명을 다시 불러와 주세요.')
  const submittedIds = new Set([...latestIds].filter((id) => requestedIds.has(id)))
  const linked = new Set(db.links.filter((link) => submittedIds.has(link.reason_revision_id)).map((link) => link.gap_cell_id))
  const missing = exceedingGaps(gaps).filter((gap) => !linked.has(gap.gap_cell_id))
  if (missing.length > 0) {
    fail(409, 'REASON_INCOMPLETE', `기준 초과 갭 ${missing.length}건의 소명이 누락되었습니다.`, missing.map(({ gap_cell_id }) => ({ gap_cell_id })))
  }

  const at = now()
  // 재요청에 다시 실은 미수정 개정은 처음 제출 시각을 유지한다.
  db.revisions = db.revisions.map((r) => (submittedIds.has(r.reason_revision_id) && r.reason_revision_submitted_at == null ? { ...r, reason_revision_submitted_at: at } : r))
  const event = addReviewEvent(db, { versionId: version.document_version_id, action: REVIEW_ACTION.SUBMIT, toStatus: WORKFLOW.PENDING, actorId: me.app_user_id, at })
  notifyPlanners(db, version, event.review_event_id, me.app_user_id)
  return reviewResult(db, event)
}

/** BE NotificationService.requestReviewRequested(12/4): 검토 요청이 오면 활성 경영기획 전원에게 직접 알린다 */
function notifyPlanners(db: Db, version: S.Version, eventId: string, senderId: string) {
  const created = db.users.filter((u) => u.app_user_role === ROLE.PLANNING && u.app_user_active).map((planner): MockNotification => ({
    notification_id: nextId(db, 'noti'), document_version_id: version.document_version_id, organization_member_id: null, review_event_id: eventId, app_user_id: senderId,
    notification_kind: 'REVIEW_REQUESTED', notification_status: 'SENT', notification_attempt_count: 1, notification_scheduled_at: now(), notification_sent_at: now(), gap_comparison_id: null,
    notification_updated_at: now(), notification_row_version: 1, recipient_app_user_id: planner.app_user_id, agent_proposal_id: null,
  }))
  db.notifications = [...db.notifications, ...created]
}

function reject(ctx: Ctx): S.ReviewResult {
  const version = checkDecision(ctx, WORKFLOW.PENDING, true)
  const comment = String(ctx.json.review_event_review_comment ?? '').trim()
  if (!comment) fail(400, 'INVALID_REQUEST', '반려 사유를 적으세요.')
  const event = addReviewEvent(ctx.db, { versionId: version.document_version_id, action: REVIEW_ACTION.REJECT, toStatus: WORKFLOW.REJECTED, actorId: ctx.me.app_user_id, at: now(), comment })
  notifyMembers(ctx.db, version, 'REJECTED', event.review_event_id, ctx.me.app_user_id)
  return reviewResult(ctx.db, event)
}

function revoke(ctx: Ctx): S.ReviewResult {
  const version = checkDecision(ctx, WORKFLOW.APPROVED, false)
  const target = ctx.db.reviewEvents.find((e) => e.review_event_id === ctx.json.revoked_review_event_id && e.document_version_id === version.document_version_id && e.review_event_action === REVIEW_ACTION.APPROVE)
    ?? fail(400, 'INVALID_REQUEST', '철회할 승인 기록을 찾을 수 없습니다.')
  if (ctx.db.reviewEvents.some((event) => event.revoked_review_event_id === target.review_event_id)) fail(409, 'CONFLICT', '이미 철회된 승인입니다.')
  const blocked = revocationBlock(version, target.review_event_id, { ledger: ledgerOf(ctx, version.ledger_id), versions: ctx.db.versions }, ctx.me.app_user_id)
  if (blocked) fail(409, 'DECISION_REQUIRED', blocked)
  const cycleTarget = ctx.db.targets.find((t) => t.cycle_target_id === version.cycle_target_id)
  ctx.db.cycles = ctx.db.cycles.map((c) => c.collection_cycle_id === cycleTarget?.collection_cycle_id && c.collection_cycle_status === 'CLOSED'
    ? { ...c, collection_cycle_status: 'OPEN', collection_cycle_closed_at: null, closed_by_app_user_id: null, collection_cycle_row_version: c.collection_cycle_row_version + 1, collection_cycle_updated_at: now() } : c)
  return reviewResult(ctx.db, addReviewEvent(ctx.db, { versionId: version.document_version_id, action: REVIEW_ACTION.REVOKE, toStatus: target.review_event_from_status || WORKFLOW.PENDING, actorId: ctx.me.app_user_id, at: now(), revokedEventId: target.review_event_id }))
}

function savePolicy(ctx: Ctx): S.GapPolicy {
  requirePlanning(ctx)
  const { db, me, json, query } = ctx
  const { policy } = cyclePolicy(db, query.get('collection_cycle_id'))
  const threshold = (value: unknown) => (value == null || value === '' ? null : String(value))
  const [rate, amount] = [threshold(json.gap_policy_rate_threshold), threshold(json.gap_policy_amount_threshold)]
  if ([rate, amount].some((v) => v != null && !(Number(v) >= 0))) fail(400, 'INVALID_REQUEST', '기준값은 0 이상의 숫자로 적으세요.')
  if (rate == null && amount == null) fail(400, 'INVALID_REQUEST', '증감률과 금액 기준 가운데 하나는 적으세요.')
  const planned: S.GapPolicy = { ...policy, gap_policy_id: nextId(db, 'policy'), gap_policy_revision_no: db.policies.length + 1, gap_policy_rate_threshold: rate, gap_policy_amount_threshold: amount, gap_policy_threshold_operator: String(json.gap_policy_threshold_operator ?? policy.gap_policy_threshold_operator), app_user_id: me.app_user_id, gap_policy_created_at: now() }
  db.policies = [...db.policies, planned]
  db.plannedPolicyId = planned.gap_policy_id
  audit(db, me, 'GAP_POLICY_REVISED', planned.gap_policy_id, 'GAP_POLICY')
  return planned
}

function savePingSettings(ctx: Ctx): S.PingSettings {
  requirePlanning(ctx)
  const { db, me, json, query } = ctx
  const cycleId = query.get('collection_cycle_id')
  const { policy } = cyclePolicy(db, cycleId)
  const recipients = (Array.isArray(json.recipients) ? json.recipients : []) as S.RecipientInput[]
  for (const recipient of recipients) {
    const member = db.memberships.find((m) => m.organization_member_id === recipient.organization_member_id)
    if (!member || member.organization_member_row_version !== recipient.organization_member_row_version) fail(409, 'CONFLICT', '다른 사람이 먼저 바꿨습니다. 새로 고친 뒤 다시 시도하세요.')
  }
  db.memberships = db.memberships.map((m) => {
    const input = recipients.find((r) => r.organization_member_id === m.organization_member_id)
    return input && input.organization_member_receive_ping !== m.organization_member_receive_ping
      ? { ...m, organization_member_receive_ping: input.organization_member_receive_ping, organization_member_row_version: m.organization_member_row_version + 1, organization_member_updated_at: now() }
      : m
  })
  // BE처럼 리마인드 규칙은 새 정책 개정(다음 회차)으로 남기고 회차에 연결된 현재 정책은 바꾸지 않는다. 응답 policy는 새 개정이다.
  const base = db.policies.find((p) => p.gap_policy_id === db.plannedPolicyId) ?? policy
  const revised: S.GapPolicy = { ...base, gap_policy_id: nextId(db, 'policy'), gap_policy_revision_no: db.policies.length + 1, gap_policy_ping_rules: (json.gap_policy_ping_rules ?? {}) as Record<string, unknown>, app_user_id: me.app_user_id, gap_policy_created_at: now() }
  db.policies = [...db.policies, revised]
  db.plannedPolicyId = revised.gap_policy_id
  audit(db, me, 'PING_SETTINGS_UPDATED', String(cycleId), 'COLLECTION_CYCLE')
  return { ...pingSettings(db, cycleId), policy: revised }
}

function saveAdjustments(ctx: Ctx): S.Adjustment {
  requirePlanning(ctx)
  const { db, me, json } = ctx
  const cycleId = ctx.params[0]
  cyclePolicy(db, cycleId)
  const items = (Array.isArray(json.items) ? json.items : []) as S.AdjustmentItemInput[]
  const valid = (item: S.AdjustmentItemInput) => /^\d{4}-(0[1-9]|1[0-2])$/.test(item.adjustment_item_period_month) && /^-?\d+(\.\d+)?$/.test(item.adjustment_item_amount) && item.adjustment_item_reason.trim() !== ''
  if (items.length === 0 || !items.every(valid)) fail(400, 'INVALID_REQUEST', '월, 금액, 근거를 모두 적으세요.')
  const previous = db.adjustmentSets.filter((s) => s.collection_cycle_id === cycleId).at(-1)
  const set: S.AdjustmentSet = { adjustment_set_id: nextId(db, 'adj'), collection_cycle_id: cycleId, adjustment_set_revision_no: (previous?.adjustment_set_revision_no ?? 0) + 1, app_user_id: me.app_user_id, adjustment_set_created_at: now() }
  const months = new Set(items.map((i) => i.adjustment_item_period_month))
  // 같은 달을 다시 넣으면 그 달의 값을 바꾼다. 다른 달은 이전 개정 값을 이어 간다.
  const carried = db.adjustmentItems.filter((i) => i.adjustment_set_id === previous?.adjustment_set_id && !months.has(i.adjustment_item_period_month))
  const created = [...carried, ...items].map((item): S.AdjustmentItem => ({ adjustment_item_id: nextId(db, 'adji'), adjustment_set_id: set.adjustment_set_id, adjustment_item_period_month: item.adjustment_item_period_month, adjustment_item_account_key: null, adjustment_item_amount: item.adjustment_item_amount, adjustment_item_reason: item.adjustment_item_reason }))
  db.adjustmentSets = [...db.adjustmentSets, set]
  db.adjustmentItems = [...db.adjustmentItems, ...created]
  return { set, items: created }
}

function saveScenario(ctx: Ctx): S.ScenarioView {
  requirePlanning(ctx)
  const { db, me, json } = ctx
  const name = String(json.scenario_name ?? '').trim()
  const cycleId = String(json.collection_cycle_id ?? '')
  if (!name) fail(400, 'INVALID_REQUEST', '시나리오 이름을 적으세요.')
  if (db.scenarios.some((s) => s.scenario.scenario_name === name)) fail(409, 'CONFLICT', '같은 이름이 있습니다.')
  const aggregate = aggregateOf(db, cycleId)
  const id = nextId(db, 'scn')
  const setId = aggregate.adjustment_set?.adjustment_set_id ?? null
  const view = {
    scenario: { scenario_id: id, collection_cycle_id: cycleId, template_id: String(json.template_id ?? ''), adjustment_set_id: setId, scenario_name: name, scenario_validity_status: 'VALID', app_user_id: me.app_user_id, scenario_created_at: now(), scenario_updated_at: now(), scenario_row_version: 1 },
    versions: aggregate.used_versions.filter((u) => u.review_event).map((u) => ({ scenario_version_id: nextId(db, 'scv'), scenario_id: id, ledger_id: u.ledger.ledger_id, review_event_id: u.review_event!.review_event_id })),
    adjustment: aggregate.adjustment_set ? { set: aggregate.adjustment_set, items: db.adjustmentItems.filter((i) => i.adjustment_set_id === setId) } : null,
    aggregate,
  }
  db.scenarios = [...db.scenarios, view]
  return view
}

function scenarioOf(db: Db, id: string | null) {
  return db.scenarios.find((s) => s.scenario.scenario_id === id) ?? fail(404, 'NOT_FOUND', '시나리오를 찾을 수 없습니다.')
}

function gapOverview(ctx: Ctx): S.GapOverview {
  requirePlanning(ctx)
  const { db, query } = ctx
  const empty: S.GapOverview = { comparisons: [], gaps: [], cells: [], rows: [] }
  // BE와 같게: 기준을 생략하면 저장된 두 갭, PLAN이면 계획비만. 다른 기준(전월·전분기·전년)은 합성 데이터에 블록이 없어 빈 결과다.
  const basis = query.get('comparison_basis')
  if (basis && basis !== 'PLAN') return empty
  const organizationId = query.get('organization_id')
  const kind = basis === 'PLAN' ? GAP_KIND.PLAN : query.get('comparison_kind')
  const month = query.get('period_month')
  const cellById = new Map(db.cells.map((cell) => [cell.cell_value_id, cell]))
  return db.targets.filter((t) => t.collection_cycle_id === query.get('collection_cycle_id')).reduce((result, target) => {
    const ledger = db.ledgers.find((l) => l.ledger_id === target.ledger_id)!
    const version = latestVersionOfTarget(db, target)
    if (!version || (organizationId && ledger.organization_id !== organizationId)) return result
    const { comparisons, gaps } = gapsOf(db, version)
    const kept = comparisons.filter((c) => !kind || c.gap_comparison_comparison_kind === kind)
    const keptGaps = gaps.filter((g) => {
      if (!kept.some((c) => c.gap_comparison_id === g.gap_comparison_id)) return false
      if (!month) return true
      const cell = cellById.get(g.current_cell_value_id ?? g.baseline_cell_value_id ?? '')
      return cell?.cell_value_period_kind === 'MONTH' && cell.cell_value_period_start?.slice(0, 7) === month
    })
    // 갭마다 지금 값의 셀과 견준 기준 셀을 함께 준다. 화면이 "기준 200 → 이번 260"을 계산 없이 적을 수 있다.
    const cellIds = new Set(keptGaps.flatMap((g) => [g.current_cell_value_id, g.baseline_cell_value_id]))
    const cells = db.cells.filter((c) => cellIds.has(c.cell_value_id))
    const rows = db.rows.filter((r) => cells.some((c) => c.data_row_id === r.data_row_id))
    return { comparisons: [...result.comparisons, ...kept], gaps: [...result.gaps, ...keptGaps], cells: [...result.cells, ...cells], rows: [...result.rows, ...rows] }
  }, empty)
}

function submissions(ctx: Ctx): S.Submission[] {
  const { db, query } = ctx
  const visible = new Set(visibleLedgers(ctx).map((l) => l.ledger_id))
  return db.targets.filter((t) => t.collection_cycle_id === query.get('collection_cycle_id') && visible.has(t.ledger_id)).map((target) => {
    const ledger = db.ledgers.find((l) => l.ledger_id === target.ledger_id)!
    const versions = db.versions.filter((version) => version.cycle_target_id === target.cycle_target_id)
    const versionIds = new Set(versions.map((version) => version.document_version_id))
    const latest = versions.at(-1)
    return {
      target, ledger, versions, review_events: db.reviewEvents.filter((event) => versionIds.has(event.document_version_id)),
      reasons: latest ? db.reasons.filter((r) => r.document_version_id === latest.document_version_id).map((r) => reasonView(db, r)) : [],
      gaps: latest ? gapsOf(db, latest).gaps : [],
      // BE처럼 버전에 달린 알림은 종류·수신 방식과 관계없이 모두 준다(경영기획 직접 수신 알림도)
      notifications: db.notifications.filter((notification) => notification.document_version_id != null && versionIds.has(notification.document_version_id)) as S.Notification[],
    }
  })
}

function consolidated(ctx: Ctx): S.ConsolidatedAggregate {
  requirePlanning(ctx)
  const aggregate = aggregateOf(ctx.db, ctx.query.get('collection_cycle_id') ?? '')
  return {
    used_versions: aggregate.used_versions, intercompany_elimination_applied: false,
    values: aggregate.values.map((value) => {
      const subsidiary = value.period_month === SUBSIDIARY_SAMPLE.month && (value.account_key === SUBSIDIARY_SAMPLE.account || value.account_key === null) ? SUBSIDIARY_SAMPLE.amount : 0
      return { period_month: value.period_month, account_key: value.account_key, value_type: value.value_type, separate_amount: value.approved_amount, subsidiary_amount: dec(subsidiary), consolidated_amount: dec(Number(value.approved_amount ?? 0) + subsidiary) }
    }),
  }
}

const ID = '([^/]+)'
const routes: Route[] = [
  ...primaryReplacementRoutes,
  ['GET', /^\/me$/, ({ db, me }) => identity(db, me)],
  ['GET', /^\/users$/, (ctx) => (requirePlanning(ctx), ctx.db.users.map((u) => identity(ctx.db, u)))],
  ['PUT', new RegExp(`^/users/${ID}/assignment$`), assignUser],
  ['DELETE', new RegExp(`^/users/${ID}$`), deleteUser],
  ['GET', /^\/organizations$/, ({ db, me }) => (isPlanning(me) ? db.orgs : db.orgs.filter((o) => myOrgIds(db, me).has(o.organization_id)))],
  ['GET', /^\/templates$/, ({ db }) => db.templates],
  ['POST', /^\/uploads$/, upload, 201],
  ['GET', new RegExp(`^/versions/${ID}/recognition$`), (ctx) => {
    const version = versionOf(ctx, ctx.params[0])
    const parse_run = runOf(ctx.db, version.document_version_id)
    const rate = parse_run.parse_run_candidate_cell_count === 0 ? null : String(parse_run.parse_run_recognized_cell_count / parse_run.parse_run_candidate_cell_count)
    return { parse_run, version, template_revision_id: parse_run.template_revision_id, recognition_rate: rate, issues: ctx.db.issues.filter((i) => i.current_parse_run_id === parse_run.parse_run_id) }
  }],
  ['GET', new RegExp(`^/parse-runs/${ID}/grid$`), (ctx) => {
    const run = ctx.db.parseRuns.find((r) => r.parse_run_id === ctx.params[0]) ?? fail(404, 'NOT_FOUND', '파싱 결과를 찾을 수 없습니다.')
    versionOf(ctx, run.document_version_id)
    const byRun = <T extends { parse_run_id: string }>(items: T[]) => items.filter((item) => item.parse_run_id === run.parse_run_id)
    return { document_version_id: run.document_version_id, parse_run_id: run.parse_run_id, sheets: byRun(ctx.db.sheets), rows: byRun(ctx.db.rows), cells: byRun(ctx.db.cells) }
  }],
  ['GET', /^\/ledgers$/, (ctx) => visibleLedgers(ctx).filter((l) => ['organization_id', 'template_id'].every((key) => !ctx.query.get(key) || l[key as 'organization_id'] === ctx.query.get(key)))],
  ['GET', new RegExp(`^/ledgers/${ID}/lineage$`), (ctx) => lineage(ctx.db, ledgerOf(ctx, ctx.params[0]))],
  ['GET', new RegExp(`^/ledgers/${ID}/approvals$`), (ctx) => {
    const base = lineage(ctx.db, ledgerOf(ctx, ctx.params[0]))
    const revoked = new Set(base.review_events.map((e) => e.revoked_review_event_id))
    return base.review_events.filter((e) => e.review_event_action === REVIEW_ACTION.APPROVE && !revoked.has(e.review_event_id))
  }],
  ['GET', new RegExp(`^/ledgers/${ID}/baseline$`), (ctx) => {
    const ledger = ledgerOf(ctx, ctx.params[0])
    const review_event = ctx.db.reviewEvents.find((e) => e.review_event_id === (ctx.query.get('review_event_id') ?? ledger.current_review_event_id)) ?? fail(404, 'NOT_FOUND', '승인된 버전이 없습니다.')
    const version = ctx.db.versions.find((v) => v.document_version_id === review_event.document_version_id)!
    return { ledger, review_event, version, parse_run: runOf(ctx.db, version.document_version_id) }
  }],
  ['GET', /^\/version-comparisons$/, compare],
  ['GET', new RegExp(`^/versions/${ID}/gaps$`), (ctx) => {
    const version = versionOf(ctx, ctx.params[0])
    const cycleId = ctx.db.targets.find((t) => t.cycle_target_id === version.cycle_target_id)?.collection_cycle_id
    const policy = cycleId ? cyclePolicy(ctx.db, cycleId).policy : null
    const gaps = cycleId ? gapsOf(ctx.db, version) : { comparisons: [], gaps: [] }
    return { version, ...gaps, policy, issues: ctx.db.issues.filter((i) => i.current_parse_run_id === runOf(ctx.db, version.document_version_id).parse_run_id) }
  }],
  ['GET', /^\/gap-policies$/, ({ db, query }) => {
    const { cycle, policy } = cyclePolicy(db, query.get('collection_cycle_id'))
    return { current_cycle: cycle, current_policy: policy, planned_policy: db.policies.find((p) => p.gap_policy_id === db.plannedPolicyId) ?? null }
  }],
  ['POST', /^\/gap-policies$/, savePolicy, 201],
  ['GET', /^\/gap-analysis$/, gapOverview],
  ['GET', /^\/gap-analysis\/reasons$/, (ctx) => {
    requirePlanning(ctx)
    const latest = new Set(ctx.db.targets.filter((t) => t.collection_cycle_id === ctx.query.get('collection_cycle_id')).map((t) => latestVersionOfTarget(ctx.db, t)?.document_version_id))
    const reasons = ctx.db.reasons.filter((r) => latest.has(r.document_version_id)).map((r) => reasonView(ctx.db, r))
    if (!ctx.query.get('period_month')) return reasons
    const gaps = new Set(gapOverview(ctx).gaps.map((g) => g.gap_cell_id))
    return reasons.filter(({ links }) => links.some((link) => gaps.has(link.gap_cell_id)))
  }],
  ['GET', new RegExp(`^/versions/${ID}/reasons$`), (ctx) => {
    const version = versionOf(ctx, ctx.params[0])
    return ctx.db.reasons.filter((r) => r.document_version_id === version.document_version_id).map((r) => reasonView(ctx.db, r))
  }],
  ['POST', new RegExp(`^/versions/${ID}/reasons$`), saveReason, 201],
  ['POST', new RegExp(`^/versions/${ID}/review-requests$`), requestReview, 201],
  ['POST', new RegExp(`^/reasons/${ID}/revisions$`), reviseReason, 201],
  ['POST', new RegExp(`^/reasons/${ID}/planning-revisions$`), savePlanningRevision, 201],
  ['POST', new RegExp(`^/versions/${ID}/approvals$`), (ctx) => {
    const version = checkDecision(ctx, WORKFLOW.PENDING, true)
    const target = ctx.db.targets.find((t) => t.cycle_target_id === version.cycle_target_id)
    const cycle = ctx.db.cycles.find((c) => c.collection_cycle_id === target?.collection_cycle_id)
    if (cycle) requireCycleWritable(ctx.db, cycle)
    return reviewResult(ctx.db, addReviewEvent(ctx.db, { versionId: version.document_version_id, action: REVIEW_ACTION.APPROVE, toStatus: WORKFLOW.APPROVED, actorId: ctx.me.app_user_id, at: now() }))
  }, 201],
  ['POST', new RegExp(`^/versions/${ID}/rejections$`), reject, 201],
  ['POST', new RegExp(`^/versions/${ID}/revocations$`), revoke, 201],
  ['POST', /^\/pings$/, (ctx) => (requirePlanning(ctx), notifyMembers(ctx.db, versionOf(ctx, String(ctx.json.document_version_id ?? '')), 'PING', null, ctx.me.app_user_id)), 201],
  ['GET', /^\/ping-settings$/, (ctx) => (requirePlanning(ctx), pingSettings(ctx.db, ctx.query.get('collection_cycle_id')))],
  ['PUT', /^\/ping-settings$/, savePingSettings],
  ['GET', /^\/aggregates$/, (ctx) => (requirePlanning(ctx), aggregateOf(ctx.db, ctx.query.get('collection_cycle_id') ?? ''))],
  ['GET', /^\/adjustments$/, (ctx) => {
    requirePlanning(ctx)
    return ctx.db.adjustmentSets.filter((s) => s.collection_cycle_id === ctx.query.get('collection_cycle_id')).reverse().map((set) => ({ set, items: ctx.db.adjustmentItems.filter((i) => i.adjustment_set_id === set.adjustment_set_id) }))
  }],
  ['POST', new RegExp(`^/cycles/${ID}/adjustments$`), saveAdjustments, 201],
  ['GET', /^\/scenarios$/, (ctx) => (requirePlanning(ctx), ctx.db.scenarios.filter((s) => s.scenario.collection_cycle_id === ctx.query.get('collection_cycle_id')).map((s) => s.scenario))],
  ['POST', /^\/scenarios$/, saveScenario, 201],
  ['GET', /^\/scenario-comparisons$/, (ctx) => {
    requirePlanning(ctx)
    const [left, right] = [scenarioOf(ctx.db, ctx.query.get('left_scenario_id')), scenarioOf(ctx.db, ctx.query.get('right_scenario_id'))]
    return { left, right, differences: aggregateDifferences(left.aggregate, right.aggregate) }
  }],
  ['GET', new RegExp(`^/scenarios/${ID}$`), (ctx) => (requirePlanning(ctx), scenarioOf(ctx.db, ctx.params[0]))],
  ['POST', /^\/exports$/, () => fail(422, 'PROCESSING_FAILED', '목 서버는 .xlsx를 만들지 않습니다. 백엔드 내보내기가 연결되면 동작합니다.')],
  ['GET', /^\/consolidated-aggregates$/, consolidated],
  ['GET', /^\/cycles$/, ({ db }) => db.cycles],
  ...agentRoutes,
  ...agentThreadRoutes,
  ...inboxRoutes,
  ...planningYearRoutes,
  ['GET', /^\/submissions$/, submissions],
  ['GET', new RegExp(`^/versions/${ID}/source$`), (ctx) => (versionOf(ctx, ctx.params[0]), fail(404, 'NOT_FOUND', '목 서버에는 원본 파일이 없습니다.'))],
  ['GET', /^\/validation-results$/, (ctx) => (requirePlanning(ctx), ctx.db.metrics)],
]

function respond(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

/** 탭 안에서 이어 가던 목 DB를 읽는다. 없거나 깨졌으면 시드로 시작한다. 역할을 바꿔 가며 한 흐름을 이어서 보기 위한 것이다. */
function loadDb(): Db {
  try {
    const saved = JSON.parse(sessionStorage.getItem(MOCK_DB_KEY) ?? 'null') as Db | null
    if (saved && Array.isArray(saved.versions) && typeof saved.seq === 'number') return saved
  } catch {
    // 깨진 기록은 아래에서 지우고 시드로 시작한다.
  }
  sessionStorage.removeItem(MOCK_DB_KEY)
  return createSeed()
}

function saveDb(db: Db): void {
  try {
    sessionStorage.setItem(MOCK_DB_KEY, JSON.stringify(db))
  } catch {
    // 용량 초과 등으로 저장하지 못하면 낡은 기록이 되살아나지 않게 지운다. 이 탭의 메모리 DB는 그대로 쓴다.
    sessionStorage.removeItem(MOCK_DB_KEY)
  }
}

export interface MockServer {
  db: Db
  fetch: typeof fetch
}

/** 목 서버를 만든다. delayMs는 로딩 상태를 눈으로 확인하기 위한 지연이다. */
export function createMockServer(delayMs = 0): MockServer {
  const db = loadDb()
  const handle = async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const url = new URL(String(input instanceof Request ? input.url : input), 'http://mock.local')
    const path = url.pathname.slice(API_BASE.length)
    const method = (init?.method ?? 'GET').toUpperCase()
    // 고른 사용자가 없으면 로그인 전이다. 처음 열면 실제처럼 로그인 화면부터 본다.
    const me = db.users.find((u) => u.app_user_id === localStorage.getItem(MOCK_USER_KEY))
    if (delayMs > 0) await new Promise((resolve) => setTimeout(resolve, delayMs))
    try {
      // 로그아웃(API-AUTH-08)은 실제처럼 로그인 전이어도 성공한다.
      if (method === 'POST' && path === '/auth/logout') {
        localStorage.removeItem(MOCK_USER_KEY)
        return respond(200, { success: true, data: null, error: null, meta: {} })
      }
      if (!me) fail(401, 'UNAUTHENTICATED', '로그인이 필요합니다.')
      if (me!.app_user_role === ROLE.NONE && path !== '/me') fail(403, 'FORBIDDEN', '역할이 지정되지 않은 계정입니다.')
      for (const [routeMethod, pattern, handler, status] of routes) {
        const match = routeMethod === method ? pattern.exec(path) : null
        if (!match) continue
        const body = init?.body
        const data = handler({
          db, me: me!, params: match.slice(1).map(decodeURIComponent), query: url.searchParams,
          json: typeof body === 'string' ? (JSON.parse(body) as Record<string, unknown>) : {}, form: body instanceof FormData ? body : null,
        })
        if (method !== 'GET') saveDb(db)
        return respond(status ?? 200, { success: true, data, error: null, meta: {} })
      }
      return fail(404, 'NOT_FOUND', `목 서버에 없는 경로입니다: ${method} ${path}`)
    } catch (error) {
      if (error instanceof MockError) return respond(error.status, { success: false, data: null, error: { code: error.code, message: error.message, ...(error.reason ? { details: [{ reason: error.reason }] } : error.details ? { details: error.details } : {}) }, meta: {} })
      throw error
    }
  }
  return { db, fetch: handle as typeof fetch }
}

/** 브라우저의 fetch를 바꿔 /api/v1 요청만 목 서버가 받게 한다. */
export function installMockServer(delayMs = 0): MockServer {
  const server = createMockServer(delayMs)
  const real = globalThis.fetch
  globalThis.fetch = ((input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input instanceof Request ? input.url : input)
    return url.startsWith(API_BASE) ? server.fetch(input, init) : real(input, init)
  }) as typeof fetch
  return server
}
