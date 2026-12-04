// 월간 원인 응답(API-GP-09, 천원)을 원인 경로 화면이 읽는 모양으로 바꾼다. 화면 계산 함수는 백만원을 받아 천원으로 표시한다.
import type { MonthlyCause, MonthlyCauseCell, MonthlyCausesData, SheetType } from '../../api/monthlyCauses'
import type { ConsolidatedAggregate } from '../../api/schema'
import { PL_ACCOUNT } from '../../domain/annualPl'
import { amountDifference, decimalAmount, sumAmounts } from '../../domain/format'
import type { Cause, Link } from './monthlyData'
import { signed, tone, type CauseRow, type CauseSource, type Segment } from './monthlyModel'
import type { CauseFilter } from './Causes'
import type { TrendSource } from './MonthlyTrend'

/** 응답 천원 → 화면 계산 단위(백만원) */
export const fromThousand = (value: number) => value / 1000

export const DEFERRED = '시점차_이연'
const COMMON = 'ENTERPRISE_COMMON'

export const cellLabel = (cell: MonthlyCauseCell) => `${cell.org_name} · ${cell.account_name ?? cell.account_code}`
const rowId = (cell: MonthlyCauseCell) => `${cell.org_id}|${cell.account_code}`
const natureLabel = (nature: string) => nature.replaceAll('_', ' ')

function toCause(cause: MonthlyCause): Cause {
  return {
    id: cause.cause_id,
    label: cause.name,
    detail: cause.summary,
    docs: cause.evidence_doc_ids.length ? `${cause.evidence_doc_ids.length}건` : '—',
    tag: cause.primary_tag,
    badges: [cause.scope === COMMON ? '공통 원인' : '한 조직 원인', natureLabel(cause.impact_nature)],
  }
}

export function causeSource(data: MonthlyCausesData): CauseSource {
  const rows = new Map<string, CauseRow>()
  const links: Link[] = []
  for (const cause of data.causes) {
    for (const link of cause.links) {
      const id = rowId(link)
      if (!rows.has(id)) rows.set(id, { id, org: link.org_name, account: link.account_name ?? link.account_code, impact: fromThousand(link.profit_impact) })
      links.push({ cause: cause.cause_id, row: id, value: fromThousand(link.profit_impact) })
    }
  }
  return { rows: [...rows.values()], causes: data.causes.map(toCause), links, label: org => org }
}

/** 원인 범위: 공통 여부는 scope, 이연은 impact_nature로 고른다(primary_tag로 고르지 않는다). */
export function liveFilters(data: MonthlyCausesData): CauseFilter[] {
  const byId = new Map(data.causes.map(cause => [cause.cause_id, cause]))
  const is = (cause: Cause, check: (value: MonthlyCause) => boolean) => {
    const found = byId.get(cause.id)
    return found ? check(found) : false
  }
  return [
    { id: 'all', label: '전체', keep: () => true },
    { id: 'common', label: '공통 원인', keep: cause => is(cause, value => value.scope === COMMON) },
    { id: 'local', label: '한 조직 원인', keep: cause => is(cause, value => value.scope !== COMMON) },
    { id: 'deferred', label: '시점차 이연', keep: cause => is(cause, value => value.impact_nature === DEFERRED) },
  ]
}

export const deferredCauses = (data: MonthlyCausesData) => data.causes.filter(cause => cause.impact_nature === DEFERRED)

export const byImpact = <T extends { profit_impact: number }>(items: readonly T[]) =>
  items.toSorted((a, b) => Math.abs(b.profit_impact) - Math.abs(a.profit_impact))

/** 워터폴에 따로 그리는 계정 수(넘으면 마지막 자리를 '기타'로 합친다) */
export const BRIDGE_FACTORS = 5
/** 중요성 기준: 영업이익 영향 1.0억(천원) 이상 또는 상대 갭 ±3% 이상 */
export const MATERIAL_AMOUNT = 100_000
export const MATERIAL_RATE = 3
/** 워터폴 '기타' 막대의 id(계정 코드와 겹치지 않게 둔다) */
export const OTHER_STEP = '__other__'

/** 계획 영업이익에서 계정별 영향을 차례로 더해 실적에 닫히는 워터폴(천원). 소명 없는 차이는 '기타'에 넣는다. */
export function profitBridge({ operating_profit: profit, accounts }: MonthlyCausesData) {
  const ranked = byImpact(accounts.filter(account => account.profit_impact !== 0))
  const shown = ranked.slice(0, ranked.length > BRIDGE_FACTORS ? BRIDGE_FACTORS - 1 : BRIDGE_FACTORS)
  const steps = shown.map(account => ({ id: account.id, label: account.name, impact: account.profit_impact }))
  const rest = profit.profit_impact - steps.reduce((sum, step) => sum + step.impact, 0)
  return { plan: profit.base_amount, actual: profit.curr_amount, steps: rest ? [...steps, { id: OTHER_STEP, label: '기타', impact: rest }] : steps }
}

/** step: 이 칸의 영향이 들어간 워터폴 막대 id. 소명 없는 칸과 따로 그리지 않은 계정은 '기타'다. */
export interface CellGap { org: string; account: string; actual: number | null; impact: number; rate: number | null; step: string }

