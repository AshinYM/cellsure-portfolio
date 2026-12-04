import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { api } from '../api/endpoints'
import { addReviewEvent, addVersion } from '../api/mock/db'
import { installMockServer } from '../api/mock/server'
import type { GapCell, Submission } from '../api/schema'
import { GAP_KIND, REVIEW_ACTION, WORKFLOW } from '../domain/codes'
import { approveCycleTargets } from '../test/cycles'
import { renderApp, versionId } from '../test/app'

const location = () => screen.getByTestId('location').textContent
const cellBar = () => screen.getByLabelText('셀 해석').textContent

beforeEach(() => vi.setSystemTime(new Date('2026-05-01T00:00:00+09:00')))
afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks() })

test('업무 홈은 열린 회차 월을 먼저 선택하고 조직별 누계를 제공한다', async () => {
  vi.setSystemTime(new Date('2026-06-30T15:10:00Z'))
  renderApp('/')

  const organizations = await screen.findByRole('table', { name: '조직별 누계' })
  expect((screen.getByRole('combobox', { name: '금액 기준월' }) as HTMLSelectElement).value).toBe('2026-11-01')
  expect(within(organizations).getByRole('rowheader', { name: 'ORG-A' })).toBeTruthy()
  fireEvent.change(screen.getByRole('combobox', { name: '조회 조직' }), { target: { value: 'org-a' } })
  expect(within(organizations).getAllByRole('rowheader').map((row) => row.textContent)).toEqual(['ORG-A'])
})

test('열린 회차가 없으면 마지막 마감월이 기본 기준월이다', async () => {
  const server = installMockServer()
  server.db.cycles = server.db.cycles.map((cycle) => ({ ...cycle, collection_cycle_status: 'CLOSED' }))
  renderApp('/home', 'u-p1', server)
  expect((await screen.findByRole<HTMLSelectElement>('combobox', { name: '금액 기준월' })).value).toBe('2026-11-01')
})

test('전체 승인 후에도 업무 홈의 회차 요약은 회차명, 마감일과 제출 상태만 보여준다', async () => {
  vi.setSystemTime(new Date('2026-11-09T15:01:00Z'))
  const server = installMockServer()
  server.db.cycles[0].collection_cycle_due_at = '2026-11-11T10:00:00+09:00'
  approveCycleTargets(server.db)
  renderApp('/home', 'u-p1', server)
  const summary = await screen.findByRole('region', { name: '회차 및 제출 현황' })
  expect(within(summary).getByRole('heading', { name: '2026년 11월 회차' })).toBeTruthy()
  expect(within(summary).getByText(/D-1/)).toBeTruthy()
  const statuses = await within(summary).findByRole('navigation', { name: '제출 상태' })
  expect(within(statuses).getByRole('link', { name: '미제출 0건' }).hasAttribute('data-tone')).toBe(false)
  expect(within(statuses).getByRole('link', { name: '검토 대기 0건' }).hasAttribute('data-tone')).toBe(false)
  expect(within(summary).queryByText('회차 마감')).toBeNull()
})

