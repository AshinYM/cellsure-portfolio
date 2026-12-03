import { cleanup, fireEvent, screen, within } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { api } from '../api/endpoints'
import type { ConsolidatedAggregate } from '../api/schema'
import { renderApp } from '../test/app'
import { monthlyCausesOctober } from '../test/monthlyCauses'

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

/** 1~10월 별도 금액(천원). 영업이익 = 매출액 △ 영업비용. 10월은 월간 원인 응답의 영업이익과 같다. */
function consolidated(skip?: string): ConsolidatedAggregate {
  const months = Array.from({ length: 10 }, (_, index) => `2026-${String(index + 1).padStart(2, '0')}-01`)
  const values = months.flatMap((period, index) => {
    const plan = index === 9 ? 8550000 : 8000000 + index * 10000
    const actual = 7900000 + index * 10000
    // 10월은 진행 중이라 조직마다 승인본 시점이 달라 ACTUAL과 ESTIMATE가 갈라진다(캠퍼스 응답과 같은 모양).
    const rows: [string, string, number][] = index === 9
      ? [['영업이익', 'PLAN', plan], ['영업이익', 'ACTUAL', 40600000], ['영업이익', 'ESTIMATE', -27650000]]
      : [['매출액', 'PLAN', plan + 30000000], ['영업비용', 'PLAN', 30000000], ['영업이익', 'PLAN', plan],
        ['매출액', 'ACTUAL', actual + 30000000], ['영업비용', 'ACTUAL', 30000000], ['영업이익', 'ACTUAL', actual]]
    return rows.filter(([account, type]) => `${account}|${type}|${period}` !== skip).map(([account_key, value_type, amount]) => ({
      period_month: period, account_key, value_type, separate_amount: String(amount), subsidiary_amount: null, consolidated_amount: String(amount),
    }))
  })
  return { used_versions: [], values, intercompany_elimination_applied: null }
}

function showLive(totals = consolidated()) {
  const read = vi.spyOn(api, 'monthlyCauses').mockResolvedValue(monthlyCausesOctober)
  vi.spyOn(api, 'consolidated').mockResolvedValue(totals)
  renderApp('/insights')
  return read
}

test('월간 리포트는 현재 회차의 월간 원인을 불러 영업이익 요약을 원장 데이터로 보여 준다', async () => {
  const read = showLive()
  const summary = within(await screen.findByRole('region', { name: '월간 요약' }))
  expect(read).toHaveBeenCalledWith('cycle-2026-11')
  expect(screen.getByText('2026년 10월 마감')).toBeTruthy()
  expect(screen.getByText('원장 데이터')).toBeTruthy()
  expect(screen.queryByText('합성 데이터')).toBeNull()
  expect(screen.queryByRole('combobox', { name: '조직' })).toBeNull()
  const metrics = within(summary.getByLabelText('영업이익 계획 대비 실적'))
  expect(metrics.getByText('8,550,000')).toBeTruthy()
  expect(metrics.getByText('6,550,000')).toBeTruthy()
  expect(metrics.getByText('△2,000,000')).toBeTruthy()
  const overview = within(screen.getByRole('region', { name: '조직별 영업이익 영향' }))
  expect(overview.getAllByRole('listitem').map(row => row.textContent)).toEqual([
    '마케팅본부△6,400,000', '기업사업부+3,400,000', '이동통신사업부+1,000,000',
  ])
})

test('공통 원인만 고르면 여러 조직에 걸친 원인과 연결된 조직·계정을 보여 준다', async () => {
  showLive()
  fireEvent.click(await screen.findByRole('button', { name: '공통 원인' }))
  const flow = within(screen.getByRole('group', { name: '원인 · 조직 · 계정 연결' }))
  expect(flow.getAllByRole('button').map(node => node.getAttribute('aria-label'))).toEqual(['단말 경쟁 판촉 △2,600,000'])
  const detail = within(screen.getByRole('region', { name: '선택한 원인 상세' }))
  expect(detail.getByText('공통 원인')).toBeTruthy()
  expect(detail.getAllByRole('listitem').map(row => row.textContent)).toEqual([
    '이동통신사업부 · Data기본료+2,800,000', '이동통신사업부 · 고객기변지원금△2,200,000', '마케팅본부 · 판매촉진비△3,200,000',
  ])
  expect(detail.getByText('근거 소명 3건')).toBeTruthy()
})

