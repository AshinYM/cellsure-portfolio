// 전사 월간 리포트 계산. 화면은 이 결과만 그리고, 금액 계산을 따로 하지 않는다.
import { CURRENT, causes, links, rows, type Cause, type Kind, type Link, type Metric, type Row } from './monthlyData'

import { amountDifference, NEGATIVE_SIGN, sumAmounts } from '../../domain/format'
const whole = new Intl.NumberFormat('en-US', { maximumFractionDigits: 0 })
const sign = (value: number) => value > 0 ? '+' : value < 0 ? NEGATIVE_SIGN : ''

/** 합성 스냅샷의 백만원을 화면 단위인 천원으로 표시한다. */
export const num = (value: number) => (value < 0 ? NEGATIVE_SIGN : '') + whole.format(Math.abs(value * 1000))
export const signed = (value: number) => sign(value) + num(Math.abs(value))
export const percent = (value: number) => `${value < 0 ? NEGATIVE_SIGN : ''}${Math.abs(value).toFixed(1)}%`
export const signedPercent = (value: number) => `${sign(value)}${Math.abs(value).toFixed(1)}%`
export const monthLabel = (index: number) => `${index + 1}월`

export const metricLabel: Record<Metric, string> = { rev: '매출', cost: '영업비용', op: '영업이익' }
export const rateName = (metric: Metric) => metric === 'cost' ? '집행률' : '달성률'
/** 이익에 불리한가: 비용은 실적이 계획을 넘을 때, 매출·영업이익은 못 미칠 때 */
export const isBad = (metric: Metric, plan: number, actual: number) => metric === 'cost' ? actual > plan : actual < plan
export const tone = (bad: boolean): 'loss' | 'gain' => bad ? 'loss' : 'gain'

export const ALL = '전사'
const demoOrganizations = [...new Set(rows.map(({ org }) => org))].sort()
export const scopes: readonly string[] = [ALL, ...demoOrganizations]
export const scopeLabel = (scope: string) => scope === ALL ? ALL : `조직${scope}`
export const rowById = new Map(rows.map(row => [row.id, row]))
export const causeById = new Map(causes.map(cause => [cause.id, cause]))

export const rowsIn = (scope: string) => scope === ALL ? rows : rows.filter(({ org }) => org === scope)

export function kindsIn(scope: string): Metric[] {
  if (scope === ALL) return ['rev', 'cost', 'op']
  return [...new Set(rowsIn(scope).map(({ kind }) => kind))]
}

export interface Series { plans: number[]; actuals: number[]; priors: number[] }
/** 리포트의 승인 금액은 천원 단위 십진 문자열이며 빈 월은 null이다. */
export type ReportSeries = Record<keyof Series, (string | null)[]>
export const reportMetrics: readonly Metric[] = ['rev', 'cost', 'op']

export function sampleReportSeries(scope: string, metric: Metric): ReportSeries {
  const { plans, actuals, priors } = series(scope, metric)
  const amounts = (values: number[]) => values.map(value => String(Math.round(value * 1000)))
  return { plans: amounts(plans), actuals: amounts(actuals), priors: amounts(priors) }
}

export function sumComplete(amounts: readonly (string | null)[], count: number) {
  const known = amounts.filter(amount => amount !== null)
  return count > 0 && known.length === count ? sumAmounts(known) : null
}

export function reportRate(actual: string | null, base: string | null, change = false): number | null {
  if (actual === null || base === null || Number(base) === 0) return null
  const ratio = Number(actual) / Number(base)
  const rate = (change ? ratio - 1 : ratio) * 100
  return Number.isFinite(rate) ? rate : null
}

export function reportStats({ plans, actuals, priors }: ReportSeries, index: number) {
  const plan = plans[index] ?? null
  const actual = actuals[index] ?? null
  const ytdPlan = sumComplete(plans.slice(0, index + 1), index + 1)
  const ytdActual = sumComplete(actuals.slice(0, index + 1), index + 1)
  const ytdPrior = sumComplete(priors.slice(0, index + 1), index + 1)
  return {
    plan, actual, ytdPlan, ytdActual,
    diff: amountDifference(actual, plan), ytdDiff: amountDifference(ytdActual, ytdPlan),
    rate: reportRate(actual, plan), ytdRate: reportRate(ytdActual, ytdPlan),
    yoy: reportRate(actual, priors[index] ?? null, true), ytdYoy: reportRate(ytdActual, ytdPrior, true),
  }
}