test('4월 회차는 1~3월 마감 실적과 4월 승인 진행률을 함께 보여준다', async () => {
  vi.setSystemTime(new Date('2026-12-04T09:00:00+09:00'))
  const server = installMockServer()
  const cycle = server.db.cycles[0]
  cycle.collection_cycle_collection_month = '2026-04-01'
  server.db.cycles.push(...[1, 2, 3].map((month) => ({
    ...cycle, collection_cycle_id: `closed-${month}`, collection_cycle_collection_month: `2026-0${month}-01`,
    collection_cycle_status: 'CLOSED' as const,
  })))
  const aggregates = api.aggregates
  const amount = (month: number, value_type: string, approved_amount: string) =>
    ({ period_month: `2026-0${month}`, account_key: '제품매출', value_type, approved_amount, adjustment_amount: null, total_amount: approved_amount })
  vi.spyOn(api, 'aggregates').mockImplementation(async (id) => ({
    ...await aggregates(id),
    organization_values: [
      { ledger_id: 'led-c', period_month: '2026-01', account_key: '제품매출', value_type: 'PLAN', approved_amount: '5001' },
      { ledger_id: 'led-c', period_month: '2026-04', account_key: '제품매출', value_type: 'PLAN', approved_amount: '5002' },
      { ledger_id: 'led-c', period_month: '2026-05', account_key: '제품매출', value_type: 'PLAN', approved_amount: '5012' },
      { ledger_id: 'led-c', period_month: '2026-03', account_key: '제품매출', value_type: 'ACTUAL', approved_amount: '6001' },
      { ledger_id: 'led-c', period_month: '2026-04', account_key: '판촉비', value_type: 'ACTUAL', approved_amount: '6002' },
      { ledger_id: 'led-c', period_month: '2026-04', account_key: '제품매출', value_type: 'ESTIMATE', approved_amount: '7001' },
      { ledger_id: 'led-c', period_month: '2026-05', account_key: '제품매출', value_type: 'ESTIMATE', approved_amount: '7002' },
    ],
    values: [amount(1, 'ACTUAL', '10'), amount(2, 'ACTUAL', '20'), amount(3, 'ACTUAL', '30'),
      amount(4, 'ACTUAL', '15'), amount(4, 'ESTIMATE', '40'), amount(4, 'PLAN', '70')],
  }))
  renderApp('/home', 'u-p1', server)

  expect((await screen.findByRole<HTMLSelectElement>('combobox', { name: '금액 기준월' })).value).toBe('2026-04-01')
  const monthly = await screen.findByRole('table', { name: '월별 계획·실적·승인 추정 금액 (천원)' })
  const actual = within(monthly).getByRole('rowheader', { name: '실적' }).closest('tr')!
  expect(within(actual).getAllByRole('cell').map((cell) => cell.textContent)).toEqual(['10', '20', '30', '15'])
  expect(within(monthly).getByText('55')).toBeTruthy()
  expect(within(await screen.findByRole('group', { name: '누적 실적·승인 추정' })).getByText('115')).toBeTruthy()
  expect(await screen.findAllByText(/이번 회차 승인 \d+\/\d+/)).not.toHaveLength(0)
  expect(within(screen.getByRole('group', { name: '승인 금액 (실적 + 추정)' })).getByText('55')).toBeTruthy()
  const org = within(screen.getByRole('table', { name: '조직별 누계' })).getByRole('rowheader', { name: 'ORG-C' }).closest('tr')!
  expect(within(org).getAllByRole('cell').slice(0, 4).map((cell) => cell.textContent?.replace(/\s/g, '')))
    .toEqual(['10,003', '6,001', '7,001', '2026년4월'])
  expect(screen.queryByRole('link', { name: '회차 마감' })).toBeNull()
})

/** ORG-A가 v3의 검토를 요청해 둔 상태로 만든다. */
function withReviewRequest() {
  const server = installMockServer()
  addReviewEvent(server.db, { versionId: versionId(server, 'led-a', 3), action: REVIEW_ACTION.SUBMIT, toStatus: WORKFLOW.PENDING, actorId: 'u-a1', at: '2026-11-08T09:00:00Z' })
  return server
}

function withComparablePlans() {
  const aggregate = api.aggregates
  vi.spyOn(api, 'aggregates').mockImplementation(async (id) => {
    const data = await aggregate(id)
    const estimates = data.values.filter(({ value_type, account_key }) => (value_type === 'ESTIMATE' || value_type === undefined) && account_key !== '(조회 실패)')
    const plans = estimates.filter((estimate) => !data.values.some((row) =>
      row.value_type === 'PLAN' && row.period_month === estimate.period_month && row.account_key === estimate.account_key))
    return { ...data, values: [...data.values, ...plans.map((row) => ({ ...row, value_type: 'PLAN', approved_amount: '1' }))] }
  })
}

