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

/** 승인 별도 집계의 10월 값은 미승인 갭을 반영한 월간 원인 값과 의도적으로 다르다. */
function consolidated(skip: string[] = [], octoberCostActual = 17000000): ConsolidatedAggregate {
  const months = Array.from({ length: 10 }, (_, index) => String(index + 1).padStart(2, '0'))
  const values = months.flatMap((month, index) => {
    const prior = [['매출액', 'ACTUAL', 36000000], ['영업비용', 'ACTUAL', 28000000]] as const
    const rows: [string, string, number][] = index === 9
      ? [['매출액', 'PLAN', 38550000], ['영업비용', 'PLAN', 30000000],
        ['매출액', 'ACTUAL', 23000000], ['영업비용', 'ACTUAL', octoberCostActual],
        ['매출액', 'ESTIMATE', 20000000], ['영업비용', 'ESTIMATE', 14000000]]
      : [['매출액', 'PLAN', 38000000 + index * 10000], ['영업비용', 'PLAN', 30000000],
        ['매출액', 'ACTUAL', 37900000 + index * 10000], ['영업비용', 'ACTUAL', 30000000],
        ['매출액', 'ESTIMATE', 9000000]]
    const monthlyValues = (year: number, amounts: readonly (readonly [string, string, number])[]) => {
      const period = `${year}-${month}-01`
      return amounts.filter(([account, type]) => !skip.includes(`${account}|${type}|${period}`)).map(([account_key, value_type, amount]) => ({
        period_month: period, account_key, value_type, separate_amount: String(amount),
        subsidiary_amount: '900000', consolidated_amount: String(amount + 900000),
      }))
    }
    return [...monthlyValues(2025, prior), ...monthlyValues(2026, rows)]
  })
  return { used_versions: [], values, intercompany_elimination_applied: false }
}

const rowValues = (container: HTMLElement, label: string) => {
  const row = within(container).getByRole('rowheader', { name: label }).closest('tr')!
  return within(row).getAllByRole('cell').map(cell => cell.textContent)
}

const cellOf = (container: HTMLElement, label: string, column: number) =>
  within(within(container).getByRole('rowheader', { name: label }).closest('tr')!).getAllByRole('cell')[column]

function showLive(totals = consolidated()) {
  const read = vi.spyOn(api, 'monthlyCauses').mockResolvedValue(monthlyCausesOctober)
  vi.spyOn(api, 'consolidated').mockResolvedValue(totals)
  renderApp('/insights')
  return read
}

test('월간 요약은 승인 집계의 헤드라인과 세 지표의 당월·누계를 표시한다', async () => {
  const read = showLive()
  const summary = within(await screen.findByRole('region', { name: '월간 요약' }))
  expect(read).toHaveBeenCalledWith('cycle-2026-11')
  expect(screen.getByText('2026년 10월 마감')).toBeTruthy()
  expect(screen.getByText('원장 데이터')).toBeTruthy()
  expect(screen.queryByText('합성 데이터')).toBeNull()
  expect(screen.queryByRole('combobox', { name: '조직' })).toBeNull()
  expect(summary.getByRole('heading', { name: '10월 영업이익 12,000,000, 계획 대비 140.4% 달성' })).toBeTruthy()
  expect(summary.getByText(/승인 집계 기준/)).toBeTruthy()
  const table = summary.getByRole('table', { name: '지표별 계획 대비 실적' })
  expect(rowValues(table, '매출')).toEqual(['38,550,000', '43,000,000', '+4,450,000', '111.5%'])
  expect(rowValues(table, '영업비용')).toEqual(['30,000,000', '31,000,000', '+1,000,000', '103.3%'])
  expect(rowValues(table, '영업이익')).toEqual(['8,550,000', '12,000,000', '+3,450,000', '140.4%'])
  expect(summary.getByText(/영업비용의 집행률/)).toBeTruthy()
  fireEvent.click(summary.getByRole('button', { name: '누계' }))
  expect(rowValues(table, '매출')).toEqual(['380,910,000', '384,460,000', '+3,550,000', '100.9%'])
  expect(rowValues(table, '영업비용')).toEqual(['300,000,000', '301,000,000', '+1,000,000', '100.3%'])
  expect(rowValues(table, '영업이익')).toEqual(['80,910,000', '83,460,000', '+2,550,000', '103.2%'])
})

