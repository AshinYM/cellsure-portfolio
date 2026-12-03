import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { api } from '../api/endpoints'
import { INBOX_KIND_TONE, inboxKindLabel, inboxLink, inboxLinkLabel, inboxMessage, inboxSender, type InboxItem } from '../api/inbox'
import { Dialog } from '../components/ui'
import { formatDateTime } from '../domain/format'
import { useSession } from './session'

/** 이 세션에서 모달을 이미 보였는지. 테스트 기본 비활성 플래그와 호환을 유지한다. */
export const INBOX_PROMPTED_KEY = 'cellsure.inbox.prompted'
/** 사용자별로 모달에서 이미 알린 알림 ID 목록. 같은 알림은 중복해서 띄우지 않는다. */
export const INBOX_SEEN_IDS_KEY = 'cellsure.inbox.seen_ids'
/** 모달에 보이는 최대 건수. 나머지는 알림함에서 본다 */
const PROMPT_LIMIT = 5

type SeenMap = Record<string, string[]>

function readSeenMap(): SeenMap | null {
  try {
    const raw = sessionStorage.getItem(INBOX_SEEN_IDS_KEY)
    if (raw == null) return null
    const parsed = JSON.parse(raw) as unknown
    return parsed && typeof parsed === 'object' ? (parsed as SeenMap) : {}
  } catch {
    return {}
  }
}

function isGloballySuppressed(): boolean {
  try {
    return sessionStorage.getItem(INBOX_PROMPTED_KEY) === '1' && sessionStorage.getItem(INBOX_SEEN_IDS_KEY) === null
  } catch {
    return false
  }
}

function unseenForUser(userId: string, items: InboxItem[]): InboxItem[] {
  const seen = new Set(readSeenMap()?.[userId] ?? [])
  const unique = new Map<string, InboxItem>()
  for (const item of items) {
    if (!seen.has(item.notification_id) && !unique.has(item.notification_id)) {
      unique.set(item.notification_id, item)
    }
  }
  return [...unique.values()]
}

function markSeen(userId: string, items: InboxItem[]): void {
  try {
    const current = readSeenMap() ?? {}
    const nextIds = [...new Set([...(current[userId] ?? []), ...items.map((item) => item.notification_id)])]
    sessionStorage.setItem(INBOX_SEEN_IDS_KEY, JSON.stringify({ ...current, [userId]: nextIds }))
    sessionStorage.setItem(INBOX_PROMPTED_KEY, '1')
  } catch {
    // 저장이 막힌 브라우저에서는 새로 고칠 때 다시 뜰 수 있다.
  }
}

/** 업무 홈 진입 시 아직 보지 않은 안 읽은 변동 알림을 모달로 알린다. 읽음 처리는 알림함에서 방을 열 때 한다. */
export function InboxPrompt() {
  const { identity, isPlanning } = useSession()
  const userId = identity.user.app_user_id
  const [unread, setUnread] = useState<InboxItem[]>([])
  const navigate = useNavigate()
  useEffect(() => {
    if (isGloballySuppressed()) return
    let alive = true
    api.inbox({ unreadOnly: true }).then(
      (items) => {
        if (alive) setUnread(unseenForUser(userId, items))
      },
      (error: unknown) => console.warn('받은 알림 조회 실패', error),
    )
    return () => {
      alive = false
    }
  }, [userId])
  if (unread.length === 0) return null
  const close = () => {
    markSeen(userId, unread)
    setUnread([])
  }
  const open = () => {
    const organizationId = unread[0].organization_id
    close()
    navigate(`/inbox?org=${encodeURIComponent(organizationId)}`)
  }
  return (
    <Dialog
      className="inbox-prompt-dialog"
      title={`읽지 않은 알림 ${unread.length}건`}
      onClose={close}
      cancelLabel="나중에"
      actions={<button type="button" className="btn primary" onClick={open}>알림함 열기</button>}
    >
      <p className="inbox-prompt-lead">아직 확인하지 않은 변동 알림이 도착했습니다. 해당 화면이나 알림함에서 바로 확인할 수 있습니다.</p>
      <ul className="inbox-prompt">
        {unread.slice(0, PROMPT_LIMIT).map((item) => {
          const link = inboxLink(item)
          return (
            <li key={item.notification_id} data-kind={item.notification_kind}>
              <div className="inbox-prompt-head">
                <span className="status" data-tone={INBOX_KIND_TONE[item.notification_kind] ?? 'muted'}>{inboxKindLabel(item.notification_kind)}</span>
                <b>{item.organization_name}</b>
                <span className="inbox-prompt-sender">{inboxSender(item)}</span>
                <time dateTime={item.notification_scheduled_at}>{formatDateTime(item.notification_scheduled_at)}</time>
              </div>
              <p>{inboxMessage(item)}</p>
              {link && <Link className="btn tonal" to={link} onClick={close}>{inboxLinkLabel(isPlanning)}</Link>}
            </li>
          )
        })}
      </ul>
      {unread.length > PROMPT_LIMIT && <p className="muted">외 {unread.length - PROMPT_LIMIT}건은 알림함에서 볼 수 있습니다.</p>}
    </Dialog>
  )
}