test('경영기획 홈은 요약 지표 아래 계정 상세를 보여 주고 금액 기준월을 바꿀 수 있다', async () => {
  withComparablePlans()
  renderApp('/home?month=2026-05')
  const summary = await screen.findByRole('table', { name: '선택 월 계정 상세' })
  expect(location()).toBe('/home?month=2026-05')
  expect(within(summary).getByRole('columnheader', { name: '승인 추정' })).toBeTruthy()
  expect(within(summary).queryByRole('columnheader', { name: '실적' })).toBeNull()
  expect(within(summary).getAllByRole('rowheader').length).toBeLessThanOrEqual(5)
  const month = screen.getByLabelText('금액 기준월')
  fireEvent.change(month, { target: { value: '2026-04-01' } })
  const account = within(summary).getByRole('rowheader', { name: '외주용역비' }).closest('tr')!
  expect(within(account).getByText('640')).toBeTruthy()
  expect(screen.getByRole('group', { name: '승인 금액 (실적 + 추정)' }).compareDocumentPosition(summary) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
})

test('기준월 화살표는 제공된 월 사이에서만 이동하며 금액을 바로 갱신한다', async () => {
  withComparablePlans()
  renderApp('/home')
  await screen.findByRole('table', { name: '조직별 누계' })
  const month = screen.getByLabelText('금액 기준월') as HTMLSelectElement
  const prev = screen.getByRole('button', { name: '이전 기준월' }) as HTMLButtonElement
  const next = screen.getByRole('button', { name: '다음 기준월' }) as HTMLButtonElement
  expect(next.disabled).toBe(true)

  fireEvent.click(prev)
  expect(month.value).toBe(month.options[month.options.length - 2].value)
  fireEvent.click(next)
  expect(month.value).toBe(month.options[month.options.length - 1].value)
  fireEvent.change(month, { target: { value: month.options[0].value } })
  expect(month.value).toBe(month.options[0].value)
  expect(prev.disabled).toBe(true)
  expect(within(await screen.findByRole('table', { name: '선택 월 계정 상세' })).getByText('640')).toBeTruthy()
})

test('엑셀을 놓을 때 파일 선택을 확인하고 파일이 없는 드롭은 선행 선택을 유지한다', async () => {
  renderApp('/upload?ledger=led-a', 'u-a1')
  const input = await screen.findByLabelText('회신 파일')
  const target = input.closest('label')!
  const file = new File(['가상'], '회신.xlsx')
  fireEvent.dragOver(target, { dataTransfer: { types: ['Files'] } })
  expect(screen.getByText('놓아서 파일 선택')).toBeTruthy()
  fireEvent.drop(target, { dataTransfer: { files: [file] } })
  expect(screen.getByRole('status', { name: '파일 선택' }).textContent).toContain('회신.xlsx')
  fireEvent.drop(target, { dataTransfer: { files: [] } })
  expect(screen.getByRole('status', { name: '파일 선택' }).textContent).toContain('회신.xlsx')
})

test('업무 홈은 계획과 가장 크게 벌어진 칸을 보이고, 누르면 그 칸이 선택된 검토 화면이 열린다', async () => {
  renderApp('/home?month=2026-05')

  const top = await screen.findByRole('region', { name: '계획 대비 큰 차이' })
  const first = within(top).getByRole('link', { name: /지급수수료/ })
  const gap = first.closest('tr')!
  expect(gap.textContent).toMatch(/2026-05.*200.*260.*\+60/)
  expect(within(gap).getByText('+60').classList.contains('delta-bad')).toBe(true)
  expect(gap.querySelector<HTMLElement>('.gap-magnitude')?.style.inlineSize).toBe('100%')

  fireEvent.click(first)
  await screen.findByText(/가운데/)
  expect(cellBar()).toContain('F2')
  expect(cellBar()).toContain('계획 200')
})

test('업무 홈 계획 대비 큰 차이는 개수를 자르지 않고 그 달의 갭을 모두 보인다', async () => {
  const original = api.gapAnalysis
  vi.spyOn(api, 'gapAnalysis').mockImplementation(async (params) => {
    const data = await original(params)
    const planIds = new Set(data.comparisons.filter((c) => c.gap_comparison_comparison_kind === GAP_KIND.PLAN).map((c) => c.gap_comparison_id))
    const cellOf = (id: string | null) => data.cells.find((c) => c.cell_value_id === id)
    const gap = data.gaps.find((g) => g.gap_cell_exceeds_threshold && planIds.has(g.gap_comparison_id)
      && cellOf(g.current_cell_value_id)?.cell_value_period_start?.startsWith('2026-05'))!
    const copies = Array.from({ length: 7 }, (_, i) => `cell-copy-${i}`)
    return {
      ...data,
      cells: [...data.cells, ...copies.map((id) => ({ ...cellOf(gap.current_cell_value_id)!, cell_value_id: id }))],
      gaps: [...data.gaps, ...copies.map((id) => ({ ...gap, gap_cell_id: `gap-${id}`, current_cell_value_id: id }))],
    }
  })
  renderApp('/home?month=2026-05')

  const table = await screen.findByRole('table', { name: '계획 대비 큰 차이' })

  expect(within(table).getAllByRole('row').length - 1).toBeGreaterThanOrEqual(8)
})

test('경영기획 홈은 전사 추정과 계획 대비 갭을 같은 기준월로 바꾼다', async () => {
  withComparablePlans()
  renderApp('/home?month=2026-05')
  const forecast = await screen.findByRole('table', { name: '선택 월 계정 상세' })
  const gaps = await screen.findByRole('table', { name: '계획 대비 큰 차이' })
  expect(within(gaps).getByRole('link', { name: /지급수수료.*2026-05/ })).toBeTruthy()

  fireEvent.change(screen.getByLabelText('금액 기준월'), { target: { value: '2026-04-01' } })

  expect(within(forecast).getByText('640')).toBeTruthy()
  expect(within(gaps).getByRole('link', { name: /외주용역비.*ORG-C.*2026-04/ })).toBeTruthy()
  expect(within(gaps).queryAllByRole('link', { name: /2026-05/ })).toHaveLength(0)

  fireEvent.click(screen.getByRole('link', { name: '전체 갭 분석' }))
  const details = await screen.findByRole('table', { name: '갭 목록' })
  expect((screen.getByLabelText('기준월') as HTMLInputElement).value).toBe('2026-04')
  expect(within(details).queryAllByRole('button', { name: /2026-05/ })).toHaveLength(0)
})

test('승인본의 계획·실적·추정은 한 계정에서 비교하고 전사 조정은 별도로 보인다', async () => {
  const aggregates = api.aggregates
  const response = vi.spyOn(api, 'aggregates').mockImplementation(async (id) => ({
    ...await aggregates(id),
    values: [
      { period_month: '2026-05', account_key: '제품매출', value_type: 'PLAN', approved_amount: '100', adjustment_amount: null, total_amount: '100' },
      { period_month: '2026-05', account_key: '제품매출', value_type: 'ACTUAL', approved_amount: '90', adjustment_amount: null, total_amount: '90' },
      { period_month: '2026-05', account_key: '제품매출', value_type: 'ESTIMATE', approved_amount: '110', adjustment_amount: null, total_amount: '110' },
      { period_month: '2026-05', account_key: null, value_type: null, approved_amount: null, adjustment_amount: '-25', total_amount: '-25' },
    ],
  }))
  try {
    renderApp('/home?month=2026-05')
    const table = await screen.findByRole('table', { name: '선택 월 계정 상세' })
    expect(within(table).getAllByRole('rowheader', { name: '제품매출' })).toHaveLength(1)
    expect(within(table).getAllByRole('cell').map((cell) => cell.textContent)).toEqual(['100', '90', '110'])
    expect(screen.getByText('전사 조정').parentElement?.textContent).toContain('△25')
  } finally {
    response.mockRestore()
  }
})

test('오버뷰는 선택한 계정의 기준월과 누적 지표, 조직별 브리지, 월별 막대를 함께 갱신한다', async () => {
  const aggregates = api.aggregates
  const response = vi.spyOn(api, 'aggregates').mockImplementation(async (id) => {
    const aggregate = await aggregates(id)
    const organization_values = [
      { ledger_id: 'led-a', period_month: '2026-04', account_key: '제품매출', value_type: 'PLAN', approved_amount: '100' },
      { ledger_id: 'led-a', period_month: '2026-04', account_key: '제품매출', value_type: 'ESTIMATE', approved_amount: '110' },
      { ledger_id: 'led-a', period_month: '2026-05', account_key: '제품매출', value_type: 'PLAN', approved_amount: '200' },
      { ledger_id: 'led-a', period_month: '2026-05', account_key: '제품매출', value_type: 'ESTIMATE', approved_amount: '230' },
      { ledger_id: 'led-b', period_month: '2026-05', account_key: '판촉비', value_type: 'ESTIMATE', approved_amount: '50' },
    ] as const
    const values = organization_values.map((row) => ({ ...row, adjustment_amount: null, total_amount: row.approved_amount }))
    return { ...aggregate, values, organization_values: [...organization_values] }
  })
  try {
    renderApp('/home?month=2026-05')
    const account = await screen.findByRole('combobox', { name: '계정' })
    expect(within(screen.getByRole('group', { name: '승인 금액 (실적 + 추정)' })).getByText('230')).toBeTruthy()
    expect(within(screen.getByRole('group', { name: '계획 대비 차이' })).getByText('+30')).toBeTruthy()
    expect(within(screen.getByRole('group', { name: '누적 계획' })).getByText('300')).toBeTruthy()
    expect(within(screen.getByRole('group', { name: '누적 실적·승인 추정' })).getByText('340')).toBeTruthy()
    expect(screen.getByRole('img', { name: /제품매출.*계획 합계 → 기준월 승인 금액/ })).toBeTruthy()
    const bridge = screen.getByRole('list', { name: '증감 금액' })
    expect(within(bridge).getByLabelText(/ORG-A.*30천원/)).toBeTruthy()
    const bars = screen.getByRole('table', { name: '월별 계획·실적·승인 추정 금액 (천원)' })
    expect(within(bars).getByRole('columnheader', { name: '5월', current: true })).toBeTruthy()

    fireEvent.change(screen.getByRole('combobox', { name: '금액 기준월' }), { target: { value: '2026-04-01' } })
    expect(within(bars).getByRole('columnheader', { name: '4월', current: true })).toBeTruthy()
    expect(within(screen.getByRole('group', { name: '누적 실적·승인 추정' })).getByText('110')).toBeTruthy()
    fireEvent.change(account, { target: { value: '판촉비' } })
    expect(screen.getByText('조직별로 비교할 수 있는 승인 금액이 없습니다.')).toBeTruthy()
    expect(screen.getByRole('img', { name: /판촉비.*월별 계획·실적·승인 추정/ })).toBeTruthy()
    expect(within(bars).queryByRole('cell', { name: '230' })).toBeNull()
  } finally {
    response.mockRestore()
  }
})

test('조직별 계획이 없는 목 응답은 워터폴의 직전월 비교 기준을 제목에 표시한다', async () => {
  renderApp('/home?month=2026-05')

  expect(await screen.findByRole('img', { name: /직전월 승인 금액 → 기준월 승인 금액/ })).toBeTruthy()
  expect(screen.getByRole('heading', { name: '직전월 승인 금액 → 기준월 승인 금액' })).toBeTruthy()
})

test('업무 홈의 상태 카드에서 필터가 적용된 제출 목록을 열고 전체 이동은 사이드바에서 한다', async () => {
  renderApp('/home', 'u-p1', withReviewRequest())
  const summary = await screen.findByRole('region', { name: '회차 및 제출 현황' })
  const review = await within(summary).findByRole('link', { name: /검토 대기 \d+건/ })
  expect(review.getAttribute('href')).toBe('/submissions?status=mine')
  expect(within(summary).getByRole('link', { name: /미제출 \d+건/ }).getAttribute('href')).toBe('/submissions?status=미제출')
  expect(within(summary).queryByRole('link', { name: '제출 현황' })).toBeNull()
  expect(screen.getByRole('link', { name: '제출 현황' }).getAttribute('href')).toBe('/submissions')
  expect(screen.getByRole('link', { name: /검토 중/ }).getAttribute('href')).toMatch(/^\/versions\/.+\/gaps$/)
})
test('조직 담당자의 업무 홈은 내 조직의 다음 할 일 하나를 주 동작으로 보인다', async () => {
  renderApp('/home', 'u-a1')

  const mine = await screen.findByRole('region', { name: '내가 할 일' })
  expect(mine.textContent).toMatch(/소명이 없는 기준 초과 갭이 \d+칸/)
  expect(within(mine).getByRole('link', { name: '소명 작성' }).className).toContain('primary')
  const amounts = screen.getByRole('heading', { name: '이번 회차 제출 금액' })
  expect(mine.compareDocumentPosition(amounts) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  expect(screen.queryByRole('region', { name: '계획 대비 큰 차이' })).toBeNull()
  expect(screen.queryByRole('region', { name: '보고 준비 상태' })).toBeNull()
})

test('파일 회신 마감이 지난 열린 회차에서도 남은 소명에 진입할 수 있다고 안내한다', async () => {
  const server = installMockServer()
  server.db.cycles = server.db.cycles.map((cycle) => ({ ...cycle, collection_cycle_due_at: '2000-01-01T12:00:00+09:00' }))
  renderApp('/home', 'u-a1', server)

  const tasks = await screen.findByRole('region', { name: '내가 할 일' })
  expect(within(tasks).getByText(/파일 회신 마감은 지났지만.*소명/)).toBeTruthy()
  expect(within(tasks).getByRole('link', { name: '소명 작성' })).toBeTruthy()
})

test('조직 담당자의 홈은 자기 제출 파일의 원본 위치와 월별 금액을 보여 준다', async () => {
  renderApp('/home', 'u-a1')
  const table = await screen.findByRole('table', { name: '이번 회차 제출 금액' })
  expect(within(table).getByRole('columnheader', { name: '금액 (천원)' })).toBeTruthy()
  fireEvent.change(screen.getByLabelText('금액 기준월'), { target: { value: '2026-05-01' } })
  const row = within(table).getAllByRole('rowheader', { name: /지급수수료/ }).find((heading) => heading.textContent?.includes('F2'))?.closest('tr')
  expect(row).toBeTruthy()
  expect(within(row!).getByText('260')).toBeTruthy()
  expect(row!.textContent).toContain('추정')
  expect(screen.queryByRole('table', { name: '선택 월 계정 상세' })).toBeNull()
})

test('다시 요청할 수 있는 반려본은 업무 홈에서 소명 보완 화면으로 간다', async () => {
  renderApp('/home', 'u-b1')

  const mine = await screen.findByRole('region', { name: '내가 할 일' })
  expect(mine.textContent).toContain('4월 외주용역비 근거 보완')
  expect(within(mine).getByRole('link', { name: '소명 보완하기' }).getAttribute('href')).toMatch(/^\/versions\/[^/]+\/gaps$/)
})

test('갭 분석에서 고른 칸은 검토 화면에서도 선택되어 있고, 고른 칸과 조건은 주소에 남는다', async () => {
  const server = renderApp('/gap-analysis')
  const list = await screen.findByRole('table', { name: '갭 목록' })

  fireEvent.click(within(list).getByRole('button', { name: 'ORG-A · 지급수수료 2026-05' }))
  expect(location()).toMatch(/^\/gap-analysis\?gap=/)

  const link = within(screen.getByRole('region', { name: '선택한 갭' })).getByRole('link', { name: '이 칸 검토하기' })
  expect(link.getAttribute('href')).toMatch(new RegExp(`^/versions/${versionId(server, 'led-a', 3)}/gaps\\?sheet=.+&cell=F2$`))
  fireEvent.click(link)

  await screen.findByText(/가운데/)
  expect(cellBar()).toContain('F2')
  expect(cellBar()).toContain('계획 200')
  expect(screen.getByRole('link', { name: '갭 분석으로 돌아가기' })).toBeTruthy()
})

test('주소에 적힌 칸으로 갭 분석을 열면 그 칸이 펼쳐져 있다', async () => {
  renderApp('/gap-analysis?kind=PREVIOUS_VS_CURRENT')
  const list = await screen.findByRole('table', { name: '갭 목록' })

  expect(screen.getByRole('button', { name: '추정 변경' }).getAttribute('aria-pressed')).toBe('true')
  expect(within(list).queryByRole('columnheader', { name: '계획 대비' })).toBeNull()
})

test('검토 화면 주소의 칸이 이 버전에 없으면 아무 칸도 고르지 않고 연다', async () => {
  const server = installMockServer()
  renderApp(`/versions/${versionId(server, 'led-a', 3)}/gaps?sheet=none&cell=ZZ99`, 'u-p1', server)

  await screen.findByText(/가운데/)
  expect(cellBar()).toContain('셀을 고르면')
})

test('업로드하는 동안 서버가 하는 일을 알리고, 끝나면 읽은 결과를 숫자로 알린다', async () => {
  const server = installMockServer()
  // 응답을 붙잡아 두고 처리 중 화면을 확인한 뒤에 놓아준다(시간에 기대지 않는다).
  const mock = globalThis.fetch
  let release = () => {}
  const held = new Promise<void>((resolve) => { release = resolve })
  globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    if (String(input).includes('/uploads')) await held
    return mock(input, init)
  }) as typeof fetch
  try {
    renderApp('/upload?ledger=led-a', 'u-a1', server)
    await screen.findByText(/회차에 제출합니다/)
    fireEvent.change(screen.getByLabelText('회신 파일'), { target: { files: [new File(['x'], 'ORG_A_회신_2.xlsx')] } })
    fireEvent.click(screen.getByRole('button', { name: '업로드' }))

    const progress = await screen.findByRole('status', { name: '업로드 진행' })
    expect(progress.textContent).toContain('파일을 전송하고 처리 결과를 기다리는 중입니다')
    expect(within(progress).getAllByRole('listitem').map((item) => item.textContent)).toEqual(['형식 확인', '숫자 읽기', '계획·승인본과 비교'])

    release()
    expect(await screen.findByText(/v4로 올렸습니다\. \d+칸 가운데 \d+칸을 읽었습니다/)).toBeTruthy()
    // 알림과 화면 이동은 따로 그려진다. 알림이 먼저 보일 수 있으므로 이동을 기다린다.
    await waitFor(() => expect(location()).toBe(`/versions/${server.db.versions.at(-1)!.document_version_id}/recognition`))
  } finally {
    release()
    globalThis.fetch = mock
  }
})

