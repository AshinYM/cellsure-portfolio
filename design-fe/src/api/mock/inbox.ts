// 목 서버의 받은 알림함(BE 계약 초안: GET /notifications/inbox, POST /notifications/inbox/read).
// 받는 사람 = 알림의 조직 배정(organization_member)이 나인 경우, 또는 배정 없이 나에게 직접 온 경우(경영기획, 12/4).
// 방은 배정 조직 → 버전의 원장 조직 → 없으면 전사(organization_id null). 읽음은 알림 행마다 받는 사람 한 명의 상태다.
import type * as S from '../schema'
import type { InboxItem, InboxKind, InboxReadResult } from '../inbox'
import { fail, now, type Ctx, type Route } from './context'
import type { Db, MockNotification } from './db'

const INBOX_KINDS: ReadonlySet<string> = new Set<InboxKind>(['PING', 'REMINDER', 'REJECTED', 'AGENT_PROPOSAL', 'REVIEW_REQUESTED'])

const readsOf = (db: Db): Record<string, string> => db.inboxReads ?? {}

function myNotifications(db: Db, me: S.User): MockNotification[] {
  const myMemberIds = new Set(db.memberships.filter((m) => m.app_user_id === me.app_user_id).map((m) => m.organization_member_id))
  return db.notifications.filter((n) => INBOX_KINDS.has(n.notification_kind) && (n.organization_member_id !== null
    ? myMemberIds.has(n.organization_member_id)
    : n.recipient_app_user_id === me.app_user_id))
}

function roomOrganization(db: Db, n: MockNotification): string | null {
  const member = db.memberships.find((m) => m.organization_member_id === n.organization_member_id)
  if (member) return member.organization_id
  const version = db.versions.find((v) => v.document_version_id === n.document_version_id)
  return db.ledgers.find((l) => l.ledger_id === version?.ledger_id)?.organization_id ?? null
}

function toItem(db: Db, n: MockNotification): InboxItem {
  const organizationId = roomOrganization(db, n)
  const version = db.versions.find((v) => v.document_version_id === n.document_version_id)
  const ledger = db.ledgers.find((l) => l.ledger_id === version?.ledger_id)
  const event = db.reviewEvents.find((e) => e.review_event_id === n.review_event_id)
  return {
    notification_id: n.notification_id,
    notification_kind: n.notification_kind as InboxKind,
    organization_id: organizationId,
    organization_name: organizationId ? db.orgs.find((o) => o.organization_id === organizationId)?.organization_name ?? organizationId : null,
    document_version_id: n.document_version_id,
    ledger_name: ledger?.ledger_name ?? null,
    document_version_version_no: version?.document_version_version_no ?? null,
    sender_display_name: db.users.find((u) => u.app_user_id === n.app_user_id)?.app_user_display_name ?? null,
    review_event_review_comment: n.notification_kind === 'REJECTED' ? event?.review_event_review_comment ?? null : null,
    agent_proposal_id: n.agent_proposal_id ?? null,
    notification_scheduled_at: n.notification_scheduled_at,
    notification_read_at: readsOf(db)[n.notification_id] ?? null,
  }
}

function inbox({ db, me, query }: Ctx): InboxItem[] {
  const items = myNotifications(db, me).map((n) => toItem(db, n))
  const filtered = query.get('unread_only') === 'true' ? items.filter((i) => i.notification_read_at === null) : items
  return filtered.toSorted((a, b) => Date.parse(b.notification_scheduled_at) - Date.parse(a.notification_scheduled_at))
}

/** 조직 방은 organization_id, 조직 없는 전사 방은 company_wide=true. 둘 중 하나만 */
function markRead({ db, me, json }: Ctx): InboxReadResult {
  const organizationId = json.organization_id
  const companyWide = json.company_wide === true
  const hasOrganization = typeof organizationId === 'string' && organizationId !== ''
  if (hasOrganization === companyWide) return fail(400, 'INVALID_REQUEST', 'organization_id와 company_wide 중 하나만 보내 주세요.')
  const reads = readsOf(db)
  const target = companyWide ? null : organizationId
  const unread = myNotifications(db, me).filter((n) => toItem(db, n).organization_id === target && !reads[n.notification_id])
  const at = now()
  db.inboxReads = { ...reads, ...Object.fromEntries(unread.map((n) => [n.notification_id, at])) }
  return { read_count: unread.length }
}

export const inboxRoutes: Route[] = [
  ['GET', /^\/notifications\/inbox$/, inbox],
  ['POST', /^\/notifications\/inbox\/read$/, markRead],
]
