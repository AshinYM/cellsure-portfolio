import { screen, within } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { api } from '../api/endpoints'
import type { ConsolidatedAggregate, ConsolidatedValue } from '../api/schema'
import { renderApp } from '../test/app'

const v = (month: string, account: string, type: string, amount: string): ConsolidatedValue => ({
  period_month: `2026-${month}-01`, account_key: account, value_type: type, separate_amount: amount, subsidiary_amount: null, consolidated_amount: amount,
})

afterEach(() => vi.restoreAllMocks())

test('업무 홈 맨 위에 전사 연간 손익 전망(매출·영업비용·영업이익)과 손익 브리지를 보인다', async () => {
  const values = [
    v('01', '매출액', 'PLAN', '1000'), v('01', '매출액', 'ACTUAL', '1100'),
    v('01', '영업비용', 'PLAN', '700'), v('01', '영업비용', 'ACTUAL', '650'),
    v('01', '영업이익', 'PLAN', '300'), v('01', '영업이익', 'ACTUAL', '450'),
  ]
  vi.spyOn(api, 'consolidated').mockResolvedValue({ used_versions: [], values, intercompany_elimination_applied: false } as ConsolidatedAggregate)
  renderApp('/home')

  const pl = await screen.findByRole('region', { name: /연간 손익 전망/ })
  const profit = await within(pl).findByRole('group', { name: '연간 영업이익' })
  expect(within(profit).getByText('450')).toBeTruthy()
  expect(within(profit).getByText(/계획 대비 \+150/)).toBeTruthy()
  expect(within(pl).getByRole('img', { name: /손익 브리지/ })).toBeTruthy()
})

test('영업이익 계정이 아직 없으면 브리지 대신 안내를 보인다', async () => {
  vi.spyOn(api, 'consolidated').mockResolvedValue({ used_versions: [], values: [v('01', '매출액', 'ACTUAL', '1100')], intercompany_elimination_applied: false } as ConsolidatedAggregate)
  renderApp('/home')

  const pl = await screen.findByRole('region', { name: /연간 손익 전망/ })
  expect(await within(pl).findByText(/영업이익 계정이 아직 없습니다/)).toBeTruthy()
})

test('연간 손익 총액 본체는 경고색으로 칠하지 않고 계획 대비 증감에만 계정별 의미색을 적용한다', async () => {
  const values = [
    v('01', '매출액', 'PLAN', '1000'), v('01', '매출액', 'ACTUAL', '900'),
    v('01', '영업비용', 'PLAN', '700'), v('01', '영업비용', 'ACTUAL', '650'),
    v('01', '영업이익', 'PLAN', '300'), v('01', '영업이익', 'ACTUAL', '250'),
  ]
  vi.spyOn(api, 'consolidated').mockResolvedValue({ used_versions: [], values, intercompany_elimination_applied: false } as ConsolidatedAggregate)
  renderApp('/home')

  const pl = await screen.findByRole('region', { name: /연간 손익 전망/ })
  const revenue = await within(pl).findByRole('group', { name: '연간 매출' })
  const cost = within(pl).getByRole('group', { name: '연간 영업비용' })
  const profit = within(pl).getByRole('group', { name: '연간 영업이익' })

  expect(revenue.getAttribute('data-tone')).toBeNull()
  expect(cost.getAttribute('data-tone')).toBeNull()
  expect(profit.getAttribute('data-tone')).toBeNull()
  expect(within(revenue).getByText('계획 대비 △100').classList.contains('delta-bad')).toBe(true)
  expect(within(cost).getByText('계획 대비 △50').classList.contains('delta-good')).toBe(true)
  expect(within(profit).getByText('계획 대비 △50').classList.contains('delta-bad')).toBe(true)
})
