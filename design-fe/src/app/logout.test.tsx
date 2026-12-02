import { fireEvent, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { ApiError } from '../api/client'
import { api } from '../api/endpoints'
import { MOCK_USER_KEY } from '../api/mock/shared'
import { renderApp } from '../test/app'

afterEach(() => {
  vi.restoreAllMocks()
  window.history.pushState({}, '', '/')
})

test('상단 사용자 메뉴의 로그아웃을 누르면 세션을 끊고 로그인 화면으로 돌아간다', async () => {
  // Arrange
  renderApp('/home')
  const logout = vi.spyOn(api, 'logout')

  // Act
  // jsdom은 popover를 열지 않아 메뉴 안 단추를 숨김 요소까지 포함해 찾는다(실제 브라우저는 계정 단추로 연다).
  fireEvent.click(await screen.findByRole('button', { name: '로그아웃', hidden: true }))

  // Assert
  expect(await screen.findByText('로그인이 필요합니다')).toBeTruthy()
  expect(document.title).toBe('로그인이 필요합니다 · CellSure')
  expect(logout).toHaveBeenCalledTimes(1)
  expect(localStorage.getItem(MOCK_USER_KEY)).toBeNull()
})

test('로그아웃에 실패하면 화면에 남고 이유를 보인다', async () => {
  // Arrange
  renderApp('/home')
  vi.spyOn(api, 'logout').mockRejectedValue(new ApiError('FORBIDDEN', '요청 확인 토큰이 맞지 않습니다.', 403))

  // Act
  // jsdom은 popover를 열지 않아 메뉴 안 단추를 숨김 요소까지 포함해 찾는다(실제 브라우저는 계정 단추로 연다).
  fireEvent.click(await screen.findByRole('button', { name: '로그아웃', hidden: true }))

  // Assert
  expect(await screen.findByText(/요청 확인 토큰이 맞지 않습니다/)).toBeTruthy()
  expect(screen.queryByText('로그인이 필요합니다')).toBeNull()
})

test('역할 지정을 기다리는 계정도 로그아웃해 다른 계정으로 다시 로그인할 수 있다', async () => {
  // Arrange
  renderApp('/home', 'u-n1')
  await screen.findByText('역할 지정을 기다리고 있습니다')
  expect(document.title).toBe('역할 지정을 기다리고 있습니다 · CellSure')

  // Act
  fireEvent.click(screen.getByRole('button', { name: '로그아웃' }))

  // Assert
  expect(await screen.findByText('로그인이 필요합니다')).toBeTruthy()
})

test('Google 로그인이 실패하고 돌아오면 실패 배너와 공식 Google 다시 로그인 단추를 보인다', async () => {
  // Arrange: 로그인 전(사용자 없음)이고 BE가 실패 주소(/?login=failed)로 돌려보낸 상태
  window.history.pushState({}, '', '/?login=failed')
  renderApp('/?login=failed', '')

  // Assert
  expect(await screen.findByText('로그인이 필요합니다')).toBeTruthy()
  const alert = screen.getByRole('alert')
  expect(alert.className).toContain('banner')
  expect(alert.textContent).toContain('Google 로그인에 실패했습니다')
  const retry = screen.getByRole('link', { name: 'Google로 다시 로그인' })
  expect(retry.className).toContain('btn-google')
  expect(retry.querySelector('svg')).toBeTruthy()
  expect(new URL(retry.getAttribute('href')!, window.location.origin).searchParams.get('return_to')).toBe('/')
})

test('처음 로그인 화면은 공식 Google 로그인 단추와 계정 안내를 보이고 실패 배너는 숨긴다', async () => {
  renderApp('/', '')

  expect(await screen.findByText('로그인이 필요합니다')).toBeTruthy()
  expect(screen.queryByRole('alert')).toBeNull()
  const link = screen.getByRole('link', { name: 'Google로 로그인' })
  expect(link.className).toContain('btn-google')
  expect(link.querySelector('svg')).toBeTruthy()
  expect(screen.getByText(/경영기획/)).toBeTruthy()
})


test('비로그인으로 연 업무 경로와 쿼리·선택 위치를 로그인 시작에 전달한다', async () => {
  window.history.pushState({}, '', '/agent?proposal=42#detail')
  renderApp('/agent?proposal=42', '')
  const link = await screen.findByRole('link', { name: 'Google로 로그인' })
  expect(new URL(link.getAttribute('href')!, window.location.origin).searchParams.get('return_to')).toBe('/agent?proposal=42#detail')
})


test('로그인 실패 뒤 다시 시도할 때 서버가 돌려준 원래 경로를 전달한다', async () => {
  window.history.pushState({}, '', '/?login=failed&return_to=%2Faggregates%3Faccount%3Dtest')
  renderApp('/', '')
  const link = await screen.findByRole('link', { name: 'Google로 다시 로그인' })
  expect(new URL(link.getAttribute('href')!, window.location.origin).searchParams.get('return_to')).toBe('/aggregates?account=test')
})
