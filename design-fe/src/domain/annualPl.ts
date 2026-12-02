import type { ConsolidatedValue } from '../api/schema'
import { VALUE_TYPE } from './codes'
import type { Waterfall } from './homeOverview'
import { sumDecimals } from './sheet'

/** BE 연결 합산의 연결PL 계정(ConsolidatedService). 영업이익은 BE가 매출액 − 영업비용으로 준다 */
export const PL_ACCOUNT = { REVENUE: '매출액', COST: '영업비용', PROFIT: '영업이익' } as const

export type PlLine = { plan: string | null; outlook: string | null; gap: string | null }
export type AnnualPl = { revenue: PlLine; cost: PlLine; profit: PlLine }

const negate = (value: string) => (value.startsWith('-') ? value.slice(1) : `-${value}`)

/** 한 계정의 연간 계획과 전망. 전망은 달마다 실적이 있으면 실적, 없으면 추정(같은 달을 두 번 더하지 않는다). */
function lineOf(values: readonly ConsolidatedValue[], account: string, year: number): PlLine {
  const rows = values.filter((v) => v.account_key === account && v.period_month.startsWith(`${year}-`) && v.consolidated_amount != null)
  const amountsOf = (type: string) => new Map(rows.filter((v) => v.value_type === type).map((v) => [v.period_month, v.consolidated_amount!]))
  const actual = amountsOf(VALUE_TYPE.ACTUAL)
  const estimate = amountsOf(VALUE_TYPE.ESTIMATE)
  const months = [...new Set([...actual.keys(), ...estimate.keys()])]
  const plan = sumDecimals([...amountsOf(VALUE_TYPE.PLAN).values()])
  const outlook = sumDecimals(months.map((month) => actual.get(month) ?? estimate.get(month)!))
  return { plan, outlook, gap: plan != null && outlook != null ? sumDecimals([outlook, negate(plan)]) : null }
}

/** 전사 연간 손익 전망(12/1 멘토 피드백: "그래서 올해 연간 얼마를 버는가"). 화면은 BE 값을 더하기만 하고 새 계정을 만들지 않는다. */
export function annualPl(values: readonly ConsolidatedValue[], year: number): AnnualPl {
  return { revenue: lineOf(values, PL_ACCOUNT.REVENUE, year), cost: lineOf(values, PL_ACCOUNT.COST, year), profit: lineOf(values, PL_ACCOUNT.PROFIT, year) }
}

/** 손익 브리지(워터폴): 연간 매출 → −영업비용 → 연간 영업이익. 셋 중 하나라도 없으면 그리지 않는다. */
export function plBridge({ revenue, cost, profit }: AnnualPl): Waterfall['steps'] | null {
  if (revenue.outlook == null || cost.outlook == null || profit.outlook == null) return null
  return [
    { amount: revenue.outlook, from: '0', to: revenue.outlook },
    { amount: negate(cost.outlook), from: revenue.outlook, to: profit.outlook, organizationId: 'cost' },
    { amount: profit.outlook, from: '0', to: profit.outlook },
  ]
}
