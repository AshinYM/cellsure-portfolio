import { screen, within } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { NAV } from './nav'
import { renderApp } from '../test/app'

afterEach(() => {
  vi.restoreAllMocks()
  window.history.pushState({}, '', '/')
})

test('사이드 내비 아이콘은 중복되지 않고 의미에 맞다(C-03)', () => {
  const items = NAV.flatMap((g) => g.items)
  const byPath = new Map(items.map((item) => [item.to, item.icon]))

  expect(byPath.has('/inbox')).toBe(false)
  expect(byPath.get('/agent')).not.toBe('search')
  expect(byPath.get('/insights')).not.toBe(byPath.get('/scenarios'))
  expect(new Set(items.map((item) => item.icon)).size).toBe(items.length)
})

test.each([
  ['/home', '업무 홈', 'u-a1'],
  ['/submissions', '제출 현황', 'u-p1'],
])('%s의 공통 상단 바에 현재 회차 배지가 나타나지 않는다', async (path, heading, userId) => {
  renderApp(path, userId)
  await screen.findByRole('heading', { level: 1, name: heading })
  expect(screen.queryByTitle('지금 보고 있는 회차')).toBeNull()
})

test('권한 없음(403)과 없는 화면(404)은 최상위 h1과 문서 제목을 갱신한다(G-03b)', async () => {
  renderApp('/gap-analysis', 'u-a1')
  const heading = await screen.findByRole('heading', { level: 1, name: '볼 수 없는 화면입니다' })
  expect(heading).toBeTruthy()
  expect(document.title).toBe('볼 수 없는 화면입니다 · CellSure')
})

test('경영기획의 상단 띠에는 설정·사용자 관리를 두고 사이드바에서는 뺀다', async () => {
  renderApp('/settings', 'u-p1')
  await screen.findByRole('heading', { level: 1, name: '설정' })
  const band = screen.getByRole('navigation', { name: '관리 메뉴' })
  const links = within(band).getAllByRole('link')
  expect(links.map((link) => link.textContent)).toEqual(['설정', '사용자 관리'])
  expect(links.map((link) => link.getAttribute('href'))).toEqual(['/settings', '/users'])
  expect(within(band).getByRole('link', { name: '설정' }).getAttribute('aria-current')).toBe('page')
  const side = screen.getByRole('navigation', { name: '주 메뉴' })
  expect(within(side).queryByRole('link', { name: '설정' })).toBeNull()
  expect(within(side).queryByRole('link', { name: '사용자 관리' })).toBeNull()
  expect(screen.queryByRole('navigation', { name: '화면 묶음' })).toBeNull()
})

test('조직 담당자의 상단 띠에는 관리 메뉴가 없다', async () => {
  renderApp('/home', 'u-a1')
  await screen.findByRole('heading', { level: 1, name: '업무 홈' })
  expect(screen.queryByRole('navigation', { name: '관리 메뉴' })).toBeNull()
})

test('계정 메뉴는 사이드 내비 아래에 둔다', async () => {
  renderApp('/home', 'u-p1')
  await screen.findByRole('heading', { level: 1, name: '업무 홈' })
  const side = screen.getByRole('navigation', { name: '주 메뉴' }).closest('.astryx-app-shell-sidenav') as HTMLElement
  expect(within(side).getByRole('button', { name: /경영기획/ })).toBeTruthy()
  expect(within(screen.getByRole('navigation', { name: '상단 바' })).queryByRole('button', { name: /경영기획/ })).toBeNull()
})

test('화면 아이콘과 제목(h1)은 상단 띠에 둔다', async () => {
  renderApp('/submissions', 'u-p1')
  const heading = await screen.findByRole('heading', { level: 1, name: '제출 현황' })
  const band = screen.getByRole('navigation', { name: '상단 바' })
  expect(band.contains(heading)).toBe(true)
  expect(heading.closest('.page-head')?.querySelector('svg')).toBeTruthy()
  expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1)
})