export const showRate = (value: number | null, change = false) =>
  value === null || !Number.isFinite(value) ? '—' : change ? signedPercent(value) : percent(value)

function aggregate(scoped: readonly Row[], kind: Kind): Series {
  const months = scoped[0]?.plans.map((_, index) => index) ?? []
  const total = (key: 'plans' | 'actuals' | 'priors') =>
    months.map(index => scoped.filter(row => row.kind === kind).reduce((sum, row) => sum + row[key][index], 0))
  return { plans: total('plans'), actuals: total('actuals'), priors: total('priors') }
}

export function series(scope: string, metric: Metric): Series {
  const scoped = rowsIn(scope)
  if (metric !== 'op') return aggregate(scoped, metric)
  const rev = aggregate(scoped, 'rev')
  const cost = aggregate(scoped, 'cost')
  const minus = (a: number[], b: number[]) => a.map((value, index) => value - b[index])
  return { plans: minus(rev.plans, cost.plans), actuals: minus(rev.actuals, cost.actuals), priors: minus(rev.priors, cost.priors) }
}

const sumTo = (values: readonly number[], index: number) => values.slice(0, index + 1).reduce((sum, value) => sum + value, 0)

export function stats({ plans, actuals, priors }: Series, index: number) {
  const ytdPlan = sumTo(plans, index)
  const ytdActual = sumTo(actuals, index)
  const ytdPrior = sumTo(priors, index)
  return {
    plan: plans[index], actual: actuals[index], ytdPlan, ytdActual,
    rate: actuals[index] / plans[index] * 100,
    ytdRate: ytdActual / ytdPlan * 100,
    yoy: (actuals[index] / priors[index] - 1) * 100,
    ytdYoy: (ytdActual / ytdPrior - 1) * 100,
  }
}

export const missCount = ({ plans, actuals }: Series, metric: Metric) =>
  actuals.filter((actual, index) => isBad(metric, plans[index], actual)).length

/** 분석월을 제외한 같은 해의 직전 두 완결 분기를 실적끼리 비교한다. */
export function priorQuarter(scope: string, month: number, series: readonly { metric: Metric; series: ReportSeries }[]) {
  const quarter = Math.floor(month / 3)
  if (scope !== ALL || quarter < 2) return null
  const start = (quarter - 1) * 3
  const rows = series.map(({ metric, series: { actuals } }) => {
    const actual = sumComplete(actuals.slice(start, quarter * 3), 3)
    const before = sumComplete(actuals.slice(start - 3, start), 3)
    return { metric, actual, before, change: reportRate(actual, before, true) }
  })
  return rows.some(({ actual, before }) => actual !== null && before !== null) ? { quarter, rows } : null
}

export function topCause(rowId: string): Cause | undefined {
  const [first] = links.filter(({ row }) => row === rowId).sort((a, b) => Math.abs(b.value) - Math.abs(a.value))
  return first && causeById.get(first.cause)
}

const changeRate = (plan: number, actual: number) => (actual / plan - 1) * 100

/** 설명 문장 조각. 금액 조각만 이익 유불리 색을 입힌다. */
export type Segment = string | { text: string; tone: 'loss' | 'gain' }
export const plainText = (segments: readonly Segment[]) => segments.map(part => typeof part === 'string' ? part : part.text).join('')

function revenueLine(scoped: readonly Row[]): Segment[] {
  const [row] = scoped.filter(({ kind }) => kind === 'rev').sort((a, b) => Math.abs(b.impact) - Math.abs(a.impact))
  const diff = row.actual - row.plan
  const cause = topCause(row.id)
  const verb = diff >= 0 ? '많았습니다' : '적었습니다'
  return [
    `${scopeLabel(row.org)} ${row.account}이 계획보다 `,
    { text: `${signed(diff)}(${signedPercent(changeRate(row.plan, row.actual))})`, tone: tone(diff < 0) },
    ` ${verb}${cause ? `. ${cause.label} 영향입니다.` : '.'}`,
  ]
}

interface AccountTotal { account: string; plan: number; actual: number; impact: number; ids: string[] }

