import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { expect, test } from 'vitest'
import { INBOX_SEEN_IDS_KEY } from '../app/InboxPrompt'
import { renderApp, versionId } from '../test/app'

test('조직 담당자가 받은 알림을 열면 조직 방의 알림이 메신저처럼 보이고 읽음 처리된다', async () => {
  // Arrange
  const server = renderApp('/inbox', 'u-a1')

  // Act
  const rooms = await screen.findByRole('list', { name: '알림 방' })

  // Assert
  expect(within(rooms).getAllByRole('listitem')).toHaveLength(1)
  const messages = await screen.findByRole('list', { name: '알림 메시지' })
  const [message] = within(messages).getAllByRole('listitem')
  expect(within(message).getByText('CellSure 자동 알림')).toBeTruthy()
  expect(within(message).getByText(/기준을 넘는 갭이 있습니다/)).toBeTruthy()
  expect(within(message).getByRole('link', { name: '갭·소명 열기' }).getAttribute('href')).toBe(`/versions/${versionId(server, 'led-a', 3)}/gaps`)
  await waitFor(() => expect(Object.keys(server.db.inboxReads ?? {})).toHaveLength(1))
  await waitFor(() => expect(screen.getByTestId('location').textContent).toBe('/inbox?org=org-a'))
})

test('반려 알림은 사유와 함께 보인다', async () => {
  const server = renderApp('/inbox', 'u-b1')
  const eventId = server.db.notifications.find((n) => n.notification_kind === 'REJECTED')!.review_event_id
  const comment = server.db.reviewEvents.find((e) => e.review_event_id === eventId)!.review_event_review_comment!

  const messages = await screen.findByRole('list', { name: '알림 메시지' })

  expect(within(messages).getByText('반려')).toBeTruthy()
  expect(within(messages).getByText(`사유: ${comment}`, { exact: false })).toBeTruthy()
})

test('받은 알림이 없으면 빈 안내가 보인다', async () => {
  renderApp('/inbox', 'u-p1')

  expect(await screen.findByText('받은 알림이 없습니다')).toBeTruthy()
  expect(screen.getByRole('link', { name: '제출 현황에서 Ping 보내기' }).getAttribute('href')).toBe('/submissions?status=reason')
})

test('받은 알림은 안 읽음과 유형 중 한 필터만 선택된다', async () => {
  renderApp('/inbox', 'u-a1')
  const filters = await screen.findByRole('search', { name: '알림 필터' })

  fireEvent.click(within(filters).getByRole('button', { name: '안 읽음' }))
  expect(within(filters).getByRole('button', { name: '안 읽음' }).getAttribute('aria-pressed')).toBe('true')
  expect(screen.getByRole('link', { name: '갭·소명 열기' }).className).toBe('btn tonal')

  fireEvent.click(within(filters).getByRole('button', { name: '반려' }))
  expect(within(filters).getAllByRole('button', { pressed: true }).map((button) => button.textContent)).toEqual(['반려'])
  expect(screen.getByText('조건에 맞는 알림이 없습니다')).toBeTruthy()
  fireEvent.click(within(filters).getByRole('button', { name: '안 읽음' }))
  expect(within(filters).getAllByRole('button', { pressed: true }).map((button) => button.textContent)).toEqual(['안 읽음'])
  expect(screen.getByRole('link', { name: '갭·소명 열기' })).toBeTruthy()
  fireEvent.click(within(filters).getByRole('button', { name: '반려' }))
  fireEvent.click(screen.getByRole('button', { name: '필터 초기화' }))
  expect(screen.getByRole('link', { name: '갭·소명 열기' })).toBeTruthy()
})

test('로그인 알림 모달에서 받은 알림의 소명 화면으로 바로 이동한다', async () => {
  const server = renderApp('/home', 'u-a1', undefined, false, true)
  const dialog = await screen.findByRole('dialog', { name: '읽지 않은 알림 1건' })

  fireEvent.click(within(dialog).getByRole('link', { name: '갭·소명 열기' }))

  await waitFor(() => expect(screen.getByTestId('location').textContent).toBe(`/versions/${versionId(server, 'led-a', 3)}/gaps`))
  expect(screen.queryByRole('dialog', { name: /읽지 않은 알림/ })).toBeNull()
  expect(JSON.parse(sessionStorage.getItem(INBOX_SEEN_IDS_KEY) ?? '{}')).toEqual({ 'u-a1': [expect.any(String)] })
})

test('왼쪽 메뉴에 미읽음 배지가 있는 받은 알림 링크가 있다', async () => {
  renderApp('/home', 'u-a1')

  const badge = await screen.findByLabelText('안 읽은 알림 1건')
  expect(badge.closest('a')).toBe(screen.getByRole('link', { name: /^받은 알림/ }))
})

test('로그인하면 안 읽은 알림을 모달로 보이고 알림함 열기로 그 방에 간다', async () => {
  renderApp('/home', 'u-a1', undefined, false, true)

  const dialog = await screen.findByRole('dialog', { name: '읽지 않은 알림 1건' })
  expect(within(dialog).getByText(/기준을 넘는 갭이 있습니다/)).toBeTruthy()
  fireEvent.click(within(dialog).getByRole('button', { name: '알림함 열기' }))

  await waitFor(() => expect(screen.getByTestId('location').textContent).toBe('/inbox?org=org-a'))
  expect(JSON.parse(sessionStorage.getItem(INBOX_SEEN_IDS_KEY) ?? '{}')).toEqual({ 'u-a1': [expect.any(String)] })
})

test('모달은 한 번 닫으면 같은 세션에서 다시 뜨지 않는다', async () => {
  renderApp('/home', 'u-a1', undefined, false, true)
  const dialog = await screen.findByRole('dialog', { name: '읽지 않은 알림 1건' })

  fireEvent.click(within(dialog).getByRole('button', { name: '나중에' }))

  await waitFor(() => expect(screen.queryByRole('dialog', { name: /읽지 않은 알림/ })).toBeNull())
  expect(JSON.parse(sessionStorage.getItem(INBOX_SEEN_IDS_KEY) ?? '{}')).toEqual({ 'u-a1': [expect.any(String)] })
})

test('안 읽은 알림이 없으면 모달이 뜨지 않는다', async () => {
  renderApp('/home', 'u-p1', undefined, false, true)

  await screen.findByRole('link', { name: '받은 알림' })
  await new Promise((resolve) => setTimeout(resolve, 20))
  expect(screen.queryByRole('dialog', { name: /읽지 않은 알림/ })).toBeNull()
})
