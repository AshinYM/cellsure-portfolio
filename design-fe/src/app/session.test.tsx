import { act, fireEvent, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { ApiError } from '../api/client'
import { api } from '../api/endpoints'
import { installMockServer } from '../api/mock/server'
import type { Identity, Organization } from '../api/schema'
import { ROLE } from '../domain/codes'
import { renderApp } from '../test/app'

function deferred<T>() {
  let resolve!: (value: T) => void
  const promise = new Promise<T>((done) => { resolve = done })
  return { promise, resolve }
}

afterEach(() => {
  vi.restoreAllMocks()
  vi.useRealTimers()
})

test('경영기획 권한이 회수되면 새 조직 정보가 오기 전에 기존 화면을 닫고 홈으로 이동한다', async () => {
  const server = renderApp('/users')
  await screen.findByRole('heading', { name: '사용자 관리' })
  const organizations = deferred<Organization[]>()
  const loadOrganizations = vi.spyOn(api, 'organizations').mockReturnValueOnce(organizations.promise)
  server.db.users = server.db.users.map((user) => user.app_user_id === 'u-p1' ? { ...user, app_user_role: ROLE.ORG } : user)

  fireEvent(window, new Event('focus'))

  await waitFor(() => expect(loadOrganizations).toHaveBeenCalled())
  expect(screen.queryByRole('heading', { name: '사용자 관리' })).toBeNull()
  expect(screen.queryByRole('link', { name: '사용자 관리' })).toBeNull()
  organizations.resolve([])
  await screen.findByRole('heading', { name: '업무 홈' })
  expect(screen.getByTestId('location').textContent).toBe('/home')
})

test('탭을 열어 둔 조직 담당자에게 경영기획 권한을 주면 새로고침 없이 메뉴를 연다', async () => {
  vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] })
  const server = renderApp('/home', 'u-a1')
  await screen.findByRole('heading', { name: '업무 홈' })
  expect(screen.queryByRole('link', { name: '사용자 관리' })).toBeNull()
  server.db.users = server.db.users.map((user) => user.app_user_id === 'u-a1' ? { ...user, app_user_role: ROLE.PLANNING } : user)

  await act(() => vi.advanceTimersByTimeAsync(10_000))

  expect(await screen.findByRole('link', { name: '사용자 관리' })).toBeTruthy()
})

test('공통 화면에 머무는 동안 권한이 바뀌면 새 조직 범위의 자료로 교체한다', async () => {
  const server = installMockServer()
  const userId = 'u-a1'
  server.db.users = server.db.users.map((user) => user.app_user_id === userId ? { ...user, app_user_role: ROLE.PLANNING } : user)
  renderApp('/submissions', userId, server)
  await screen.findByRole('rowheader', { name: 'ORG-D' })
  const loadRows = vi.spyOn(api, 'submissions')
  server.db.users = server.db.users.map((user) => user.app_user_id === userId ? { ...user, app_user_role: ROLE.ORG } : user)

  fireEvent(window, new Event('focus'))

  await waitFor(() => expect(loadRows).toHaveBeenCalled())
  expect(await screen.findByRole('rowheader', { name: 'ORG-A' })).toBeTruthy()
  expect(screen.queryByRole('rowheader', { name: 'ORG-D' })).toBeNull()
  expect(screen.getByTestId('location').textContent).toBe('/submissions')
})

test('권한 조회 장애는 이전 화면을 유지하고 서버가 접근을 거부하면 내용을 숨긴다', async () => {
  renderApp('/users')
  await screen.findByRole('heading', { name: '사용자 관리' })
  const me = vi.spyOn(api, 'me').mockRejectedValueOnce(new ApiError('NETWORK', '서버에 연결하지 못했습니다.', 0))

  fireEvent(window, new Event('focus'))

  expect(await screen.findByText(/최신 내용을 불러오지 못했습니다/)).toBeTruthy()
  expect(screen.getByRole('heading', { name: '사용자 관리' })).toBeTruthy()

  me.mockRejectedValueOnce(new ApiError('FORBIDDEN', '비활성화된 계정입니다.', 403))
  fireEvent(document, new Event('visibilitychange'))

  expect(await screen.findByText('비활성화된 계정입니다.')).toBeTruthy()
  expect(screen.queryByRole('heading', { name: '사용자 관리' })).toBeNull()
})

test('자기 역할 저장 응답으로 권한을 즉시 내리고 먼저 시작한 세션 응답을 무시한다', async () => {
  const server = renderApp('/users')
  const ownAccount = await screen.findByRole('button', { name: '경영기획 담당자1' })
  server.db.users = server.db.users.map((user) => user.app_user_id === 'u-n1' ? { ...user, app_user_role: ROLE.PLANNING } : user)
  const oldIdentity = await api.me()
  const inFlight = deferred<Identity>()
  const me = vi.spyOn(api, 'me').mockReturnValueOnce(inFlight.promise).mockRejectedValue(new ApiError('NETWORK', '서버에 연결하지 못했습니다.', 0))

  fireEvent(window, new Event('focus'))
  expect(me).toHaveBeenCalledTimes(1)
  fireEvent.click(ownAccount)
  fireEvent.click(screen.getByRole('radio', { name: '조직 담당자' }))
  fireEvent.click(screen.getByRole('button', { name: '저장' }))

  await screen.findByRole('heading', { name: '업무 홈' })
  await act(async () => { inFlight.resolve(oldIdentity) })
  expect(screen.getByTestId('location').textContent).toBe('/home')
  expect(screen.queryByRole('link', { name: '사용자 관리' })).toBeNull()
})