test('첫 사용 안내는 주소를 바꾸지 않고 모달로 열리며 닫아도 업무 링크를 유지한다', async () => {
  renderApp('/submissions?status=rejected', 'u-a1', undefined, true)
  const guide = await screen.findByRole('dialog', { name: '사용 안내' })
  expect(location()).toBe('/submissions?status=rejected')
  fireEvent.click(within(guide).getByRole('button', { name: '닫기' }))
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(await screen.findByRole('heading', { level: 1, name: '제출 현황' })).toBeTruthy()
  expect(location()).toBe('/submissions?status=rejected')
  expect(localStorage.getItem('cellsure.onboarded')).toBe('1')
})

test('내 차례가 없으면 빈 목록 대신 남은 일을 알려 준다', async () => {
  renderApp('/submissions?status=mine')

  const empty = await screen.findByRole('status', { name: '안내' })
  expect(empty.textContent).toContain('검토 큐에 들어온 제출이 없습니다')
  expect(empty.textContent).toContain('소명 전인 조직이 1곳')
  expect(empty.textContent).toContain('아직 파일을 내지 않은 조직이 1곳')
  fireEvent.click(within(empty).getByRole('button', { name: '조직 차례 보기' }))
  expect(screen.getAllByRole('rowheader').map((row) => row.textContent)).toEqual(['ORG-A'])
  fireEvent.click(screen.getByRole('button', { name: '검토 0' }))
  fireEvent.click(within(screen.getByRole('status', { name: '안내' })).getByRole('button', { name: '전체 제출 보기' }))
  expect(screen.getAllByRole('rowheader')).toHaveLength(4)
})

