import { fireEvent, render, screen } from '@testing-library/react'
import { expect, test } from 'vitest'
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
