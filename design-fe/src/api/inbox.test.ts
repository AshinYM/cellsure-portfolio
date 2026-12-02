import { describe, expect, test } from 'vitest'
import { inboxLink, inboxMessage, inboxRooms, inboxSender, type InboxItem } from './inbox'

const item = (over: Partial<InboxItem>): InboxItem => ({
  notification_id: 'n-1',
  notification_kind: 'PING',
  organization_id: 'org-a',
  organization_name: '조직A',
  document_version_id: 'ver-1',
  ledger_name: '판관비 원장',
  document_version_version_no: 3,
  sender_display_name: null,
  review_event_review_comment: null,
  notification_scheduled_at: '2026-11-08T16:00:00+09:00',
  notification_read_at: null,
  ...over,
})

describe('inboxRooms', () => {
  test('조직별로 방을 묶고 방 안의 알림은 오래된 것부터 둔다', () => {
    // Arrange
    const items = [
      item({ notification_id: 'n-2', notification_scheduled_at: '2026-11-09T10:00:00+09:00' }),
      item({ notification_id: 'n-1', notification_scheduled_at: '2026-11-08T10:00:00+09:00' }),
      item({ notification_id: 'n-3', organization_id: 'org-b', organization_name: '조직B' }),
    ]

    // Act
    const rooms = inboxRooms(items)

    // Assert
    const roomA = rooms.find((room) => room.organization_id === 'org-a')!
    expect(rooms).toHaveLength(2)
    expect(roomA.items.map((i) => i.notification_id)).toEqual(['n-1', 'n-2'])
    expect(roomA.last_at).toBe('2026-11-09T10:00:00+09:00')
  })

  test('안 읽은 알림이 있는 방을 먼저, 그다음 최근 알림 순으로 둔다', () => {
    const items = [
      item({ notification_id: 'n-1', organization_id: 'org-a', notification_scheduled_at: '2026-11-10T10:00:00+09:00', notification_read_at: '2026-11-10T11:00:00+09:00' }),
      item({ notification_id: 'n-2', organization_id: 'org-b', notification_scheduled_at: '2026-11-01T10:00:00+09:00' }),
      item({ notification_id: 'n-3', organization_id: 'org-c', notification_scheduled_at: '2026-11-05T10:00:00+09:00' }),
    ]

    const rooms = inboxRooms(items)

    expect(rooms.map((room) => [room.organization_id, room.unread])).toEqual([['org-c', 1], ['org-b', 1], ['org-a', 0]])
  })

  test('알림이 없으면 방도 없다', () => {
    expect(inboxRooms([])).toEqual([])
  })
})

describe('inboxMessage', () => {
  test('Ping은 원장·버전과 함께 소명을 요청하는 문장이 된다', () => {
    expect(inboxMessage(item({}))).toBe('판관비 원장 v3에 기준을 넘는 갭이 있습니다. 소명을 작성해 주세요.')
  })

  test('리마인드는 아직 소명이 없다고 알린다', () => {
    expect(inboxMessage(item({ notification_kind: 'REMINDER' }))).toBe('판관비 원장 v3의 소명이 아직 없습니다. 마감 전에 작성해 주세요.')
  })

  test('반려는 사유가 있으면 함께 보인다', () => {
    expect(inboxMessage(item({ notification_kind: 'REJECTED', review_event_review_comment: '광고선전비 근거 보완' }))).toBe('판관비 원장 v3이 반려되었습니다. 사유: 광고선전비 근거 보완')
    expect(inboxMessage(item({ notification_kind: 'REJECTED' }))).toBe('판관비 원장 v3이 반려되었습니다.')
  })

  test('원장 정보가 없으면 버전 이름 없이 문장을 만든다', () => {
    expect(inboxMessage(item({ ledger_name: null, document_version_version_no: null }))).toBe('제출한 버전에 기준을 넘는 갭이 있습니다. 소명을 작성해 주세요.')
  })
})

describe('inboxSender', () => {
  test('보낸 사람이 없으면 자동 발송으로 적는다', () => {
    expect(inboxSender(item({}))).toBe('CellSure 자동 알림')
    expect(inboxSender(item({ sender_display_name: '경영기획1' }))).toBe('경영기획1')
  })
})

describe('inboxLink', () => {
  test('버전이 있으면 갭·소명 화면으로, 없으면 링크가 없다', () => {
    expect(inboxLink(item({}))).toBe('/versions/ver-1/gaps')
    expect(inboxLink(item({ document_version_id: null }))).toBeNull()
  })
})