test('시점차 이연 원인은 태그가 아니라 성격 값으로 따로 모은다', async () => {
  showLive()
  const deferred = within(await screen.findByRole('region', { name: '시점차 이연 원인' }))
  expect(deferred.getAllByRole('listitem').map(row => row.textContent)).toEqual([
    '검수 지연 이연기업사업부 · 솔루션판매용역비+900,000', '조기 개통 매출기업사업부 · 회선임대+500,000', '정산 이연이동통신사업부 · 고객유지수수료+400,000',
  ])
  expect(deferred.getByText('+1,800,000')).toBeTruthy()
})

test('소명이 없는 칸과 분석에 쓴 칸 수를 함께 보여 준다', async () => {
  showLive()
  const missing = within(await screen.findByRole('region', { name: '소명 없는 칸' }))
  expect(missing.getAllByRole('listitem').map(row => row.textContent)).toEqual([
    '이동통신사업부 · 음성기본료+10,000', '기업사업부 · 폰빌/인증△10,000',
  ])
  expect(screen.getByText('승인 칸 32 · 덮어쓴 칸 4 기준')).toBeTruthy()
})

test('합성 예시 보기를 누르면 기존 합성 리포트로 바꾸고 다시 원장 데이터로 돌아온다', async () => {
  showLive()
  fireEvent.click(await screen.findByRole('button', { name: '합성 예시 보기' }))
  expect(screen.getByTestId('location').textContent).toBe('/insights?sample=1')
  expect(screen.getByText('합성 데이터')).toBeTruthy()
  expect(screen.getByRole('combobox', { name: '조직' })).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: '원장 데이터 보기' }))
  expect(await screen.findByText('원장 데이터')).toBeTruthy()
})

test('월간 원인을 불러오지 못하면 오류를 알리고 합성 예시로 갈 수 있다', async () => {
  vi.spyOn(api, 'monthlyCauses').mockRejectedValue(new Error('분석 서버 응답 없음'))
  vi.spyOn(api, 'consolidated').mockResolvedValue(consolidated())
  renderApp('/insights')
  expect(await screen.findByRole('alert')).toBeTruthy()
  expect(screen.getByRole('button', { name: '합성 예시 보기' })).toBeTruthy()
})

test('월별 영업이익 추이는 마감된 달은 승인 집계, 분석 월은 월간 원인 영업이익으로 그려 요약과 같다', async () => {
  showLive()
  expect(await screen.findByRole('heading', { name: '월별 영업이익 추이' })).toBeTruthy()
  const detail = within(screen.getByRole('region', { name: '선택한 월 상세' }))
  expect(detail.getByRole('heading', { name: '2026년 10월' })).toBeTruthy()
  expect(detail.getByText('8,550,000')).toBeTruthy()
  expect(detail.getByText('6,550,000')).toBeTruthy()
  expect(screen.queryByText('40,600,000')).toBeNull()
  expect(screen.getByRole('group', { name: '지표' }).querySelectorAll('button:not([disabled])')).toHaveLength(1)
  fireEvent.click(screen.getByRole('button', { name: '2026년 1월 보기' }))
  expect(detail.getByText('8,000,000')).toBeTruthy()
  expect(detail.getByText('7,900,000')).toBeTruthy()
  expect(screen.queryByRole('button', { name: '2026년 11월 보기' })).toBeNull()
})

test('집계 값이 빠진 달이 있으면 예시값으로 채우지 않고 추이를 그리지 않는다', async () => {
  showLive(consolidated('영업이익|ACTUAL|2026-03-01'))
  expect(await screen.findByText('승인된 집계 값이 모자라 추이를 그리지 않았습니다.')).toBeTruthy()
  expect(screen.queryByRole('group', { name: '월별 계획과 실적 추이' })).toBeNull()
})
