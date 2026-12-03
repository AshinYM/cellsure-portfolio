// 월간 원인 응답(API-GP-09, 천원)을 원인 경로 화면이 읽는 모양으로 바꾼다. 화면 계산 함수는 백만원을 받아 천원으로 표시한다.
import type { MonthlyCause, MonthlyCauseCell, MonthlyCausesData } from '../../api/monthlyCauses'
import type { ConsolidatedAggregate } from '../../api/schema'
import type { Cause, Link } from './monthlyData'
import type { CauseRow, CauseSource } from './monthlyModel'
import type { CauseFilter } from './Causes'
import type { TrendSource } from './MonthlyTrend'

/** 응답 천원 → 화면 계산 단위(백만원) */
export const fromThousand = (value: number) => value / 1000

export const DEFERRED = '시점차_이연'
const PROFIT = '영업이익'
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

export function coverageText({ input_coverage: coverage }: MonthlyCausesData) {
  const parts = [`승인 칸 ${coverage.approved_cells}`]
  if (coverage.gap_only_cells) parts.push(`갭만 있는 칸 ${coverage.gap_only_cells}`)
  if (coverage.overridden_cells) parts.push(`덮어쓴 칸 ${coverage.overridden_cells}`)
  return `${parts.join(' · ')} 기준`
}

/** '2026-10' → '2026년 10월' */
export function monthTitle(yearMonth: string) {
  const [year, month] = yearMonth.split('-')
  return `${year}년 ${Number(month)}월`
}

/**
 * 월별 영업이익 추이. 마감된 달(1월~분석 월 직전)은 연결 집계 별도 금액의 PLAN/ACTUAL,
 * 분석 월은 월간 원인의 operating_profit(base/curr)이다. 진행 중인 달은 조직마다 승인본 시점이 달라
 * 집계의 ACTUAL·ESTIMATE가 갈라지므로 섞지 않는다. 한 달이라도 비면 그리지 않는다.
 */
export function trendSource(aggregate: ConsolidatedAggregate, data: MonthlyCausesData): TrendSource {
  const [year, month] = data.year_month.split('-').map(Number)
  const closed = Array.from({ length: month - 1 }, (_, index) => `${year}-${String(index + 1).padStart(2, '0')}`)
  const amount = (type: string, period: string) => {
    const found = aggregate.values.find(value => value.account_key === PROFIT && value.value_type === type && value.period_month.slice(0, 7) === period)
    return found?.separate_amount == null ? undefined : fromThousand(Number(found.separate_amount))
  }
  const plans = [...closed.map(period => amount('PLAN', period)), fromThousand(data.operating_profit.base_amount)]
  const actuals = [...closed.map(period => amount('ACTUAL', period)), fromThousand(data.operating_profit.curr_amount)]
  const complete = [...plans, ...actuals].every(value => value !== undefined && !Number.isNaN(value))
  return { year, last: month - 1, series: complete ? { op: { plans: plans as number[], actuals: actuals as number[], priors: [] } } : {} }
}
