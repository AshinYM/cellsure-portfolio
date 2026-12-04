// 받은 알림함(받는 사람 쪽 Ping·리마인드·반려, 12/4부터 경영기획 검토 요청 도착·Agent 제안). 계약은 BE와 맞춘 초안이며 OpenAPI 반영 전이다
// (PM 결정 12/1: 조직별 방, 읽기 전용, 로그인 때 모달. 12/4: 경영기획 직접 수신 알림 추가, 조직 없는 알림은 전사 방).
// 경로: GET /notifications/inbox, POST /notifications/inbox/read. OpenAPI에 들어오면 schema.ts 생성 타입으로 바꾼다.
import { ledgerLabel } from '../domain/format'

export type InboxKind = 'PING' | 'REMINDER' | 'REJECTED' | 'AGENT_PROPOSAL' | 'REVIEW_REQUESTED'

/** 조직 없는 알림(버전 없는 집계 확정 제안 등)을 모으는 전사 방 키. 읽음 처리는 company_wide로 한다 */
export const COMPANY_ROOM = 'company'
export const COMPANY_ROOM_NAME = '전사'

export const INBOX_UPDATED_EVENT = 'cellsure:inbox-updated'

/** 내가 받은 알림 한 건. 서버가 조직·원장·보낸 사람 이름을 붙여 준다. */
export interface InboxItem {
  notification_id: string
  notification_kind: InboxKind
  /** 방 조직. 조직 배정 → 버전의 원장 조직. 둘 다 없으면 null(전사 방) */
  organization_id: string | null
  organization_name: string | null
  document_version_id: string | null
  ledger_name: string | null
  document_version_version_no: number | null
  /** 수동 Ping을 보낸 경영기획 이름. 자동 Ping·리마인드는 null */
  sender_display_name: string | null
  /** 반려 사유(review_events 코멘트). 반려가 아니면 null */
  review_event_review_comment: string | null
  /** Agent 제안 알림이면 제안 ID(확인 링크). 아니면 null */
  agent_proposal_id?: string | null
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

export const INBOX_KIND_LABEL: Record<InboxKind, string> = { PING: 'Ping', REMINDER: '리마인드', REJECTED: '반려', AGENT_PROPOSAL: 'Agent 제안', REVIEW_REQUESTED: '검토 요청' }
export const INBOX_KIND_TONE: Record<InboxKind, string> = { PING: 'pending', REMINDER: 'muted', REJECTED: 'rejected', AGENT_PROPOSAL: 'queue', REVIEW_REQUESTED: 'queue' }

const EXTRA_NOTIFICATION_KIND_LABEL: Record<string, string> = {}

/** 받은 알림·제출 현황 최근 알림에서 공통으로 쓰는 알림 유형 한글 표기. 알 수 없는 코드는 원시 enum 대신 "알림"으로 적는다. */
export function inboxKindLabel(kind: string | null | undefined): string {
  if (!kind) return '알림'
  if (kind in INBOX_KIND_LABEL) return INBOX_KIND_LABEL[kind as InboxKind]
  return EXTRA_NOTIFICATION_KIND_LABEL[kind] ?? '알림'
}

const time = (iso: string) => Date.parse(iso)
const isUnread = (item: InboxItem) => item.notification_read_at === null

/** 알림이 들어갈 방 키: 조직 ID, 조직이 없으면 전사 방 */
export const inboxRoomId = (item: InboxItem): string => item.organization_id ?? COMPANY_ROOM

export function inboxRooms(items: readonly InboxItem[]): InboxRoom[] {
  const groups = new Map<string, InboxItem[]>()
  for (const item of items) groups.set(inboxRoomId(item), [...(groups.get(inboxRoomId(item)) ?? []), item])
  const rooms = [...groups.entries()].map(([roomId, group]): InboxRoom => {
    const sorted = group.toSorted((a, b) => time(a.notification_scheduled_at) - time(b.notification_scheduled_at))
    const last = sorted.at(-1)!
    return { organization_id: roomId, organization_name: last.organization_name ?? COMPANY_ROOM_NAME, unread: sorted.filter(isUnread).length, last_at: last.notification_scheduled_at, items: sorted }
  })
  return rooms.toSorted((a, b) => Number(b.unread > 0) - Number(a.unread > 0) || time(b.last_at) - time(a.last_at))
}

function versionName(item: InboxItem): string {
  if (!item.ledger_name) return '제출한 버전'
  const name = ledgerLabel(item.ledger_name)
  return item.document_version_version_no == null ? name : `${name} v${item.document_version_version_no}`
}

export function inboxMessage(item: InboxItem): string {
  const name = versionName(item)
  if (item.notification_kind === 'REMINDER') return `${name}의 소명이 아직 없습니다. 마감 전에 작성해 주세요.`
  if (item.notification_kind === 'REJECTED') return item.review_event_review_comment ? `${name}이 반려되었습니다. 사유: ${item.review_event_review_comment}` : `${name}이 반려되었습니다.`
  if (item.notification_kind === 'REVIEW_REQUESTED') return `${name}의 소명이 검토 큐에 들어왔습니다. 갭·소명을 검토해 주세요.`
  if (item.notification_kind === 'AGENT_PROPOSAL') return `${item.document_version_id ? `${name}에 대해 ` : ''}Agent가 확인할 제안을 올렸습니다. 내용을 확인하고 확정하거나 버려 주세요.`
  return `${name}에 기준을 넘는 갭이 있습니다. 소명을 작성해 주세요.`
}

export const inboxSender = (item: InboxItem): string => item.sender_display_name ?? 'CellSure 자동 알림'

export function inboxLink(item: InboxItem): string | null {
  if (item.notification_kind === 'AGENT_PROPOSAL') return item.agent_proposal_id ? `/agent?proposal=${encodeURIComponent(item.agent_proposal_id)}` : null
  return item.document_version_id ? `/versions/${encodeURIComponent(item.document_version_id)}/gaps` : null
}

/** 알림 바로가기 단추 글. Agent 제안은 제안 확인, 나머지는 갭·소명(경영기획은 검토) */
export function inboxLinkLabel(isPlanning = false, kind?: string): string {
  if (kind === 'AGENT_PROPOSAL') return '제안 확인하기'
  return isPlanning ? '갭·소명 검토 열기' : '갭·소명 열기'
}

/** 받은 알림 패널을 여는 주소 값. 제출 현황의 org(조직 필터)와 겹치지 않게 inbox_org를 쓴다 */
export const INBOX_PARAM = 'inbox'
export const INBOX_ORG_PARAM = 'inbox_org'

export function inboxPath(organizationId?: string | null): string {
  const params = new URLSearchParams({ [INBOX_PARAM]: '1' })
  if (organizationId) params.set(INBOX_ORG_PARAM, organizationId)
  return `/submissions?${params}`
}