test('회색 요약은 매출과 비용의 연결별 영업이익 영향을 따로 합산해 각각 최대 원인을 고른다', async () => {
  showLive()
  const notes = await screen.findByLabelText('월간 원인 요약')
  expect(notes.textContent).toContain('매출단말 경쟁 판촉 · 영업이익 영향 +2,800,000')
  expect(notes.textContent).toContain('영업비용단말 경쟁 판촉 · 영업이익 영향 △5,400,000')
})

test('전년 당월과 누계 및 올해 직전 두 완결 분기를 승인 실적으로 비교한다', async () => {
  showLive()
  const yoy = await screen.findByRole('region', { name: '전년 동기 대비' })
  expect(rowValues(yoy, '영업이익')).toEqual(['+50.0%', '+4.3%'])
  const quarter = screen.getByRole('region', { name: '직전 분기 대비' })
  expect(within(quarter).getByRole('columnheader', { name: '3분기' })).toBeTruthy()
  expect(within(quarter).getByRole('columnheader', { name: '2분기 대비' })).toBeTruthy()
  expect(rowValues(quarter, '영업이익')).toEqual(['23,910,000', '+0.4%'])
})

test('전년 동기의 승인 실적이 빠지면 전년 비교 박스만 숨긴다', async () => {
  showLive(consolidated(['영업비용|ACTUAL|2025-01-01']))
  expect(await screen.findByRole('region', { name: '직전 분기 대비' })).toBeTruthy()
  expect(screen.queryByRole('region', { name: '전년 동기 대비' })).toBeNull()
})

test('공통 원인만 고르면 여러 조직에 걸친 원인과 연결된 조직·계정을 보여 준다', async () => {
  showLive()
  fireEvent.click(await screen.findByRole('button', { name: '공통 원인' }))
  const flow = within(screen.getByRole('group', { name: '원인 · 조직 · 계정 연결' }))
  expect(flow.getAllByRole('button').map(node => node.getAttribute('aria-label'))).toEqual([
    '단말 경쟁 판촉 △2,600,000', '이동통신사업부 +600,000', '마케팅본부 △3,200,000', 'Data기본료 +2,800,000', '고객기변지원금 △2,200,000', '판매촉진비 △3,200,000',
  ])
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
    '검수 지연 이연 기업사업부 · 솔루션판매용역비+900,000', '조기 개통 매출 기업사업부 · 회선임대+500,000', '정산 이연 이동통신사업부 · 고객유지수수료+400,000',
  ])
  expect(deferred.getByText('+1,800,000')).toBeTruthy()
})

test('소명이 없는 칸과 분석에 쓴 칸 수를 함께 보여 준다', async () => {
  showLive()
  const missing = within(await screen.findByRole('region', { name: '소명 없는 칸' }))
  expect(missing.getAllByRole('listitem').map(row => row.textContent)).toEqual([
    '이동통신사업부 · 음성기본료+10,000', '기업사업부 · 폰빌/인증△10,000',
  ])
  const overview = within(screen.getByRole('region', { name: '영업이익 변동 요인' }))
  expect(overview.getByText(/승인 칸 32 · 덮어쓴 칸 4 기준/)).toBeTruthy()
  expect(within(screen.getByRole('region', { name: '월간 요약' })).queryByText(/덮어쓴 칸/)).toBeNull()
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
  expect(await screen.findByRole('region', { name: '월간 요약' })).toBeTruthy()
  expect(screen.getByRole('button', { name: '합성 예시 보기' })).toBeTruthy()
})

