import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { expect, test } from 'vitest'
import { INBOX_SEEN_IDS_KEY } from '../app/InboxPrompt'
import { installMockServer, type MockServer } from '../api/mock/server'
import { renderApp, versionId } from '../test/app'

const location = () => screen.getByTestId('location').textContent ?? ''
const inboxButton = () => screen.findByRole('button', { name: /^받은 알림/ })

test('사이드바에는 받은 알림 메뉴가 없고 제출 현황 위에 미읽음 배지가 붙은 받은 알림 버튼이 있다', async () => {
  renderApp('/submissions', 'u-a1')

  const button = await inboxButton()
  await waitFor(() => expect(within(button).getByLabelText('안 읽은 알림 1건').textContent).toBe('1'))
  const side = screen.getByRole('navigation', { name: '주 메뉴' })
  expect(within(side).queryByRole('link', { name: /받은 알림/ })).toBeNull()
})

test('조직 담당자가 받은 알림을 열면 제출 현황 안에 조직 방이 열리고 읽음 처리 후 배지가 사라진다', async () => {
  // Arrange
  const server = renderApp('/submissions', 'u-a1')
  await waitFor(async () => expect(within(await inboxButton()).queryByLabelText('안 읽은 알림 1건')).toBeTruthy())

  // Act
  fireEvent.click(await inboxButton())

  // Assert
  const panel = await screen.findByRole('region', { name: '받은 알림' })
  expect(within(panel).getAllByRole('listitem', { hidden: false }).length).toBeGreaterThan(0)
  const messages = await within(panel).findByRole('list', { name: '알림 메시지' })
  const [message] = within(messages).getAllByRole('listitem')
  expect(within(message).getByText('CellSure 자동 알림')).toBeTruthy()
  expect(within(message).getByText(/기준을 넘는 갭이 있습니다/)).toBeTruthy()
  expect(within(message).getByRole('link', { name: '갭·소명 열기' }).getAttribute('href')).toBe(`/versions/${versionId(server, 'led-a', 3)}/gaps`)
  await waitFor(() => expect(Object.keys(server.db.inboxReads ?? {})).toHaveLength(1))
  await waitFor(() => expect(location()).toBe('/submissions?inbox=1&inbox_org=org-a'))
  await waitFor(async () => expect(within(await inboxButton()).queryByLabelText(/안 읽은 알림/)).toBeNull())
})

test('알림 패널을 닫으면 보고 있던 회차와 제출 필터가 그대로 남는다', async () => {
  renderApp('/submissions?status=reason&cycle=cycle-2026-11', 'u-p1')
  const filters = await screen.findByRole('search', { name: '제출 대상 좁히기' })
  const pressedBefore = within(filters).getAllByRole('button', { pressed: true }).map((button) => button.textContent)

  fireEvent.click(await inboxButton())
  await screen.findByRole('region', { name: '받은 알림' })
  fireEvent.click(screen.getByRole('button', { name: '알림 닫기' }))

  expect(screen.queryByRole('region', { name: '받은 알림' })).toBeNull()
  expect(location()).toBe('/submissions?status=reason&cycle=cycle-2026-11')
  const after = screen.getByRole('search', { name: '제출 대상 좁히기' })
  expect(within(after).getAllByRole('button', { pressed: true }).map((button) => button.textContent)).toEqual(pressedBefore)
})

test('받은 알림은 누를 때마다 패널을 열고 닫으며 ON/OFF 글자 없이 눌림 상태로만 보인다', async () => {
  renderApp('/submissions?status=reason&cycle=cycle-2026-11', 'u-p1')
  const button = await inboxButton()
  expect(button.getAttribute('aria-pressed')).toBe('false')
  expect(button.textContent).not.toMatch(/ON|OFF/)

  fireEvent.click(button)
  await screen.findByRole('region', { name: '받은 알림' })
  expect((await inboxButton()).getAttribute('aria-pressed')).toBe('true')
  expect((await inboxButton()).textContent).not.toMatch(/ON|OFF/)

  fireEvent.click(await inboxButton())
  await waitFor(() => expect(screen.queryByRole('region', { name: '받은 알림' })).toBeNull())
  expect((await inboxButton()).getAttribute('aria-pressed')).toBe('false')
  expect(location()).toBe('/submissions?status=reason&cycle=cycle-2026-11')
})

test('반려 알림은 사유와 함께 보인다', async () => {
  const server = renderApp('/submissions?inbox=1', 'u-b1')
  const eventId = server.db.notifications.find((n) => n.notification_kind === 'REJECTED')!.review_event_id
  const comment = server.db.reviewEvents.find((e) => e.review_event_id === eventId)!.review_event_review_comment!

  const messages = await screen.findByRole('list', { name: '알림 메시지' })

  expect(within(messages).getByText('반려')).toBeTruthy()
  expect(within(messages).getByText(`사유: ${comment}`, { exact: false })).toBeTruthy()
})

test('받은 알림이 없으면 패널에 빈 안내가 보인다', async () => {
  renderApp('/submissions?inbox=1', 'u-p1')

  const panel = await screen.findByRole('region', { name: '받은 알림' })
  expect(await within(panel).findByText('받은 알림이 없습니다')).toBeTruthy()
  expect(within(panel).getByRole('link', { name: 'Ping 설정 열기' }).getAttribute('href')).toBe('/settings')
})

