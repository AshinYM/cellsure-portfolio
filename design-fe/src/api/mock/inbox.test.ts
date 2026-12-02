import { beforeEach, expect, test } from 'vitest'
import { api } from '../endpoints'
import { installMockServer, type MockServer } from './server'
import { MOCK_USER_KEY } from './shared'

let server: MockServer
const as = (userId: string) => localStorage.setItem(MOCK_USER_KEY, userId)

beforeEach(() => {
  server = installMockServer()
})

test('조직 담당자는 자기가 받은 알림만 조직·원장 이름과 함께 받는다', async () => {
  // Arrange
  as('u-a1')

  // Act
  const items = await api.inbox()

  // Assert
  expect(items.map((i) => i.notification_kind)).toEqual(['PING'])
  expect(items[0]).toMatchObject({ organization_id: 'org-a', notification_read_at: null, sender_display_name: null })
  expect(items[0].organization_name).toBeTruthy()
  expect(items[0].ledger_name).toBeTruthy()
})

test('반려 알림에는 반려 사유가 붙는다', async () => {
  as('u-b1')

  const [rejected] = await api.inbox()

  expect(rejected.notification_kind).toBe('REJECTED')
  const event = server.db.reviewEvents.find((e) => e.review_event_id === server.db.notifications.find((n) => n.notification_kind === 'REJECTED')!.review_event_id)!
  expect(rejected.review_event_review_comment).toBe(event.review_event_review_comment)
})

test('경영기획은 받는 알림이 없으면 빈 목록을 받는다', async () => {
  as('u-p1')

  expect(await api.inbox()).toEqual([])
})

test('조직 방을 읽음 처리하면 그 조직의 내 알림만 읽음이 되고 안 읽은 목록에서 빠진다', async () => {
  as('u-a1')

  const result = await api.markInboxRead('org-a')

  expect(result.read_count).toBe(1)
  expect(await api.inbox({ unreadOnly: true })).toEqual([])
  expect((await api.inbox())[0].notification_read_at).not.toBeNull()
  as('u-b1')
  expect(await api.inbox({ unreadOnly: true })).toHaveLength(1)
})

test('이미 읽은 방을 다시 읽음 처리하면 0건이다', async () => {
  as('u-a1')
  await api.markInboxRead('org-a')

  expect((await api.markInboxRead('org-a')).read_count).toBe(0)
})
