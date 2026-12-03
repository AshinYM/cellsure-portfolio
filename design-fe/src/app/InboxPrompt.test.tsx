import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { api } from '../api/endpoints'
import type { InboxItem } from '../api/inbox'
import { renderApp, versionId } from '../test/app'

afterEach(() => {
  vi.restoreAllMocks()
  sessionStorage.clear()
})

const makeItem = (over: Partial<InboxItem>): InboxItem => ({
  notification_id: 'n-extra-1',
  notification_kind: 'PING',
  organization_id: 'org-a',
  organization_name: 'ORG-A',
  document_version_id: 'ver-1',
  ledger_name: 'ORG-A · 첨부1 · 2026',
  document_version_version_no: 3,
  sender_display_name: '경영기획1',
  review_event_review_comment: null,
  notification_scheduled_at: '2026-11-09T10:00:00+09:00',
  notification_read_at: null,
  ...over,
})

test('업무 홈에서 보지 않은 알림이 눈에 띄는 모달로 유형·보낸 사람·이동 링크와 함께 뜬다', async () => {
  renderApp('/home', 'u-a1', undefined, false, true)

  const dialog = await screen.findByRole('dialog', { name: '읽지 않은 알림 1건' })
  expect(dialog.className).toContain('inbox-prompt-dialog')
  expect(within(dialog).getByText('Ping')).toBeTruthy()
  expect(within(dialog).getByText('CellSure 자동 알림')).toBeTruthy()
  expect(within(dialog).getByRole('link', { name: '갭·소명 열기' })).toBeTruthy()
})

test('이전 화면에서 남긴 알림 팝업 기록 때문에 새 Ping을 숨기지 않는다', async () => {
  sessionStorage.setItem('cellsure.inbox.prompted', '1')
  vi.spyOn(api, 'inbox').mockResolvedValue([makeItem({ notification_id: 'n-new-ping' })])
  renderApp('/home', 'u-a1', undefined, false, true)

  const dialog = await screen.findByRole('dialog', { name: '읽지 않은 알림 1건' })
  expect(within(dialog).getByText('Ping')).toBeTruthy()
})

test('동일 알림은 업무 홈에 다시 들어와도 중복 모달을 띄우지 않고, 새 알림만 다시 알린다', async () => {
  const first = makeItem({ notification_id: 'n-same-1' })
  const second = makeItem({ notification_id: 'n-new-2', notification_kind: 'REJECTED', review_event_review_comment: '근거 보완' })
  const inboxSpy = vi.spyOn(api, 'inbox').mockResolvedValue([first])

  renderApp('/home', 'u-a1', undefined, false, true)
  const dialog = await screen.findByRole('dialog', { name: '읽지 않은 알림 1건' })
  fireEvent.click(within(dialog).getByRole('button', { name: '나중에' }))
  await waitFor(() => expect(screen.queryByRole('dialog', { name: /읽지 않은 알림/ })).toBeNull())

  // 다른 화면으로 이동했다가 업무 홈으로 돌아와도 같은 알림이면 모달을 띄우지 않는다.
  fireEvent.click(screen.getByRole('link', { name: '제출 현황' }))
  await screen.findByRole('heading', { level: 1, name: '제출 현황' })
  fireEvent.click(screen.getByRole('link', { name: '업무 홈' }))
  await screen.findByRole('heading', { level: 1, name: '업무 홈' })
  await new Promise((resolve) => setTimeout(resolve, 20))
  expect(screen.queryByRole('dialog', { name: /읽지 않은 알림/ })).toBeNull()

  // 새 알림이 추가되면 이전에 본 알림은 빼고 새 알림만 모달에 띄운다.
  inboxSpy.mockResolvedValue([second, first])
  fireEvent.click(screen.getByRole('link', { name: '제출 현황' }))
  await screen.findByRole('heading', { level: 1, name: '제출 현황' })
  fireEvent.click(screen.getByRole('link', { name: '업무 홈' }))
  const nextDialog = await screen.findByRole('dialog', { name: '읽지 않은 알림 1건' })
  expect(within(nextDialog).getByText('반려')).toBeTruthy()
  expect(within(nextDialog).getByText(/근거 보완/)).toBeTruthy()
  expect(within(nextDialog).queryByText('Ping')).toBeNull()
})

test('업무 홈이 아닌 받은 알림함이나 제출 현황에서는 변동 모달을 띄우지 않는다', async () => {
  renderApp('/submissions', 'u-a1', undefined, false, true)
  await screen.findByRole('heading', { level: 1, name: '제출 현황' })
  await new Promise((resolve) => setTimeout(resolve, 20))
  expect(screen.queryByRole('dialog', { name: /읽지 않은 알림/ })).toBeNull()
})

test('경영기획 역할도 읽지 않은 알림이 있으면 업무 홈 모달에서 검토 화면 링크로 이동할 수 있다', async () => {
  const server = renderApp('/home', 'u-p1', undefined, false, true)
  const targetVersionId = versionId(server, 'led-a', 3)
  document.body.innerHTML = ''
  sessionStorage.clear()
  vi.spyOn(api, 'inbox').mockResolvedValue([makeItem({ notification_id: 'n-plan-1', document_version_id: targetVersionId })])

  renderApp('/home', 'u-p1', server, false, true)
  const dialog = await screen.findByRole('dialog', { name: '읽지 않은 알림 1건' })
  const link = within(dialog).getByRole('link', { name: '갭·소명 검토 열기' })
  expect(link.getAttribute('href')).toBe(`/versions/${targetVersionId}/gaps`)

  fireEvent.click(link)
  await waitFor(() => expect(screen.getByTestId('location').textContent).toBe(`/versions/${targetVersionId}/gaps`))
  expect(screen.queryByRole('dialog', { name: /읽지 않은 알림/ })).toBeNull()
})

test('받은 알림이 비어 있으면 조직 담당자·경영기획 모두 업무 홈 모달이 뜨지 않는다', async () => {
  vi.spyOn(api, 'inbox').mockResolvedValue([])
  renderApp('/home', 'u-a1', undefined, false, true)
  await screen.findByRole('heading', { level: 1, name: '업무 홈' })
  await new Promise((resolve) => setTimeout(resolve, 20))
  expect(screen.queryByRole('dialog', { name: /읽지 않은 알림/ })).toBeNull()
})
