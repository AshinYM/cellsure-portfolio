// 계획연도 개설(API-SY-07)의 목 구현. BE PlanningYearService(#754)와 같은 규칙으로 원장·회차·제출 대상을 채운다.
import { CYCLE_STATUS, WORKFLOW_SCOPE } from '../../domain/codes'
import type * as S from '../schema'
import type { CycleWithClosing } from '../agent'
import { fail, now, requirePlanning, type Ctx, type Route } from './context'
import { nextId, type Db } from './db'

const MIN_YEAR = 2000
const MAX_YEAR = 2100
const MONTHS = 12
/** 회차 마감: 회차 월의 다음 달 10일 18:00 KST(등록 SQL·BE와 같다). */
const DUE_DAY = 10
const DUE_TIME = 'T18:00:00+09:00'
const ALREADY_OPENED = '이미 개설된 계획연도입니다.'

const pad = (value: number) => String(value).padStart(2, '0')
const monthStart = (year: number, month: number) => `${year}-${pad(month)}-01`

function dueAt(year: number, month: number): string {
  const [dueYear, dueMonth] = month === MONTHS ? [year + 1, 1] : [year, month + 1]
  return `${dueYear}-${pad(dueMonth)}-${pad(DUE_DAY)}${DUE_TIME}`
}

function requestedYear(ctx: Ctx): number {
  const year = ctx.json.planning_year
  if (typeof year !== 'number' || !Number.isInteger(year) || year < MIN_YEAR || year > MAX_YEAR) {
    fail(400, 'INVALID_REQUEST', `planning_year는 ${MIN_YEAR}~${MAX_YEAR} 사이의 정수여야 합니다.`)
  }
  return year as number
}

function missingLedgers(db: Db, template: S.Template, year: number): S.Ledger[] {
  const has = new Set(db.ledgers.filter((l) => l.template_id === template.template_id && l.ledger_planning_year === year).map((l) => l.organization_id))
  return db.orgs
    .filter((org) => org.organization_active && org.organization_kind === 'TEAM' && !has.has(org.organization_id))
    .map((org) => ({
      ledger_id: nextId(db, 'led'), organization_id: org.organization_id, template_id: template.template_id, ledger_planning_year: year,
      plan_review_event_id: null, current_review_event_id: null, ledger_name: `${org.organization_name} 첨부1 ${year}`,
      ledger_updated_at: now(), ledger_row_version: 1,
    }))
}

function missingCycles(db: Db, policy: S.GapPolicy, year: number): CycleWithClosing[] {
  const has = new Set(db.cycles.filter((c) => c.collection_cycle_planning_year === year).map((c) => c.collection_cycle_collection_month))
  return Array.from({ length: MONTHS }, (_, i) => i + 1)
    .filter((month) => !has.has(monthStart(year, month)))
    .map((month) => ({
      collection_cycle_id: nextId(db, 'cycle'), collection_cycle_planning_year: year, collection_cycle_collection_month: monthStart(year, month),
      gap_policy_id: policy.gap_policy_id, collection_cycle_due_at: dueAt(year, month), collection_cycle_status: 'NOT_OPENED',
      collection_cycle_closed_at: null, closed_by_app_user_id: null, collection_cycle_updated_at: now(), collection_cycle_row_version: 1,
    }))
}

/** 마감되지 않은 그해 회차 × 그해 첨부1 원장 가운데 아직 없는 제출 대상. */
function missingTargets(db: Db, template: S.Template, year: number): S.CycleTarget[] {
  const ledgers = db.ledgers.filter((l) => l.template_id === template.template_id && l.ledger_planning_year === year)
  const cycles = db.cycles.filter((c) => c.collection_cycle_planning_year === year && c.collection_cycle_status !== CYCLE_STATUS.CLOSED)
  const has = new Set(db.targets.map((t) => `${t.collection_cycle_id}/${t.ledger_id}`))
  return cycles.flatMap((cycle) => ledgers
    .filter((ledger) => !has.has(`${cycle.collection_cycle_id}/${ledger.ledger_id}`))
    .map((ledger) => ({ cycle_target_id: nextId(db, 'target'), collection_cycle_id: cycle.collection_cycle_id, ledger_id: ledger.ledger_id, cycle_target_requested_at: now() })))
}

function openPlanningYear(ctx: Ctx): S.PlanningYearResult {
  requirePlanning(ctx)
  const year = requestedYear(ctx)
  const { db } = ctx
  const template = db.templates.find((t) => t.template_active && t.template_workflow_scope === WORKFLOW_SCOPE.FULL) ?? fail(409, 'CONFLICT', '첨부1 양식이 없습니다.')
  const policy = db.policies.toSorted((a, b) => b.gap_policy_revision_no - a.gap_policy_revision_no)[0] ?? fail(409, 'CONFLICT', '갭 기준이 없습니다.')

  const ledgers = missingLedgers(db, template, year)
  const cycles = missingCycles(db, policy, year)
  // 제출 대상은 새로 만든 원장·회차까지 넣은 상태에서 고른다. 만들 것이 하나도 없으면(409) 목 DB를 건드리지 않는다.
  db.ledgers = [...db.ledgers, ...ledgers]
  db.cycles = [...db.cycles, ...cycles]
  const targets = missingTargets(db, template, year)
  if (ledgers.length + cycles.length + targets.length === 0) fail(409, 'CONFLICT', ALREADY_OPENED)

  const result = { planning_year: year, ledgers_created: ledgers.length, cycles_created: cycles.length, cycle_targets_created: targets.length }
  db.targets = [...db.targets, ...targets]
  db.auditEvents = [{
    audit_event_id: nextId(db, 'audit'), app_user_id: ctx.me.app_user_id, audit_event_action: 'PLANNING_YEAR_OPENED', audit_event_target_type: 'PLANNING_YEAR',
    audit_event_target_key: String(year), audit_event_redacted_detail: { ...result }, audit_event_occurred_at: now(),
  }, ...db.auditEvents]
  return result
}

export const planningYearRoutes: Route[] = [['POST', /^\/planning-years$/, openPlanningYear]]