test('경영기획 홈의 검토 큐는 검토 요청된 제출과 기준 초과 갭 0건 제출만 세고 소명 전은 제외한다', async () => {
  const server = installMockServer()
  const baseVersion = server.db.versions.find((v) => v.ledger_id === 'led-a')!
  const makeGap = (id: string, cellId: string, exceeds: boolean): GapCell => ({
    gap_cell_id: id, gap_comparison_id: 'cmp-1', baseline_cell_value_id: 'base-1', current_cell_value_id: cellId,
    gap_cell_match_key: id, gap_cell_change_kind: 'CHANGED', gap_cell_delta_value: '10', gap_cell_delta_rate: '0.1', gap_cell_exceeds_threshold: exceeds,
  })
  const makeSub = (index: number, gaps: GapCell[], requested = false): Submission => {
    const target = server.db.targets[index]
    const ledger = server.db.ledgers.find((l) => l.ledger_id === target.ledger_id)!
    const id = `ver-home-${index}`
    return {
      target,
      ledger,
      versions: [{ ...baseVersion, document_version_id: id, ledger_id: ledger.ledger_id, cycle_target_id: target.cycle_target_id, document_version_version_no: 2, document_version_workflow_status: WORKFLOW.PENDING }],
      review_events: requested ? [{
        review_event_id: `ev-home-${index}`, document_version_id: id, parse_run_id: null, review_event_action: REVIEW_ACTION.SUBMIT,
        review_event_from_status: WORKFLOW.PENDING, review_event_to_status: WORKFLOW.PENDING, previous_approval_review_event_id: null,
        revoked_review_event_id: null, review_event_review_comment: null, app_user_id: 'u-a1', review_event_acted_at: '2026-11-08T10:00:00+09:00',
      }] : [],
      reasons: [],
      gaps,
      notifications: [],
    }
  }
  const spy = vi.spyOn(api, 'submissions').mockResolvedValue([
    makeSub(0, [makeGap('g-1', 'c-1', true)]),
    makeSub(1, [makeGap('g-2', 'c-2', true)], true),
    makeSub(2, [makeGap('g-3', 'c-3', false)]),
  ])
  try {
    renderApp('/home', 'u-p1', server)
    const queue = await screen.findByRole('region', { name: '회차 및 제출 현황' })
    const review = await within(queue).findByRole('link', { name: '검토 대기 2건' })
    expect(review.getAttribute('data-tone')).toBe('review')
    expect(within(queue).getByRole('link', { name: '미제출 0건' }).hasAttribute('data-tone')).toBe(false)
    expect(await screen.findByRole('link', { name: /ORG-A.*소명 대기/ })).toBeTruthy()
    expect(screen.getByRole('link', { name: /ORG-B.*검토 중/ })).toBeTruthy()
    expect(screen.getByRole('link', { name: /ORG-C.*검토 중/ })).toBeTruthy()
  } finally {
    spy.mockRestore()
  }
})

