import { expect, test } from 'vitest'
import type { ConsolidatedValue } from '../api/schema'
import { annualPl, plBridge } from './annualPl'

const v = (month: string, account: string, type: string, amount: string | null): ConsolidatedValue => ({
  period_month: `2026-${month}-01`, account_key: account, value_type: type, separate_amount: amount, subsidiary_amount: null, consolidated_amount: amount,
})

const values: ConsolidatedValue[] = [
  v('01', '매출액', 'PLAN', '100'), v('02', '매출액', 'PLAN', '100'),
  v('01', '매출액', 'ACTUAL', '90'), v('01', '매출액', 'ESTIMATE', '95'), v('02', '매출액', 'ESTIMATE', '120'),
  v('01', '영업비용', 'PLAN', '60'), v('02', '영업비용', 'PLAN', '60'),
  v('01', '영업비용', 'ACTUAL', '70'), v('02', '영업비용', 'ESTIMATE', '50'),
  v('01', '영업이익', 'PLAN', '40'), v('02', '영업이익', 'PLAN', '40'),
  v('01', '영업이익', 'ACTUAL', '20'), v('02', '영업이익', 'ESTIMATE', '70'),
  // 다른 해는 넣지 않는다.
  { ...v('01', '매출액', 'ACTUAL', '9999'), period_month: '2025-01-01' },
]

test('연간 전망은 달마다 실적이 있으면 실적, 없으면 추정을 쓰고 계획과 견준다', () => {
  expect(annualPl(values, 2026)).toEqual({
    revenue: { plan: '200', outlook: '210', gap: '10' },
    cost: { plan: '120', outlook: '120', gap: '0' },
    profit: { plan: '80', outlook: '90', gap: '10' },
  })
})

test('영업이익 계정이 없으면 화면에서 만들지 않고 null이다', () => {
  const withoutProfit = values.filter((value) => value.account_key !== '영업이익')
  expect(annualPl(withoutProfit, 2026).profit).toEqual({ plan: null, outlook: null, gap: null })
  expect(plBridge(annualPl(withoutProfit, 2026))).toBeNull()
})

test('손익 브리지는 매출 → −영업비용 → 영업이익이다', () => {
  expect(plBridge(annualPl(values, 2026))).toEqual([
    { amount: '210', from: '0', to: '210' },
    { amount: '-120', from: '210', to: '90', organizationId: 'cost' },
    { amount: '90', from: '0', to: '90' },
  ])
})