test('세 추이 탭은 승인 집계로 전환하고 분석월에만 실적과 추정을 합한다', async () => {
  showLive()
  expect(await screen.findByRole('heading', { name: '월별 영업이익 추이' })).toBeTruthy()
  const detail = within(screen.getByRole('region', { name: '선택한 월 상세' }))
  expect(detail.getByRole('heading', { name: '2026년 10월' })).toBeTruthy()
  expect(detail.getByText('8,550,000')).toBeTruthy()
  expect(detail.getByText('12,000,000')).toBeTruthy()
  expect(detail.queryByText('6,550,000')).toBeNull()
  const buttons = within(screen.getByRole('group', { name: '지표' }))
  expect(buttons.getAllByRole('button').every(button => !(button as HTMLButtonElement).disabled && !button.title)).toBe(true)
  fireEvent.click(buttons.getByRole('button', { name: '매출' }))
  expect(detail.getByText('43,000,000')).toBeTruthy()
  fireEvent.click(buttons.getByRole('button', { name: '영업비용' }))
  expect(detail.getByText('31,000,000')).toBeTruthy()
  fireEvent.click(buttons.getByRole('button', { name: '영업이익' }))
  fireEvent.click(screen.getByRole('button', { name: '2026년 1월 보기' }))
  expect(detail.getByText('8,000,000')).toBeTruthy()
  expect(detail.getByText('7,900,000')).toBeTruthy()
  expect(screen.queryByRole('button', { name: '2026년 11월 보기' })).toBeNull()
})

test('월간 요약의 계획 대비 증감은 좋고 나쁨이 아니라 부호로 색을 정한다', async () => {
  showLive()
  const positive = within(await screen.findByRole('region', { name: '월간 요약' })).getByRole('table', { name: '지표별 계획 대비 실적' })
  expect(cellOf(positive, '영업비용', 2).className).toBe('gain')
  expect(cellOf(positive, '영업비용', 3).className).toContain('loss')
  cleanup()
  showLive(consolidated([], 9000000))
  const negative = within(await screen.findByRole('region', { name: '월간 요약' })).getByRole('table', { name: '지표별 계획 대비 실적' })
  expect(cellOf(negative, '영업비용', 2).textContent).toBe('△7,000,000')
  expect(cellOf(negative, '영업비용', 2).className).toBe('loss')
})

test('당월 추정이 한쪽에만 있어도 월 전체 매출과 비용의 차이로 영업이익을 계산한다', async () => {
  showLive(consolidated(['영업비용|ESTIMATE|2026-10-01']))
  const summary = within(await screen.findByRole('region', { name: '월간 요약' }))
  expect(rowValues(summary.getByRole('table', { name: '지표별 계획 대비 실적' }), '영업이익')[1]).toBe('26,000,000')
  const detail = within(screen.getByRole('region', { name: '선택한 월 상세' }))
  expect(detail.getByText('26,000,000')).toBeTruthy()
})

test('한 지표의 월 전체 실적이 빠지면 나머지 월을 표시하고 해당 월과 누계는 미집계로 남긴다', async () => {
  showLive(consolidated(['영업비용|ACTUAL|2026-03-01']))
  expect(await screen.findByRole('heading', { name: '월별 영업이익 추이' })).toBeTruthy()
  const plot = screen.getByRole('group', { name: '월별 계획과 실적 추이' })
  expect(plot.querySelectorAll('.monthly-actual-line')).toHaveLength(2)
  expect(plot.querySelectorAll('.monthly-actual-point')).toHaveLength(9)
  fireEvent.click(within(plot).getByRole('button', { name: '2026년 3월 보기' }))
  const detail = within(screen.getByRole('region', { name: '선택한 월 상세' }))
  expect(detail.getAllByText('—')).toHaveLength(4)
  const summary = within(screen.getByRole('region', { name: '월간 요약' }))
  fireEvent.click(summary.getByRole('button', { name: '누계' }))
  expect(rowValues(summary.getByRole('table', { name: '지표별 계획 대비 실적' }), '영업이익')[1]).toBe('—')
})

test('원인별 영향 경로는 같은 원인·조직을 선 하나로 합치고 제목은 짧게 둔다', async () => {
  showLive()
  const card = await screen.findByRole('region', { name: '원인별 영향 경로' })
  expect(within(card).getByText(/무엇이 어느 조직의 어떤 계정을 움직였는지 영업이익 영향 기준으로 봅니다/)).toBeTruthy()

  const flow = within(card).getByRole('group', { name: '원인 · 조직 · 계정 연결' })
  const pairs = new Set(monthlyCausesOctober.causes.flatMap(cause => cause.links.map(link => `${cause.cause_id}|${link.org_id}`)))
  expect(flow.querySelectorAll('path[data-edge="cause-org"]')).toHaveLength(pairs.size)
})

