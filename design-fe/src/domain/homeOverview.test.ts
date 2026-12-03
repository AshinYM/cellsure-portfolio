import { expect, test } from 'vitest'
import type { Aggregate, AggregateValue } from '../api/schema'
import { approvedMonthlyAmount, cumulativeAmounts, monthlyAmounts, waterfall } from './homeOverview'

const A = '제품매출'
const B = '판촉비'
const M = '2026-02'
const P = '2026-01'

const value = (period_month: string, value_type: string, approved_amount: string | null, account_key = A): AggregateValue =>
  ({ period_month, value_type, approved_amount, account_key, adjustment_amount: '99', total_amount: '999' })

const orgValue = (ledger_id: string, period_month: string, value_type: 'PLAN' | 'ESTIMATE', approved_amount: string, account_key = A) =>
  ({ ledger_id, period_month, value_type, approved_amount, account_key })

test('월별 막대는 선택 계정의 계획·실적·승인 추정을 쓰고 없는 값과 0을 구분한다', () => {
  const values = [value('2025-12', 'PLAN', '999'), value(P, 'PLAN', '100.20'), value(`${P}-01`, 'ESTIMATE', '-20'),
    value(M, 'ESTIMATE', '0'), value(M, 'PLAN', '999', B), value(M, 'ACTUAL', '888'), value('2026-04', 'PLAN', '50')]

  expect(monthlyAmounts(values, A, M)).toEqual([
    { month: P, plan: '100.20', actual: null, estimate: '-20' },
    { month: M, plan: null, actual: '888', estimate: '0' },
    { month: '2026-03', plan: null, actual: null, estimate: null },
    { month: '2026-04', plan: '50', actual: null, estimate: null },
  ])
})

test('월별 승인 값은 조직별 승인본의 실적과 추정을 더해 기준월에 실적만 있는 계정도 보여 준다', () => {
  const values = [value(P, 'PLAN', '100'), value(P, 'ACTUAL', '95'), value(P, 'ESTIMATE', '90'),
    value(M, 'PLAN', '100'), value(M, 'ACTUAL', '10500'), value('2026-03', 'ACTUAL', '40600'), value('2026-03', 'ESTIMATE', '-27650'), value('2026-04', 'ESTIMATE', '70')]

  const totals = monthlyAmounts(values, A, M).map(({ month, actual, estimate }) =>
    [month, approvedMonthlyAmount(actual, estimate)])

  expect(totals).toEqual([[P, '185'], [M, '10500'], ['2026-03', '12950'], ['2026-04', '70']])
})

test('누적은 기준월까지만 십진수 정밀도로 더하고 값이 있는 월 수를 각각 센다', () => {
  const values = [value(P, 'PLAN', '9007199254740992.01'), value(M, 'PLAN', '0.02'), value('2026-03', 'PLAN', '8'), value(M, 'ESTIMATE', '0')]
  const months = monthlyAmounts(values, A, M)

  expect(cumulativeAmounts(months, M)).toEqual({ plan: { amount: '9007199254740992.03', count: 2 }, outlook: { amount: '0', count: 1 } })
  expect(cumulativeAmounts(months, P).outlook).toEqual({ amount: null, count: 0 })
})

const organizations = new Map([['a', 'org-a'], ['b', 'org-b'], ['c', 'org-a']])

test('워터폴은 같은 조직의 원장을 묶고 계획에서 승인 추정까지 부호 있는 차이를 잇는다', () => {
  const values = [value(M, 'PLAN', '100.10'), value(M, 'ESTIMATE', '110.25')]
  const details: Aggregate['organization_values'] = [orgValue('a', M, 'PLAN', '50.1'), orgValue('b', M, 'PLAN', '40'), orgValue('c', M, 'PLAN', '10'),
    orgValue('a', M, 'ESTIMATE', '60.25'), orgValue('b', M, 'ESTIMATE', '30'), orgValue('c', M, 'ESTIMATE', '20'), orgValue('c', M, 'ESTIMATE', '500', B)]

  expect(waterfall(values, details, organizations, A, M)).toEqual({ basis: 'plan', steps: [
    { amount: '100.10', from: '0', to: '100.10' },
    { organizationId: 'org-a', amount: '20.15', from: '100.10', to: '120.25' },
    { organizationId: 'org-b', amount: '-10', from: '120.25', to: '110.25' },
    { amount: '110.25', from: '0', to: '110.25' },
  ] })
})

test('조직별 계획이 없으면 실제 직전월 승인 추정과 비교하고 중간 월을 건너뛰지 않는다', () => {
  const values = [value(P, 'ESTIMATE', '-5'), value(M, 'ESTIMATE', '5'), value('2026-04', 'ESTIMATE', '5')]
  const details = [orgValue('a', P, 'ESTIMATE', '-5'), orgValue('a', M, 'ESTIMATE', '5'), orgValue('a', '2026-04', 'ESTIMATE', '5')]

  expect(waterfall(values, details, organizations, A, M)).toEqual({ basis: 'previous-month', steps: [
    { amount: '-5', from: '0', to: '-5' },
    { organizationId: 'org-a', amount: '10', from: '-5', to: '5' },
    { amount: '5', from: '0', to: '5' },
  ] })
  expect(waterfall(values, details, organizations, A, '2026-04')).toBeNull()
})

test('워터폴은 1월이면 작년 12월을 쓰고 조직 값이 빠지거나 전사 합계와 다르면 빈 상태를 돌려준다', () => {
  const dec = '2025-12'
  const values = [value(dec, 'ESTIMATE', '0'), value(P, 'ESTIMATE', '5')]
  const start = orgValue('a', dec, 'ESTIMATE', '0')
  const end = orgValue('a', P, 'ESTIMATE', '5')

  expect(waterfall(values, [start, end], organizations, A, P)?.basis).toBe('previous-month')
  expect(waterfall(values, undefined, organizations, A, P)).toBeNull()
  expect(waterfall(values, [end], organizations, A, P)).toBeNull()
  expect(waterfall(values, [start, end, orgValue('b', P, 'ESTIMATE', '0')], organizations, A, P)).toBeNull()
  expect(waterfall(values, [start, { ...end, approved_amount: '4' }], organizations, A, P)).toBeNull()
  expect(waterfall(values, [start, end], new Map(), A, P)).toBeNull()
})

test('누적은 실적 전용 월과 실적·추정 혼합 월을 합해 월 수를 한 번씩 센다', () => {
  const values = [value(P, 'ACTUAL', '90'), value(M, 'ACTUAL', '0.05'), value(M, 'ESTIMATE', '110.15')]
  const months = monthlyAmounts(values, A, M)

  expect(months[0]).toMatchObject({ actual: '90', estimate: null })
  expect(cumulativeAmounts(months, M)).toMatchObject({ outlook: { amount: '200.2', count: 2 } })
})
