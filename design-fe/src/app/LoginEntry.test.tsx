import { screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { renderApp } from '../test/app'

afterEach(() => {
  vi.restoreAllMocks()
  window.history.pushState({}, '', '/')
})

test('로그인 왼쪽 영역은 설명 문구 없이 CellSure 캐릭터와 타이포만 크게 배치한다(UI-01)', async () => {
  renderApp('/', '')

  expect(await screen.findByRole('heading', { level: 1, name: '로그인이 필요합니다' })).toBeTruthy()
  const brand = document.querySelector('.gate-brand')!
  expect(brand).toBeTruthy()
  expect(brand.textContent?.trim()).toBe('CellSure')
  expect(brand.querySelector('img')).toBeTruthy()
  expect(brand.querySelector('.gate-intro')).toBeNull()
  expect(screen.queryByText(/경영계획 · 월별 마감/)).toBeNull()
  expect(screen.queryByText(/제출부터 승인까지/)).toBeNull()
  expect(screen.queryByRole('list', { name: '월별 마감 흐름' })).toBeNull()
})

test('로그인 오른쪽 패널은 로그인 목적·Google 로그인 버튼·권한 안내를 간결하게 채운다(UI-01)', async () => {
  renderApp('/', '')

  await screen.findByRole('heading', { level: 1, name: '로그인이 필요합니다' })
  const entry = document.querySelector('.gate-entry')!
  expect(entry.querySelector('.gate-lead')?.textContent).toMatch(/Google 계정/)
  const loginLink = screen.getByRole('link', { name: 'Google로 로그인' })
  expect(loginLink.className).toContain('btn-google')
  expect(entry.querySelector('.gate-help')?.textContent).toContain('경영기획')
})

test('기본 진입(/)은 로그인 return_to를 /로 두고 로그인 후 업무 홈(/home)으로 이동한다(UI-01)', async () => {
  window.history.pushState({}, '', '/')
  renderApp('/', '')
  const link = await screen.findByRole('link', { name: 'Google로 로그인' })
  expect(new URL(link.getAttribute('href')!, window.location.origin).searchParams.get('return_to')).toBe('/')

  document.body.innerHTML = ''
  renderApp('/', 'u-p1')
  expect(await screen.findByRole('heading', { level: 1, name: '업무 홈' })).toBeTruthy()
  expect(screen.getByTestId('location').textContent).toBe('/home')
})

test('알림 링크 등 명시 경로는 return_to로 유지하고 외부 주소는 /로 되돌린다(UI-01)', async () => {
  window.history.pushState({}, '', '/versions/v-1/gaps?cell=F2#top')
  renderApp('/versions/v-1/gaps?cell=F2', '')
  const link = await screen.findByRole('link', { name: 'Google로 로그인' })
  expect(new URL(link.getAttribute('href')!, window.location.origin).searchParams.get('return_to')).toBe('/versions/v-1/gaps?cell=F2#top')

  document.body.innerHTML = ''
  window.history.pushState({}, '', '/?login=failed&return_to=https%3A%2F%2Fevil.example%2Fphish')
  renderApp('/', '')
  const retry = await screen.findByRole('link', { name: 'Google로 다시 로그인' })
  expect(new URL(retry.getAttribute('href')!, window.location.origin).searchParams.get('return_to')).toBe('/')
})
