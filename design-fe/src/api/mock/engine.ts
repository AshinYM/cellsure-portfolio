// 목 전용 계산(갭·소명 요약·전사 집계). 실제 규칙은 BE·AI/Data 구현이 기준이고, 여기서는 0.2 기준표의 숫자가 나오게만 한다.
import { GAP_KIND, REASON_KIND, VALUE_TYPE } from '../../domain/codes'
import type { AggregateView } from '../endpoints'
import type * as S from '../schema'
import type { Db } from './db'

/** 계산 결과를 십진 문자열로. 부동소수점 꼬리(0.30000000000000004)가 응답에 실리지 않게 한다. */
export const dec = (value: number): string => String(Number(value.toFixed(6)))

function runOfVersion(db: Db, versionId: string | null | undefined): S.ParseRun | undefined {
  return db.parseRuns.find((r) => r.document_version_id === versionId)
}

function runOfEvent(db: Db, eventId: string | null): S.ParseRun | undefined {
  const event = db.reviewEvents.find((e) => e.review_event_id === eventId)
  return runOfVersion(db, event?.document_version_id)
}

/** 항목 대응 키 → 셀. 같은 줄(business_key)·같은 달·같은 구분끼리 맞춘다. */
function cellsByKey(db: Db, runId: string, valueType: string): Map<string, S.Cell> {
  const rows = new Map(db.rows.filter((r) => r.parse_run_id === runId).map((r) => [r.data_row_id, r]))
  const result = new Map<string, S.Cell>()
  for (const cell of db.cells) {
    const row = rows.get(cell.data_row_id)
    if (row && cell.cell_value_value_type === valueType) result.set(`${row.data_row_business_key}|${cell.cell_value_period_start}`, cell)
  }
  return result
}

function compare(kind: string, current: Map<string, S.Cell>, baseline: Map<string, S.Cell>, comparisonId: string): S.GapCell[] {
  const gaps: S.GapCell[] = []
  for (const [key, cell] of current) {
    const base = baseline.get(key)
    if (!base || cell.cell_value_normalized_value == null || base.cell_value_normalized_value == null) continue
    const delta = Number(cell.cell_value_normalized_value) - Number(base.cell_value_normalized_value)
    if (delta === 0) continue
    const baseValue = Number(base.cell_value_normalized_value)
    gaps.push({
      gap_cell_id: `gap-${kind}-${cell.cell_value_id}`, gap_comparison_id: comparisonId, baseline_cell_value_id: base.cell_value_id, current_cell_value_id: cell.cell_value_id,
      gap_cell_match_key: key, gap_cell_change_kind: 'CHANGED', gap_cell_delta_value: dec(delta), gap_cell_delta_rate: baseValue === 0 ? null : dec(delta / baseValue),
      gap_cell_exceeds_threshold: true,
    })
  }
  return gaps
}

/** 버전의 두 종류 갭: 계획 대비(연초 승인본의 계획 값)와 추정 변경(업로드 때 고정한 승인본의 추정 값). */
export function gapsOf(db: Db, version: S.Version): { comparisons: S.GapComparison[]; gaps: S.GapCell[] } {
  const run = runOfVersion(db, version.document_version_id)
  if (!run) return { comparisons: [], gaps: [] }
  const current = cellsByKey(db, run.parse_run_id, VALUE_TYPE.ESTIMATE)
  const pairs = [
    { kind: GAP_KIND.PLAN, baseRun: runOfEvent(db, version.plan_baseline_review_event_id), baseType: VALUE_TYPE.PLAN },
    { kind: GAP_KIND.ESTIMATE, baseRun: runOfEvent(db, version.comparison_baseline_review_event_id), baseType: VALUE_TYPE.ESTIMATE },
  ]
  const comparisons: S.GapComparison[] = []
  const gaps: S.GapCell[] = []
  for (const { kind, baseRun, baseType } of pairs) {
    if (!baseRun || baseRun.parse_run_id === run.parse_run_id) continue
    const comparison: S.GapComparison = {
      gap_comparison_id: `cmp-${kind}-${run.parse_run_id}`, cycle_target_id: version.cycle_target_id ?? '', current_parse_run_id: run.parse_run_id,
      baseline_parse_run_id: baseRun.parse_run_id, gap_comparison_comparison_kind: kind, gap_comparison_engine_version: 'mock-0', gap_comparison_created_at: version.document_version_created_at,
    }
    comparisons.push(comparison)
    gaps.push(...compare(kind, current, cellsByKey(db, baseRun.parse_run_id, baseType), comparison.gap_comparison_id))
  }
  return { comparisons, gaps }
}