function costAccounts(scoped: readonly Row[]): AccountTotal[] {
  const totals = new Map<string, AccountTotal>()
  for (const row of scoped.filter(({ kind }) => kind === 'cost')) {
    const before = totals.get(row.account) ?? { account: row.account, plan: 0, actual: 0, impact: 0, ids: [] }
    totals.set(row.account, {
      ...before, plan: before.plan + row.plan, actual: before.actual + row.actual,
      impact: before.impact + row.impact, ids: [...before.ids, row.id],
    })
  }
  return [...totals.values()]
}

function costLine(scoped: readonly Row[], scope: string): Segment[] {
  const accounts = costAccounts(scoped)
  const [worst] = [...accounts].sort((a, b) => a.impact - b.impact)
  const [best] = accounts.filter(({ impact }) => impact > 0).sort((a, b) => b.impact - a.impact)
  const [topLink] = links.filter(({ row }) => worst.ids.includes(row)).sort((a, b) => Math.abs(b.value) - Math.abs(a.value))
  const cause = topLink && causeById.get(topLink.cause)
  const lead: Segment[] = worst.impact < 0
    ? [
        `${worst.account}가 계획보다 `,
        { text: `${signed(worst.actual - worst.plan)}(${signedPercent(changeRate(worst.plan, worst.actual))})`, tone: 'loss' },
        ` 더 들었습니다${cause ? `. ${cause.label} 영향입니다` : ''}`,
      ]
    : ['모든 비용이 계획 안에서 집행됐습니다']
  const bestCause = best && topCause(best.ids[0])
  const saving: Segment[] = best && scope === ALL && bestCause
    ? [`. ${best.account}는 `, { text: num(best.impact), tone: 'gain' }, ` 덜 썼지만 ${bestCause.tag}입니다`]
    : []
  return [...lead, ...saving, '.']
}

/** 설명 박스: 매출 1줄, 영업비용 1줄. 영업이익 문장은 두지 않는다. */
export function summaryLines(scope: string): { label: string; text: Segment[] }[] {
  const scoped = rowsIn(scope)
  const kinds = kindsIn(scope)
  return [
    ...(kinds.includes('rev') ? [{ label: '매출', text: revenueLine(scoped) }] : []),
    ...(kinds.includes('cost') ? [{ label: '영업비용', text: costLine(scoped, scope) }] : []),
  ]
}

/** 전사 영업이익의 계획 대비 차이를 계정별 기여액으로 나눈다. */
export function profitDrivers() {
  const op = series(ALL, 'op')
  const byAccount = new Map<string, number>()
  for (const row of rows) byAccount.set(row.account, (byAccount.get(row.account) ?? 0) + row.impact)
  const drivers = [...byAccount].sort(([, a], [, b]) => Math.abs(b) - Math.abs(a))
  return { plan: op.plans[CURRENT], actual: op.actuals[CURRENT], drivers }
}

/** 원인 경로가 읽는 자료. 합성 스냅샷과 월간 원인 응답이 같은 모양으로 들어온다. */
export interface CauseRow { id: string; org: string; account: string; impact: number }
export interface CauseSource { rows: readonly CauseRow[]; causes: readonly Cause[]; links: readonly Link[]; label: (org: string) => string }
export const syntheticSource: CauseSource = { rows, causes, links, label: scopeLabel }

export function causeTotals(shown: readonly Link[] = links, source: CauseSource = syntheticSource) {
  const rowById = new Map(source.rows.map(row => [row.id, row]))
  const byCause: Record<string, number> = {}
  const byOrg: Record<string, number> = {}
  const byAccount: Record<string, number> = {}
  const byRow: Record<string, number> = {}
  for (const { cause, row: rowId, value } of shown) {
    const row = rowById.get(rowId)
    if (!row) continue
    byCause[cause] = (byCause[cause] ?? 0) + value
    byOrg[row.org] = (byOrg[row.org] ?? 0) + value
    byAccount[row.account] = (byAccount[row.account] ?? 0) + value
    byRow[rowId] = (byRow[rowId] ?? 0) + value
  }
  return { byCause, byOrg, byAccount, byRow }
}

export function orgsOfCause(causeId: string, source: CauseSource = syntheticSource) {
  const rowById = new Map(source.rows.map(row => [row.id, row]))
  return new Set(source.links.filter(({ cause }) => cause === causeId).map(({ row }) => rowById.get(row)?.org))
}
