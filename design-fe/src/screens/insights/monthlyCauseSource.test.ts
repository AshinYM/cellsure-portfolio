import { expect, test } from 'vitest'
import type { MonthlyCausesData } from '../../api/monthlyCauses'
import { monthlyCausesOctober } from '../../test/monthlyCauses'
import { cellGaps, OTHER_STEP, profitBridge } from './monthlyCauseSource'

test('영업이익 변동 요인은 영향이 큰 계정 4개와 나머지 기타로 계획에서 실적까지 닫힌다', () => {
  const bridge = profitBridge(monthlyCausesOctober)
  expect(bridge.plan).toBe(8550000)
  expect(bridge.actual).toBe(6550000)
  expect(bridge.steps).toEqual([
    { id: '판매촉진비', label: '판매촉진비', impact: -3200000 },
    { id: 'Data기본료', label: 'Data기본료', impact: 2800000 },
    { id: '고객기변지원금', label: '고객기변지원금', impact: -2200000 },
    { id: 'Biz Data', label: 'Biz Data', impact: 2000000 },
    { id: OTHER_STEP, label: '기타', impact: -1400000 },
  ])
  expect(bridge.plan + bridge.steps.reduce((sum, step) => sum + step.impact, 0)).toBe(bridge.actual)
})

test('계정이 적으면 모두 보이고 소명 없는 차이만 기타로 넣는다', () => {
  const data: MonthlyCausesData = {
    ...monthlyCausesOctober,
    operating_profit: { base_amount: 1000, curr_amount: 750, profit_impact: -250 },
    accounts: [{ id: 'a', name: '광고비', profit_impact: -300 }, { id: 'b', name: '매출', profit_impact: 0 }],
  }
  expect(profitBridge(data).steps).toEqual([{ id: 'a', label: '광고비', impact: -300 }, { id: OTHER_STEP, label: '기타', impact: 50 }])
})

test('조직·계정 차이는 같은 칸을 한 번만 쓰고 원인별 몫을 더하며 소명 없는 칸도 포함한다', () => {
  const base = monthlyCausesOctober.causes[0]
  const shared = base.links[2]
  const data: MonthlyCausesData = {
    ...monthlyCausesOctober,
    causes: [
      { ...base, links: [{ ...shared, profit_impact: -2000000 }] },
      { ...base, cause_id: 'CL_X', links: [{ ...shared, profit_impact: -1200000 }] },
    ],
    unexplained: [
      { org_id: '1', org_name: '이동통신사업부', account_code: '음성기본료', account_name: '음성기본료', sheet_type: 'REVENUE', profit_impact: 150000 },
      { org_id: '2', org_name: '기업사업부', account_code: '폰빌/인증', account_name: null, sheet_type: 'REVENUE', profit_impact: -10000 },
    ],
  }
  const { rows, other } = cellGaps(data)
  expect(rows).toEqual([
    { org: '마케팅본부', account: '판매촉진비', actual: 7200000, impact: -3200000, rate: -80, step: '판매촉진비' },
    { org: '이동통신사업부', account: '음성기본료', actual: null, impact: 150000, rate: null, step: OTHER_STEP },
  ])
  expect(other).toEqual({ count: 1, impact: -10000 })
})

test('금액이 작아도 상대 갭이 3% 이상이면 중요 항목으로 남긴다', () => {
  const link = { ...monthlyCausesOctober.causes[0].links[0], cell_base_amount: 1000000, cell_curr_amount: 1030000, profit_impact: 30000 }
  const small = { ...link, account_code: '소액', account_name: '소액', cell_curr_amount: 1020000, profit_impact: 20000 }
  const data: MonthlyCausesData = { ...monthlyCausesOctober, causes: [{ ...monthlyCausesOctober.causes[0], links: [link, small] }], unexplained: [] }
  const { rows, other } = cellGaps(data)
  expect(rows.map(row => [row.account, row.rate])).toEqual([['Data기본료', 3]])
  expect(other).toEqual({ count: 1, impact: 20000 })
})

test('원장 응답의 칸은 모두 중요성 기준을 넘고 합계가 영업이익 차이와 같다', () => {
  const { rows, other } = cellGaps(monthlyCausesOctober)
  expect(rows).toHaveLength(10)
  expect(rows[0]).toEqual({ org: '마케팅본부', account: '판매촉진비', actual: 7200000, impact: -3200000, rate: -80, step: '판매촉진비' })
  expect(rows.map(row => row.step)).toEqual(['판매촉진비', 'Data기본료', '고객기변지원금', 'Biz Data', OTHER_STEP, OTHER_STEP, OTHER_STEP, OTHER_STEP, OTHER_STEP, OTHER_STEP])
  expect(other).toEqual({ count: 2, impact: 0 })
  expect(rows.reduce((sum, row) => sum + row.impact, 0) + other!.impact).toBe(monthlyCausesOctober.operating_profit.profit_impact)
})
