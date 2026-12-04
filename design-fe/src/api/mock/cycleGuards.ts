// 테스트 목의 월별 쓰기 검증. 실제 파일 판독·트랜잭션 검증은 BE가 담당한다.
import { CYCLE_STATUS, WORKFLOW, WORKFLOW_SCOPE } from '../../domain/codes'
import type { Cycle, Ledger } from '../schema'
import { type Db, nextId } from './db'
import { fail, now } from './context'

export function requireCycleWritable(db: Db, cycle: Cycle): void {
  if (cycle.collection_cycle_status !== CYCLE_STATUS.OPEN) fail(409, 'CONFLICT', '마감된 회차입니다.', undefined, 'CYCLE_CLOSED')
  const earlier = db.cycles.filter((c) => c.collection_cycle_planning_year === cycle.collection_cycle_planning_year
    && c.collection_cycle_status === CYCLE_STATUS.OPEN && c.collection_cycle_collection_month < cycle.collection_cycle_collection_month)
    .toSorted((a, b) => a.collection_cycle_collection_month.localeCompare(b.collection_cycle_collection_month))[0]
  if (earlier) fail(409, 'CONFLICT', `앞선 ${earlier.collection_cycle_collection_month.slice(0, 7)} 회차가 아직 마감되지 않았습니다. 먼저 마감해 주세요.`)
}

export function checkMonthlyUpload(db: Db, ledger: Ledger, targetId: string | null, file: File, form: FormData): number | null {
  const manual = form.get('document_version_actual_through_month')
  if (!targetId || db.templates.find((t) => t.template_id === ledger.template_id)?.template_workflow_scope !== WORKFLOW_SCOPE.FULL) return manual == null ? null : Number(manual)
  const target = db.targets.find((t) => t.cycle_target_id === targetId)!
  const cycle = db.cycles.find((c) => c.collection_cycle_id === target.collection_cycle_id)!
  requireCycleWritable(db, cycle)
  if (db.versions.some((v) => v.cycle_target_id === targetId && v.document_version_workflow_status === WORKFLOW.APPROVED)) {
    fail(409, 'CONFLICT', '이번 회차에 이미 승인된 제출본이 있습니다. 수정하려면 먼저 승인을 철회해 주세요.')
  }
  const expected = cycle.collection_cycle_collection_month.slice(0, 7)
  // shortcut: 목은 엑셀 대신 합성_경계월_YYYY-MM.xlsx 시나리오를 읽고 일반 파일은 회차 월로 가정한다. 실제 파서 QA는 BE 통합에서 한다.
  const actual = file.name.startsWith('합성_경계월_') ? file.name.slice('합성_경계월_'.length, -5) : expected
  if (actual !== expected || (manual != null && Number(manual) !== Number(expected.slice(5, 7)))) {
    fail(422, 'UPLOAD_BLOCKED', '실적 경계월이 제출 회차와 일치하지 않습니다.', [{ sheet: '답안지_IFRS15後', cell: null, message: `기대 월 ${expected}, 파일 경계월 ${actual}, 직접 지정 ${manual ?? '없음'}` }])
  }
  return Number(expected.slice(5, 7))
}

export function hasUnapprovedTargets(db: Db, cycleId: string): boolean {
  return db.targets.filter((t) => t.collection_cycle_id === cycleId).some((t) => db.versions
    .filter((v) => v.cycle_target_id === t.cycle_target_id && v.document_version_workflow_status !== WORKFLOW.SUPERSEDED)
    .toSorted((a, b) => b.document_version_version_no - a.document_version_version_no)[0]?.document_version_workflow_status !== WORKFLOW.APPROVED)
}

export function requireLatestClosedForReopen(db: Db, cycle: Cycle): void {
  const laterClosed = db.cycles.some((c) => c.collection_cycle_planning_year === cycle.collection_cycle_planning_year
    && c.collection_cycle_status === CYCLE_STATUS.CLOSED && c.collection_cycle_collection_month > cycle.collection_cycle_collection_month)
  if (laterClosed) fail(409, 'CONFLICT', '뒤 달에 마감된 회차가 있어 수동으로 다시 열 수 없습니다. 과거 달 정정은 승인 철회로 진행하세요.')
}

export function openNextCycle(db: Db, cycle: Cycle): Cycle | null {
  const month = Number(cycle.collection_cycle_collection_month.slice(5, 7))
  if (month === 12) return null
  const year = cycle.collection_cycle_planning_year
  const nextMonth = `${year}-${String(month + 1).padStart(2, '0')}-01`
  if (db.cycles.some((c) => c.collection_cycle_planning_year === year && c.collection_cycle_collection_month === nextMonth)) return null
  const policy = db.policies.toSorted((a, b) => b.gap_policy_revision_no - a.gap_policy_revision_no)[0]
  const due = new Date(Date.UTC(year, month + 1, 10)).toISOString().slice(0, 10)
  const next: Cycle = { ...cycle, collection_cycle_id: nextId(db, 'cycle'), collection_cycle_collection_month: nextMonth,
    gap_policy_id: policy?.gap_policy_id ?? cycle.gap_policy_id, collection_cycle_status: CYCLE_STATUS.OPEN,
    collection_cycle_due_at: `${due}T18:00:00+09:00`, collection_cycle_closed_at: null, closed_by_app_user_id: null,
    collection_cycle_updated_at: now(), collection_cycle_row_version: 1 }
  db.cycles = [...db.cycles, next]
  const full = new Set(db.templates.filter((t) => t.template_workflow_scope === WORKFLOW_SCOPE.FULL).map((t) => t.template_id))
  db.targets = [...db.targets, ...db.ledgers.filter((l) => l.ledger_planning_year === year && full.has(l.template_id)).map((l) => ({
    cycle_target_id: nextId(db, 'target'), collection_cycle_id: next.collection_cycle_id, ledger_id: l.ledger_id, cycle_target_requested_at: now(),
  }))]
  return next
}