test('조직 홈은 기준 초과 갭 기준으로 남은 소명 칸을 세고 검토 큐 진입 방식을 구분해 안내한다', async () => {
  const server = installMockServer()
  const realVersionId = versionId(server, 'led-a', 3)
  const baseVersion = server.db.versions.find((v) => v.document_version_id === realVersionId)!
  const makeGap = (id: string, cellId: string, exceeds: boolean): GapCell => ({
    gap_cell_id: id, gap_comparison_id: 'cmp-1', baseline_cell_value_id: 'base-1', current_cell_value_id: cellId,
    gap_cell_match_key: id, gap_cell_change_kind: 'CHANGED', gap_cell_delta_value: '10', gap_cell_delta_rate: '0.1', gap_cell_exceeds_threshold: exceeds,
  })
  const makeTargetSub = (suffix: string, gaps: GapCell[], linkedIds: string[], requested = false): Submission => ({
    target: { ...server.db.targets[0], cycle_target_id: `target-${suffix}` },
    ledger: { ...server.db.ledgers[0], ledger_name: `원장-${suffix}` },
    versions: [{ ...baseVersion, cycle_target_id: `target-${suffix}` }],
    review_events: requested ? [{
      review_event_id: `ev-${suffix}`, document_version_id: realVersionId, parse_run_id: null, review_event_action: REVIEW_ACTION.SUBMIT,
      review_event_from_status: WORKFLOW.PENDING, review_event_to_status: WORKFLOW.PENDING, previous_approval_review_event_id: null,
      revoked_review_event_id: null, review_event_review_comment: null, app_user_id: 'u-a1', review_event_acted_at: '2026-11-08T10:00:00+09:00',
    }] : [],
    reasons: linkedIds.length > 0 ? [{
      reason: { gap_reason_id: `r-${suffix}`, document_version_id: realVersionId, app_user_id: 'u-a1', gap_reason_created_at: '2026-11-08T09:30:00+09:00' },
      revisions: [],
      links: linkedIds.map((gap_cell_id, i) => ({ reason_gap_id: `rg-${suffix}-${i}`, reason_revision_id: `rr-${suffix}`, gap_cell_id })),
      account_amounts: [],
    }] : [],
    gaps,
    notifications: [],
  })
  const spy = vi.spyOn(api, 'submissions').mockResolvedValue([
    // 기준 초과 1칸 미연결 + 기준 미만 1칸 연결됨 → 남은 기준 초과 갭은 1칸이어야 한다
    makeTargetSub('미연결', [makeGap('g-1', 'c-1', true), makeGap('g-2', 'c-2', false)], ['g-2']),
    // 기준 초과 1칸 연결됨 + 기준 미만 1칸 미연결 → 모든 기준 초과 갭 소명 완료(요청 전이라 소명 전 유지)
    makeTargetSub('연결완료', [makeGap('g-3', 'c-3', true), makeGap('g-4', 'c-4', false)], ['g-3']),
    // 기준 초과 갭 0건 → 요청 없이 바로 검토 큐
    makeTargetSub('무초과', [makeGap('g-5', 'c-5', false)], []),
    // 검토 요청 완료 → 검토 큐
    makeTargetSub('요청됨', [makeGap('g-6', 'c-6', true)], ['g-6'], true),
  ])
  try {
    renderApp('/home', 'u-a1', server)
    const mine = await screen.findByRole('region', { name: '내가 할 일' })
    const items = within(mine).getAllByRole('listitem')
    expect(items[0].textContent).toContain('소명이 없는 기준 초과 갭이 1칸 남았습니다.')
    expect(within(items[0]).getByRole('link', { name: '소명 작성' }).className).toContain('primary')
    expect(items[1].textContent).toContain('모든 기준 초과 갭에 소명을 썼습니다. 검토를 요청하세요.')
    expect(within(items[1]).getByRole('link', { name: '소명 작성' }).className).toContain('tonal')
    expect(items[2].textContent).toContain('기준 초과 갭이 없어 바로 검토 큐에 들어갔습니다.')
    expect(within(items[2]).getByRole('link', { name: '갭·소명 보기' }).className).toBe('btn')
    expect(items[3].textContent).toContain('검토를 요청했습니다. 경영기획의 판단을 기다립니다.')
    expect(within(items[3]).getByRole('link', { name: '갭·소명 보기' }).className).toBe('btn')
  } finally {
    spy.mockRestore()
  }
})

