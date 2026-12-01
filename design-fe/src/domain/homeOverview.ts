import type { Aggregate, AggregateValue } from '../api/schema'
import { VALUE_TYPE } from './codes'
import { formatMonth } from './format'

type OrganizationValue = NonNullable<Aggregate['organization_values']>[number]
type Amount = string | null
export type MonthlyAmount = { month: string; plan: Amount; estimate: Amount }
type WaterfallStep = { amount: string; from: string; to: string; organizationId?: string }
export type Waterfall = { basis: 'plan' | 'previous-month'; steps: WaterfallStep[] }

const decimalAmount = (amount: string | null | undefined): Amount =>
  amount != null && /^-?\d+(?:\.\d+)?$/.test(amount) ? amount : null

// 표시 금액과 차이는 십진수 문자열을 공통 자릿수의 정수로 맞춰 계산한다.
function sumAmounts(values: string[]): string {
  const parts = values.map((value) => value.split('.'))
  const scale = Math.max(0, ...parts.map(([, fraction]) => fraction?.length ?? 0))
  const minor = parts.reduce((sum, [whole, fraction = '']) => sum + BigInt(whole + fraction.padEnd(scale, '0')), 0n)
  const sign = minor < 0n ? '-' : ''
  const digits = (minor < 0n ? -minor : minor).toString().padStart(scale + 1, '0')
  const point = digits.length - scale
  const fraction = digits.slice(point).replace(/0+$/, '')
  return sign + digits.slice(0, point) + (fraction ? `.${fraction}` : '')
}

export function amountDifference(after: Amount, before: Amount): Amount {
  if (after == null || before == null) return null
  return sumAmounts([after, before.startsWith('-') ? before.slice(1) : `-${before}`])
}

function amountAt(values: AggregateValue[], month: string, type: string): Amount {
  return decimalAmount(values.find((row) => formatMonth(row.period_month) === month
    && (row.value_type === type || (row.value_type === undefined && type === VALUE_TYPE.ESTIMATE)))?.approved_amount)
}

export function monthlyAmounts(values: AggregateValue[], account: string, selectedMonth: string): MonthlyAmount[] {
  const basis = formatMonth(selectedMonth)
  const year = basis.slice(0, 4)
  const rows = values.filter((row) => row.account_key === account && row.period_month.startsWith(`${year}-`)
    && row.value_type !== VALUE_TYPE.ACTUAL)
  const lastMonth = Math.max(Number(basis.slice(5, 7)), ...rows.map((row) => Number(row.period_month.slice(5, 7))))
  return Array.from({ length: lastMonth }, (_, index) => {
    const month = `${year}-${String(index + 1).padStart(2, '0')}`
    return { month, plan: amountAt(rows, month, VALUE_TYPE.PLAN), estimate: amountAt(rows, month, VALUE_TYPE.ESTIMATE) }
  })
}

export function cumulativeAmounts(months: MonthlyAmount[], selectedMonth: string) {
  const through = months.filter(({ month }) => month <= formatMonth(selectedMonth))
  const cumulative = (series: 'plan' | 'estimate') => {
    const values = through.map((row) => row[series]).filter((amount) => amount != null)
    return { amount: values.length ? sumAmounts(values) : null, count: values.length }
  }
  return { plan: cumulative('plan'), estimate: cumulative('estimate') }
}

function byLedger(details: OrganizationValue[], month: string, type: string) {
  return new Map(details.filter((row) => formatMonth(row.period_month) === month && row.value_type === type)
    .map((row) => [row.ledger_id, decimalAmount(row.approved_amount)]))
}

function bridgeSteps(start: Amount, end: Amount, before: Map<string, Amount>, after: Map<string, Amount>, organizations: Map<string, string>) {
  if (start == null || end == null || !before.size || before.size !== after.size) return null
  const startValues: string[] = []
  const endValues: string[] = []
  const changes = new Map<string, string[]>()
  for (const [ledger, from] of before) {
    const to = after.get(ledger)
    const organization = organizations.get(ledger)
    if (from == null || to == null || organization == null) return null
    startValues.push(from)
    endValues.push(to)
    const deltas = changes.get(organization) ?? []
    deltas.push(amountDifference(to, from)!)
    changes.set(organization, deltas)
  }
  // 상세가 전사 승인 금액 전체를 설명할 때만 마지막 합계까지 잇는다.
  if (amountDifference(sumAmounts(startValues), start) !== '0' || amountDifference(sumAmounts(endValues), end) !== '0') return null
  const steps: WaterfallStep[] = [{ amount: start, from: '0', to: start }]
  let running = start
  for (const [organizationId, deltas] of changes) {
    const amount = sumAmounts(deltas)
    const to = sumAmounts([running, amount])
    steps.push({ organizationId, amount, from: running, to })
    running = to
  }
  return [...steps, { amount: end, from: '0', to: end }]
}

export function waterfall(values: AggregateValue[], details: OrganizationValue[] | undefined, organizations: Map<string, string>, account: string, selectedMonth: string): Waterfall | null {
  const month = formatMonth(selectedMonth)
  const rows = values.filter((row) => row.account_key === account)
  const orgValues = (details ?? []).filter((row) => row.account_key === account)
  const end = amountAt(rows, month, VALUE_TYPE.ESTIMATE)
  const current = byLedger(orgValues, month, VALUE_TYPE.ESTIMATE)
  const plan = bridgeSteps(amountAt(rows, month, VALUE_TYPE.PLAN), end, byLedger(orgValues, month, VALUE_TYPE.PLAN), current, organizations)
  if (plan) return { basis: 'plan', steps: plan }
  const previousMonth = new Date(`${month}-01T00:00:00Z`)
  previousMonth.setUTCDate(0)
  const previous = formatMonth(previousMonth.toISOString())
  const steps = bridgeSteps(amountAt(rows, previous, VALUE_TYPE.ESTIMATE), end, byLedger(orgValues, previous, VALUE_TYPE.ESTIMATE), current, organizations)
  return steps ? { basis: 'previous-month', steps } : null
}