/** 소명 한 건의 개정·연결 셀·계정별 금액 요약. 한 셀에 두 종류 갭이 겹치면 한 번만 센다(규칙 TBD D-06). */
export function reasonView(db: Db, reason: S.Reason): S.ReasonView {
  const version = db.versions.find((v) => v.document_version_id === reason.document_version_id)!
  const revisions = db.revisions.filter((r) => r.gap_reason_id === reason.gap_reason_id)
  const original = revisions.filter((r) => r.reason_revision_reason_kind === REASON_KIND.ORIGINAL).at(-1)
  const links = db.links.filter((l) => l.reason_revision_id === original?.reason_revision_id)
  const gapById = new Map(gapsOf(db, version).gaps.map((g) => [g.gap_cell_id, g]))
  const deltaByCell = new Map<string, number>()
  for (const link of links) {
    const gap = gapById.get(link.gap_cell_id)
    if (gap?.current_cell_value_id && !deltaByCell.has(gap.current_cell_value_id)) deltaByCell.set(gap.current_cell_value_id, Number(gap.gap_cell_delta_value ?? 0))
  }
  const amountByAccount = new Map<string | null, number>()
  for (const [cellId, delta] of deltaByCell) {
    const cell = db.cells.find((c) => c.cell_value_id === cellId)
    const account = db.rows.find((r) => r.data_row_id === cell?.data_row_id)?.data_row_account_key ?? null
    amountByAccount.set(account, (amountByAccount.get(account) ?? 0) + delta)
  }
  return {
    reason, revisions, links,
    account_amounts: [...amountByAccount].map(([data_row_account_key, amount]) => ({ data_row_account_key, amount: dec(amount) })),
  }
}

/** 원장별로 쓸 승인 사건을 받아 월·계정별 합계를 낸다. 기본은 원장의 현재 반영 버전이다. */
export function aggregateOf(db: Db, cycleId: string, eventByLedger?: Map<string, string | null>, adjustmentSetId?: string | null): AggregateView {
  const ledgers = db.targets.filter((t) => t.collection_cycle_id === cycleId).map((t) => db.ledgers.find((l) => l.ledger_id === t.ledger_id)!)
  const setId = adjustmentSetId === undefined ? (db.adjustmentSets.filter((s) => s.collection_cycle_id === cycleId).at(-1)?.adjustment_set_id ?? null) : adjustmentSetId
  const adjustmentByMonth = new Map<string, number>()
  for (const item of db.adjustmentItems.filter((i) => i.adjustment_set_id === setId)) {
    // 조정 월은 API처럼 YYYY-MM, 집계 월은 그 달 1일이다.
    const month = `${item.adjustment_item_period_month}-01`
    adjustmentByMonth.set(month, (adjustmentByMonth.get(month) ?? 0) + Number(item.adjustment_item_amount))
  }

  const approved = new Map<string, number>() // "월|계정" (계정 빈 문자열 = 전체)
  const organization_values: NonNullable<AggregateView['organization_values']> = []
  const used_versions: S.UsedVersion[] = ledgers.map((ledger) => {
    const eventId = eventByLedger ? (eventByLedger.get(ledger.ledger_id) ?? null) : ledger.current_review_event_id
    const review_event = db.reviewEvents.find((e) => e.review_event_id === eventId) ?? null
    const version = db.versions.find((v) => v.document_version_id === review_event?.document_version_id) ?? null
    const run = runOfVersion(db, version?.document_version_id)
    const byKey = new Map<string, number>()
    for (const row of db.rows.filter((r) => r.parse_run_id === run?.parse_run_id)) {
      for (const cell of db.cells.filter((c) => c.data_row_id === row.data_row_id && c.cell_value_value_type === VALUE_TYPE.ESTIMATE && c.cell_value_normalized_value != null)) {
        for (const account of [row.data_row_account_key ?? '', '']) {
          const key = `${cell.cell_value_period_start}|${account}`
          byKey.set(key, (byKey.get(key) ?? 0) + Number(cell.cell_value_normalized_value))
        }
      }
    }
    for (const [key, amount] of byKey) {
      const [period_month, account] = key.split('|')
      approved.set(key, (approved.get(key) ?? 0) + amount)
      organization_values.push({ ledger_id: ledger.ledger_id, period_month, account_key: account || null, value_type: VALUE_TYPE.ESTIMATE, approved_amount: dec(amount) })
    }
    return { ledger, review_event, version }
  })

  const values: S.AggregateValue[] = [...approved].sort(([a], [b]) => a.localeCompare(b)).map(([key, amount]) => {
    const [period_month, account] = key.split('|')
    const adjustment = adjustmentByMonth.get(period_month) ?? 0
    // shortcut: 목 집계는 값 유형을 나누지 않은 옛 모양(value_type 없음)이라 화면의 비유형 경로를 탄다. 실서버 유형별 행(PLAN·ACTUAL·ESTIMATE, Contingency 행 분리)으로 바꿀 때 집계 화면 시험도 함께 고친다.
    return { period_month, account_key: account || null, approved_amount: dec(amount), adjustment_amount: dec(adjustment), total_amount: dec(amount + adjustment) } as S.AggregateValue
  })
  return { used_versions, values, adjustment_set: db.adjustmentSets.find((s) => s.adjustment_set_id === setId) ?? null, organization_values }
}

/** 두 집계의 같은 월·계정끼리 뺀 값(오른쪽 − 왼쪽). */
export function aggregateDifferences(left: S.Aggregate, right: S.Aggregate): S.AggregateValue[] {
  const key = (v: S.AggregateValue) => `${v.period_month}|${v.account_key ?? ''}`
  const leftByKey = new Map(left.values.map((v) => [key(v), v]))
  const minus = (a: string | null, b: string | null | undefined) => dec(Number(a ?? 0) - Number(b ?? 0))
  return right.values.map((value) => {
    const base = leftByKey.get(key(value))
    return {
      period_month: value.period_month, account_key: value.account_key, value_type: value.value_type,
      approved_amount: minus(value.approved_amount, base?.approved_amount), adjustment_amount: minus(value.adjustment_amount, base?.adjustment_amount), total_amount: minus(value.total_amount, base?.total_amount),
    }
  })
}