/** 조직·계정 칸별 손익 차이(천원). 원인마다 나뉜 몫을 더하고, 칸 금액은 처음 나온 연결을 쓴다. 소명 없는 칸은 금액이 없어 실적·상대 갭이 비어 있다. */
export function cellGaps(data: MonthlyCausesData) {
  // shortcut: 여러 행 계정이 원인별로 다른 행에 나뉘면 칸 금액은 첫 원인의 행만 반영된다. 응답에 칸 전체 금액이 생기면 그것을 쓴다.
  const cells = new Map<string, { cell: MonthlyCauseCell; base: number | null; actual: number | null; impact: number }>()
  const add = (cell: MonthlyCauseCell, base: number | null, actual: number | null) => {
    const found = cells.get(rowId(cell))
    cells.set(rowId(cell), found ? { ...found, impact: found.impact + cell.profit_impact } : { cell, base, actual, impact: cell.profit_impact })
  }
  for (const link of data.causes.flatMap(cause => cause.links)) add(link, link.cell_base_amount, link.cell_curr_amount)
  for (const cell of data.unexplained) add(cell, null, null)
  const shown = new Set(profitBridge(data).steps.map(step => step.id))
  const all: CellGap[] = [...cells.values()]
    .map(({ cell, base, actual, impact }) => ({
      org: cell.org_name, account: cell.account_name ?? cell.account_code, actual, impact, rate: base ? impact * 100 / Math.abs(base) : null,
      step: base !== null && shown.has(cell.account_code) ? cell.account_code : OTHER_STEP,
    }))
    .toSorted((a, b) => Math.abs(b.impact) - Math.abs(a.impact))
  const material = (cell: CellGap) => Math.abs(cell.impact) >= MATERIAL_AMOUNT || Math.abs(cell.rate ?? 0) >= MATERIAL_RATE
  const minor = all.filter(cell => !material(cell))
  return {
    rows: all.filter(material),
    other: minor.length ? { count: minor.length, impact: minor.reduce((sum, cell) => sum + cell.impact, 0) } : null,
  }
}

export function coverageText({ input_coverage: coverage }: MonthlyCausesData) {
  const parts = [`승인 칸 ${coverage.approved_cells}`]
  if (coverage.gap_only_cells) parts.push(`갭만 있는 칸 ${coverage.gap_only_cells}`)
  if (coverage.overridden_cells) parts.push(`덮어쓴 칸 ${coverage.overridden_cells}`)
  return `${parts.join(' · ')} 기준`
}

export function causeSummaryLines(data: MonthlyCausesData): { label: string; text: Segment[] }[] {
  const types: [SheetType, string][] = [['REVENUE', '매출'], ['OPEX', '영업비용']]
  return types.flatMap(([type, label]) => {
    const [first] = byImpact(data.causes.flatMap(cause => {
      const matching = cause.links.filter(link => link.sheet_type === type)
      return matching.length ? [{ cause, profit_impact: matching.reduce((sum, link) => sum + link.profit_impact, 0) }] : []
    }))
    return first ? [{
      label,
      text: [first.cause.name, ' · 영업이익 영향 ', { text: signed(fromThousand(first.profit_impact)), tone: tone(first.profit_impact < 0) },
        ...(first.cause.summary && first.cause.summary !== first.cause.name ? [` · ${first.cause.summary}`] : [])],
    }] : []
  })
}

/** '2026-10' → '2026년 10월' */
export function monthTitle(yearMonth: string) {
  const [year, month] = yearMonth.split('-')
  return `${year}년 ${Number(month)}월`
}

/** 승인 집계의 별도 금액만 읽는다. ACTUAL·ESTIMATE가 갈리는 분석월에는 양쪽 버킷을 합산한 뒤 영업이익을 계산한다. */
export function trendSource(aggregate: ConsolidatedAggregate, yearMonth: string): TrendSource {
  const [year, month] = yearMonth.slice(0, 7).split('-').map(Number)
  const periods = Array.from({ length: month }, (_, index) => String(index + 1).padStart(2, '0'))
  const key = (account: string | null, type: string | null, period: string) => `${account}|${type}|${period.slice(0, 7)}`
  const values = new Map(aggregate.values.map(row => {
    const amount = decimalAmount(row.separate_amount)
    return [key(row.account_key, row.value_type, row.period_month), amount === null ? null : sumAmounts([amount])] as const
  }))
  const seriesFor = (account: string) => {
    const amount = (type: string, period: string) => values.get(key(account, type, period)) ?? null
    return {
      plans: periods.map(m => amount('PLAN', `${year}-${m}`)),
      actuals: periods.map((m, index) => {
        const period = `${year}-${m}`
        const actual = amount('ACTUAL', period)
        if (index + 1 !== month) return actual
        const parts = [actual, amount('ESTIMATE', period)].filter(value => value !== null)
        return parts.length ? sumAmounts(parts) : null
      }),
      priors: periods.map(m => amount('ACTUAL', `${year - 1}-${m}`)),
    }
  }
  const rev = seriesFor(PL_ACCOUNT.REVENUE)
  const cost = seriesFor(PL_ACCOUNT.COST)
  const subtract = (revenue: (string | null)[], expense: (string | null)[]) =>
    revenue.map((value, index) => amountDifference(value, expense[index]))
  const op = { plans: subtract(rev.plans, cost.plans), actuals: subtract(rev.actuals, cost.actuals), priors: subtract(rev.priors, cost.priors) }
  return { year, last: month - 1, series: { rev, cost, op } }
}