test('받은 알림은 안 읽음과 유형 중 한 필터만 선택된다', async () => {
  renderApp('/submissions?inbox=1', 'u-a1')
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

test('예전 /inbox?org 링크는 제출 현황 알림 패널의 그 조직으로 이어진다', async () => {
  renderApp('/inbox?org=org-a', 'u-a1')

  await waitFor(() => expect(location()).toBe('/submissions?inbox=1&inbox_org=org-a'))
  const panel = await screen.findByRole('region', { name: '받은 알림' })
  expect(await within(panel).findByRole('heading', { name: 'ORG-A' })).toBeTruthy()
})

test('예전 /inbox 링크는 조직 없이 제출 현황 알림 패널을 연다', async () => {
  renderApp('/inbox', 'u-a1')

  await screen.findByRole('region', { name: '받은 알림' })
  expect(location()).toMatch(/^\/submissions\?inbox=1/)
})

test('로그인 알림 모달에서 받은 알림의 소명 화면으로 바로 이동한다', async () => {
  const server = renderApp('/home', 'u-a1', undefined, false, true)
  const dialog = await screen.findByRole('dialog', { name: '읽지 않은 알림 1건' })

  fireEvent.click(within(dialog).getByRole('link', { name: '갭·소명 열기' }))

  await waitFor(() => expect(location()).toBe(`/versions/${versionId(server, 'led-a', 3)}/gaps`))
  expect(screen.queryByRole('dialog', { name: /읽지 않은 알림/ })).toBeNull()
  expect(JSON.parse(sessionStorage.getItem(INBOX_SEEN_IDS_KEY) ?? '{}')).toEqual({ 'u-a1': [expect.any(String)] })
})

test('업무 홈 모달의 알림함 열기는 제출 현황 알림 패널에서 그 조직을 고른다', async () => {
  renderApp('/home', 'u-a1', undefined, false, true)

  const dialog = await screen.findByRole('dialog', { name: '읽지 않은 알림 1건' })
  expect(within(dialog).getByText(/기준을 넘는 갭이 있습니다/)).toBeTruthy()
  fireEvent.click(within(dialog).getByRole('button', { name: '알림함 열기' }))

  await waitFor(() => expect(location()).toBe('/submissions?inbox=1&inbox_org=org-a'))
  const panel = await screen.findByRole('region', { name: '받은 알림' })
  expect(within(panel).getByRole('button', { name: /ORG-A/, pressed: true })).toBeTruthy()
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

  await screen.findByRole('heading', { level: 1, name: '업무 홈' })
  await new Promise((resolve) => setTimeout(resolve, 20))
  expect(screen.queryByRole('dialog', { name: /읽지 않은 알림/ })).toBeNull()
})

/** 경영기획 앞 직접 수신 알림(BE: organization_member 없이 recipient_app_user_id) */
function plannerNotice(server: MockServer, kind: 'REVIEW_REQUESTED' | 'AGENT_PROPOSAL', versionIdOrNull: string | null, extra: Record<string, unknown> = {}) {
  const id = `noti-planner-${server.db.notifications.length + 1}`
  server.db.notifications = [...server.db.notifications, {
    notification_id: id, document_version_id: versionIdOrNull, organization_member_id: null, review_event_id: null, app_user_id: 'u-a1',
    notification_kind: kind, notification_status: 'SENT', notification_attempt_count: 1, notification_scheduled_at: '2026-12-04T05:00:00Z',
    notification_sent_at: '2026-12-04T05:00:00Z', gap_comparison_id: null, notification_updated_at: '2026-12-04T05:00:00Z', notification_row_version: 1,
    recipient_app_user_id: 'u-p1', agent_proposal_id: null, ...extra,
  }]
  return id
}

test('경영기획은 검토 요청 도착과 Agent 제안을 받은 알림에서 조직 방·전사 방으로 받는다', async () => {
  const server = installMockServer()
  const version = versionId(server, 'led-a', 3)
  plannerNotice(server, 'REVIEW_REQUESTED', version)
  const proposalNotice = plannerNotice(server, 'AGENT_PROPOSAL', null, { agent_proposal_id: 'prop-9', app_user_id: null })
  renderApp('/submissions', 'u-p1', server)

  const button = await inboxButton()
  await waitFor(() => expect(within(button).getByLabelText(/안 읽은 알림 \d+건/)).toBeTruthy())
  fireEvent.click(button)
  const panel = await screen.findByRole('region', { name: '받은 알림' })
  const rooms = within(panel).getByRole('list', { name: '알림 방' })
  expect(within(rooms).getByRole('button', { name: /ORG-A/ })).toBeTruthy()
  fireEvent.click(within(rooms).getByRole('button', { name: /ORG-A/ }))
  const review = await within(panel).findByText(/검토 큐에 들어왔습니다/)
  const reviewMsg = review.closest('li')!
  expect(within(reviewMsg).getByText('검토 요청')).toBeTruthy()
  expect(within(reviewMsg).getByRole('link', { name: '갭·소명 검토 열기' }).getAttribute('href')).toBe(`/versions/${version}/gaps`)

  fireEvent.click(within(rooms).getByRole('button', { name: /전사/ }))
  const proposal = (await within(panel).findByText(/확인할 제안을 올렸습니다/)).closest('li')!
  expect(within(proposal).getByText('Agent 제안')).toBeTruthy()
  expect(within(proposal).getByRole('link', { name: '제안 확인하기' }).getAttribute('href')).toBe('/agent?proposal=prop-9')
  // 전사 방을 열면 조직 없이(company_wide) 읽음 처리한다
  await waitFor(() => expect(Object.keys(server.db.inboxReads ?? {})).toContain(proposalNotice))
})
