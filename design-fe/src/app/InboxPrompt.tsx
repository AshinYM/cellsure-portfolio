import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { api } from '../api/endpoints'
import { inboxLink, inboxMessage, type InboxItem } from '../api/inbox'
import { Dialog } from '../components/ui'
import { formatDateTime } from '../domain/format'

/** 이 세션에서 모달을 이미 보였는지. 로그인(새 세션)마다 한 번만 띄운다(12/1 PM 결정). */
export const INBOX_PROMPTED_KEY = 'cellsure.inbox.prompted'
/** 모달에 보이는 최대 건수. 나머지는 알림함에서 본다 */
const PROMPT_LIMIT = 5

function alreadyPrompted(): boolean {
  try {
    return sessionStorage.getItem(INBOX_PROMPTED_KEY) === '1'
  } catch {
    return false
  }
}

function markPrompted(): void {
  try {
    sessionStorage.setItem(INBOX_PROMPTED_KEY, '1')
  } catch {
    // 저장이 막힌 브라우저에서는 새로 고칠 때 다시 뜰 수 있다.
  }
}

/** 로그인 직후 안 읽은 알림이 있으면 모달로 알린다. 읽음 처리는 알림함에서 방을 열 때 한다. */
export function InboxPrompt() {
  const [unread, setUnread] = useState<InboxItem[]>([])
  const navigate = useNavigate()
  useEffect(() => {
    if (alreadyPrompted()) return
    let alive = true
    api.inbox({ unreadOnly: true }).then(
      (items) => alive && setUnread(items),
      (error: unknown) => console.warn('받은 알림 조회 실패', error),
    )
    return () => {
      alive = false
    }
  }, [])
  if (unread.length === 0) return null
  const close = () => {
    markPrompted()
    setUnread([])
  }
  const open = () => {
    const organizationId = unread[0].organization_id
    close()
    navigate(`/inbox?org=${encodeURIComponent(organizationId)}`)
  }
  return (
    <Dialog title={`읽지 않은 알림 ${unread.length}건`} onClose={close} cancelLabel="나중에" actions={<button type="button" className="btn primary" onClick={open}>알림함 열기</button>}>
      <ul className="inbox-prompt">
        {unread.slice(0, PROMPT_LIMIT).map((item) => {
          const link = inboxLink(item)
          return (
            <li key={item.notification_id}>
              <div className="inbox-prompt-head">
                <b>{item.organization_name}</b> <time dateTime={item.notification_scheduled_at}>{formatDateTime(item.notification_scheduled_at)}</time>
              </div>
              <p>{inboxMessage(item)}</p>
              {link && <Link className="btn tonal" to={link} onClick={close}>갭·소명 열기</Link>}
            </li>
          )
        })}
      </ul>
      {unread.length > PROMPT_LIMIT && <p className="muted">외 {unread.length - PROMPT_LIMIT}건은 알림함에서 볼 수 있습니다.</p>}
    </Dialog>
  )
}
