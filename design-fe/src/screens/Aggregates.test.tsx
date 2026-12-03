import { fireEvent, render, screen, within } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import { api } from '../api/endpoints'
import { renderApp } from '../test/app'
import { Link, MemoryRouter, Route, Routes, useNavigate } from 'react-router'
import { MOCK_USER_KEY } from '../api/mock/shared'
import { installMockServer } from '../api/mock/server'
import { SessionProvider } from '../app/session'
import { ToastProvider } from '../components/ui'
import { Aggregates } from './Aggregates'

test('집계 URL의 계정으로 시작하고 계정을 바꾸면 다른 쿼리를 보존한다', async () => {
  renderApp('/aggregates?account=광고선전비&source=home')
  const account = await screen.findByRole<HTMLSelectElement>('combobox', { name: '계정' })
  expect(account.value).toBe('광고선전비')
  fireEvent.change(account, { target: { value: '외주용역비' } })
  const location = new URL(screen.getByTestId('location').textContent!, 'http://test')
  expect(location.searchParams.get('account')).toBe('외주용역비')
  expect(location.searchParams.get('source')).toBe('home')
})

test('회차에 없는 계정 URL이면 집계의 기본 계정을 보인다', async () => {
  renderApp('/aggregates?account=없는계정')
  expect((await screen.findByRole<HTMLSelectElement>('combobox', { name: '계정' })).value).toBe('외주용역비')
})


function Away() {
  const navigate = useNavigate()
  return <button onClick={() => void navigate(-1)}>이전 화면으로</button>
}

test('계정을 바꾼 뒤 다른 화면에 다녀와 뒤로 돌아오면 같은 계정이 유지된다', async () => {
  installMockServer()
  localStorage.setItem(MOCK_USER_KEY, 'u-p1')
  render(<MemoryRouter initialEntries={['/aggregates']}><ToastProvider><SessionProvider>
    <Link to="/away">다른 화면</Link>
    <Routes><Route path="/aggregates" element={<Aggregates />} /><Route path="/away" element={<Away />} /></Routes>
  </SessionProvider></ToastProvider></MemoryRouter>)
  fireEvent.change(await screen.findByRole('combobox', { name: '계정' }), { target: { value: '광고선전비' } })
  fireEvent.click(screen.getByRole('link', { name: '다른 화면' }))
  fireEvent.click(screen.getByRole('button', { name: '이전 화면으로' }))
  expect((await screen.findByRole<HTMLSelectElement>('combobox', { name: '계정' })).value).toBe('광고선전비')
})

test('전사 집계는 누계를 먼저 표시하고 원장별 월 상세와 승인 근거를 열 수 있다', async () => {
  renderApp('/aggregates')
  const summary = within(await screen.findByRole('table', { name: '전사 누계' }))
  expect(summary.getByText('1,240')).toBeTruthy()
  expect(summary.getByText('1,215')).toBeTruthy()
  expect(screen.queryByRole('grid')).toBeNull()
  expect(screen.queryByRole('table', { name: '전사 월별 금액' })).toBeNull()

  const ledgers = within(screen.getByRole('table', { name: '원장별 누계' }))
  const name = 'ORG-A · 첨부1 · 2026'
  expect(ledgers.getByRole('link', { name }).getAttribute('href')).toBe('/ledgers/led-a')
  const row = within(ledgers.getByRole('rowheader', { name }).closest('tr')!)
  expect(row.getByText('200')).toBeTruthy()
  expect(row.getByText(/v1/)).toBeTruthy()

  fireEvent.click(row.getByRole('button', { name: `${name} 월별 상세` }))
  const detail = within(screen.getByRole('table', { name: `${name} 월별 금액` }))
  expect(within(detail.getByRole('rowheader', { name: '4월' }).closest('tr')!).getByText('100')).toBeTruthy()
  expect(within(detail.getByRole('rowheader', { name: '1월' }).closest('tr')!).getByText('—')).toBeTruthy()
})

test('월 누계와 연간 합계를 전환해도 연도와 값 유형이 섞이지 않고 결측이 표시된다', async () => {
  const original = api.aggregates
  const request = vi.spyOn(api, 'aggregates').mockImplementation(async (cycleId) => ({
    ...await original(cycleId),
    values: [
      ['2025-12', 'ACTUAL', '99999'],
      ['2026-01', 'ACTUAL', '9007199254740992.12'],
      ['2026-02', 'ACTUAL', '0.01'],
      ['2026-02', 'ESTIMATE', '70'],
      ['2026-12', 'ESTIMATE', '30'],
    ].map(([period_month, value_type, approved_amount]) => ({ period_month, value_type, approved_amount, account_key: '테스트 계정', adjustment_amount: null, total_amount: approved_amount })),
  }))
  try {
    renderApp('/aggregates')
    const summary = within(await screen.findByRole('table', { name: '전사 누계' }))
    const actual = within(summary.getByRole('rowheader', { name: '계정별 승인 실적' }).closest('tr')!)
    const estimate = () => within(summary.getByRole('rowheader', { name: '계정별 승인 추정' }).closest('tr')!)
    expect(actual.getByText('9,007,199,254,740,992.13')).toBeTruthy()
    expect(actual.getByText('2 / 11개월')).toBeTruthy()
    expect(estimate().getByText('70')).toBeTruthy()

    fireEvent.change(screen.getByRole('combobox', { name: '누계 기준월' }), { target: { value: '1' } })
    expect(actual.getByText('9,007,199,254,740,992.12')).toBeTruthy()
    expect(estimate().getByText('—')).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: '연간 합계' }))
    const year = within(screen.getByRole('table', { name: '전사 연간 합계' }))
    const yearEstimate = within(year.getByRole('rowheader', { name: '계정별 승인 추정' }).closest('tr')!)
    expect(yearEstimate.getByText('100')).toBeTruthy()
    expect(yearEstimate.getByText('2 / 12개월')).toBeTruthy()
  } finally {
    request.mockRestore()
  }
})