test.each([true, false])('회차 대상 유무(%s)와 관계없이 연초 기준선 검토 대기본을 경영기획 홈에서 연다', async (hasTargets) => {
  const server = installMockServer()
  if (!hasTargets) server.db.targets = []
  const { version } = addVersion(server.db, { ledgerId: 'led-d', uploaderId: 'u-d1', comment: '연초 계획 기준선', createdAt: '2026-11-09T09:00:00+09:00', fileName: 'ORG_D_기준선.xlsx', cycleTargetId: null, sheets: [] })
  renderApp('/home', 'u-p1', server)

  const queue = await screen.findByRole('region', { name: '회차 및 제출 현황' })
  const baseline = await within(queue).findByRole('link', { name: /연초 기준선 검토 대기/ })
  expect(baseline.getAttribute('href')).toBe('/submissions#baseline-review')
  fireEvent.click(baseline)
  const link = await screen.findByRole('link', { name: 'ORG-D 연초 기준선 검토하기' })
  expect(link.getAttribute('href')).toBe(`/versions/${version.document_version_id}/gaps`)
  expect(location()).toBe('/submissions')
})

test.each([true, false])('회차 대상 유무(%s)와 관계없이 연초 기준선 검토 대기본을 제출 현황에서 연다', async (hasTargets) => {
  const server = installMockServer()
  if (!hasTargets) server.db.targets = []
  const { version } = addVersion(server.db, { ledgerId: 'led-d', uploaderId: 'u-d1', comment: '연초 계획 기준선', createdAt: '2026-11-09T09:00:00+09:00', fileName: 'ORG_D_기준선.xlsx', cycleTargetId: null, sheets: [] })
  renderApp('/submissions', 'u-p1', server)

  const link = await screen.findByRole('link', { name: 'ORG-D 연초 기준선 검토하기' })
  expect(link.getAttribute('href')).toBe(`/versions/${version.document_version_id}/gaps`)
})

test('사용 안내의 반려 설명은 소명 보완 재요청과 새 버전 업로드 두 갈래다', async () => {
  renderApp('/home', 'u-a1', undefined, true)
  const guide = await screen.findByRole('dialog', { name: '사용 안내' })
  fireEvent.click(within(guide).getByRole('button', { name: '다음' }))
  fireEvent.click(within(guide).getByRole('button', { name: '다음' }))

  expect(within(guide).getByText(/소명을 보완해 검토를 재요청하고, 엑셀을 고쳐야 하면 새 버전을 올립니다/)).toBeTruthy()
})