test('원인별 영향 경로의 금액 라벨은 노드 뒤에 그려 박스에 가려지지 않는다', async () => {
  showLive()
  const flow = await screen.findByRole('group', { name: '원인 · 조직 · 계정 연결' })
  const nodes = flow.querySelectorAll('.monthly-node')
  const labels = flow.querySelectorAll('.monthly-link-label')
  expect(labels.length).toBeGreaterThan(0)
  expect(nodes[nodes.length - 1].compareDocumentPosition(labels[0]) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
})

test('영업이익 변동 요인은 계획에서 계정별 증감을 거쳐 실적으로 닫히고 막대마다 금액을 적는다', async () => {
  showLive()
  const card = within(await screen.findByRole('region', { name: '영업이익 변동 요인' }))
  const plot = card.getByRole('group', { name: '계획에서 실적까지 영업이익 변동' })
  expect([...plot.querySelectorAll('text')].map(text => text.textContent)).toEqual([
    '총 순차이 △2,000,000 (△23.4%)',
    '8,550,000', '계획', '△3,200,000', '판매촉진비', '+2,800,000', 'Data기본료', '△2,200,000', '고객기변지원금',
    '+2,000,000', 'Biz Data', '△1,400,000', '기타', '6,550,000', '실적',
  ])
  expect(plot.querySelectorAll('.monthly-bridge-link')).toHaveLength(6)
  expect(card.getByRole('link', { name: '원인 경로 보기' }).getAttribute('href')).toBe('#monthly-cause-map')
  expect(screen.queryByRole('button', { name: /영업일수 보정/ })).toBeNull()
})

test('조직·계정별 손익 차이는 칸마다 실적과 갭을 보이고 중요성 미만 칸은 기타 한 줄로 묶는다', async () => {
  showLive()
  const table = await screen.findByRole('table', { name: '조직·계정별 손익 차이' })
  expect(rowValues(table, '마케팅본부 · 판매촉진비')).toEqual(['7,200,000', '△3,200,000', '△80.0%'])
  expect(rowValues(table, '기업사업부 · 솔루션판매용역비')).toEqual(['2,100,000', '+900,000', '+30.0%'])
  expect(within(table).getAllByRole('rowheader')).toHaveLength(11)
  expect(rowValues(table, '기타 2개 조직·계정 (중요성 미만 합계)')).toEqual(['—', '0', '—'])
  expect(screen.getByText(/중요성 기준\(영향 100,000 또는 ±3% 이상\) 항목 강조/)).toBeTruthy()
})

test('조직·계정 줄에 마우스를 올리면 그 칸이 들어간 워터폴 막대만 진하게 두고 나머지 요인 막대는 흐리게 한다', async () => {
  showLive()
  const table = await screen.findByRole('table', { name: '조직·계정별 손익 차이' })
  const plot = screen.getByRole('group', { name: '계획에서 실적까지 영업이익 변동' })
  const highlighted = () => [...plot.querySelectorAll('.monthly-bridge-step.on')].map(step => step.querySelector('text:last-of-type')?.textContent)
  const row = (label: string) => within(table).getByRole('rowheader', { name: label }).closest('tr')!
  expect(plot.classList.contains('has-active')).toBe(false)
  fireEvent.mouseEnter(row('이동통신사업부 · Data기본료'))
  expect(plot.classList.contains('has-active')).toBe(true)
  expect(highlighted()).toEqual(['Data기본료'])
  fireEvent.mouseEnter(row('기업사업부 · 회선임대'))
  expect(highlighted()).toEqual(['기타'])
  fireEvent.focus(row('기타 2개 조직·계정 (중요성 미만 합계)'))
  expect(highlighted()).toEqual(['기타'])
  fireEvent.mouseLeave(row('기타 2개 조직·계정 (중요성 미만 합계)'))
  expect(plot.classList.contains('has-active')).toBe(false)
})
