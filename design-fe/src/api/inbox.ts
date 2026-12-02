// 받은 알림함(받는 사람 쪽 Ping·리마인드·반려). 계약은 BE와 맞춘 초안이며 OpenAPI 반영 전이다(PM 결정 12/1: 조직별 방, 읽기 전용, 로그인 때 모달).
// 경로: GET /notifications/inbox, POST /notifications/inbox/read. OpenAPI에 들어오면 schema.ts 생성 타입으로 바꾼다.

export type InboxKind = 'PING' | 'REMINDER' | 'REJECTED'

export const INBOX_UPDATED_EVENT = 'cellsure:inbox-updated'

/** 내가 받은 알림 한 건. 서버가 조직·원장·보낸 사람 이름을 붙여 준다. */
export interface InboxItem {
  notification_id: string
  notification_kind: InboxKind
  organization_id: string
  organization_name: string
  document_version_id: string | null
  ledger_name: string | null
  document_version_version_no: number | null
  /** 수동 Ping을 보낸 경영기획 이름. 자동 Ping·리마인드는 null */
  sender_display_name: string | null
  /** 반려 사유(review_events 코멘트). 반려가 아니면 null */
  review_event_review_comment: string | null
  notification_scheduled_at: string
  /** 내가 읽은 시각. 안 읽었으면 null */
  notification_read_at: string | null
}

export interface InboxReadResult {
  read_count: number
}

/** 조직 하나의 대화방. 알림은 오래된 것부터(메신저처럼 아래가 최신). */
export interface InboxRoom {
  organization_id: string
  organization_name: string
  unread: number
  last_at: string
  items: InboxItem[]
}

export const INBOX_KIND_LABEL: Record<InboxKind, string> = { PING: 'Ping', REMINDER: '리마인드', REJECTED: '반려' }

const time = (iso: string) => Date.parse(iso)
const isUnread = (item: InboxItem) => item.notification_read_at === null

export function inboxRooms(items: readonly InboxItem[]): InboxRoom[] {
  const groups = new Map<string, InboxItem[]>()
  for (const item of items) groups.set(item.organization_id, [...(groups.get(item.organization_id) ?? []), item])
  const rooms = [...groups.values()].map((group): InboxRoom => {
    const sorted = group.toSorted((a, b) => time(a.notification_scheduled_at) - time(b.notification_scheduled_at))
    const last = sorted.at(-1)!
    return { organization_id: last.organization_id, organization_name: last.organization_name, unread: sorted.filter(isUnread).length, last_at: last.notification_scheduled_at, items: sorted }
  })
  return rooms.toSorted((a, b) => Number(b.unread > 0) - Number(a.unread > 0) || time(b.last_at) - time(a.last_at))
}

export const inboxUnread = (items: readonly InboxItem[]): InboxItem[] => items.filter(isUnread)

function versionName(item: InboxItem): string {
  if (!item.ledger_name) return '제출한 버전'
  return item.document_version_version_no == null ? item.ledger_name : `${item.ledger_name} v${item.document_version_version_no}`
}

export function inboxMessage(item: InboxItem): string {
  const name = versionName(item)
  if (item.notification_kind === 'REMINDER') return `${name}의 소명이 아직 없습니다. 마감 전에 작성해 주세요.`
  if (item.notification_kind === 'REJECTED') return item.review_event_review_comment ? `${name}이 반려되었습니다. 사유: ${item.review_event_review_comment}` : `${name}이 반려되었습니다.`
  return `${name}에 기준을 넘는 갭이 있습니다. 소명을 작성해 주세요.`
}

export const inboxSender = (item: InboxItem): string => item.sender_display_name ?? 'CellSure 자동 알림'

export const inboxLink = (item: InboxItem): string | null => (item.document_version_id ? `/versions/${encodeURIComponent(item.document_version_id)}/gaps` : null)
