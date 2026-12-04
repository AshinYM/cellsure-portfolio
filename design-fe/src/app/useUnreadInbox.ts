import { useEffect, useState } from 'react'
import { api } from '../api/endpoints'
import { INBOX_UPDATED_EVENT } from '../api/inbox'

/** 안 읽은 받은 알림 수. 읽음 처리(INBOX_UPDATED_EVENT)나 key가 바뀌면 다시 센다. */
export function useUnreadInboxCount(key = ''): number {
  const [count, setCount] = useState(0)
  useEffect(() => {
    let latest = 0
    const refresh = () => {
      const request = ++latest
      api.inbox({ unreadOnly: true }).then(
        (items) => { if (request === latest) setCount(items.length) },
        () => { if (request === latest) console.warn('안 읽은 알림 수를 조회하지 못했습니다.') },
      )
    }
    refresh()
    window.addEventListener(INBOX_UPDATED_EVENT, refresh)
    return () => {
      latest += 1
      window.removeEventListener(INBOX_UPDATED_EVENT, refresh)
    }
  }, [key])
  return count
}
