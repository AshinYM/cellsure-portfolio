import { useEffect, useRef } from 'react'
import { Link, useSearchParams } from 'react-router'
import { api } from '../api/endpoints'
import { INBOX_KIND_LABEL, inboxLink, inboxMessage, inboxRooms, inboxSender, type InboxItem, type InboxRoom } from '../api/inbox'
import { useAsync } from '../app/hooks'
import { Async, Empty, Page } from '../components/ui'
import { formatDateTime } from '../domain/format'

const KIND_TONE: Record<InboxItem['notification_kind'], string> = { PING: 'pending', REMINDER: 'muted', REJECTED: 'rejected' }

function RoomList({ rooms, selected, onSelect }: { rooms: InboxRoom[]; selected: string | null; onSelect: (organizationId: string) => void }) {
  return (
    <ul className="inbox-rooms" aria-label="알림 방">
      {rooms.map((room) => (
        <li key={room.organization_id}>
          <button type="button" aria-pressed={room.organization_id === selected} onClick={() => onSelect(room.organization_id)}>
            <b>{room.organization_name}</b>
            {room.unread > 0 && <span className="inbox-unread">안 읽음 {room.unread}</span>}
            <time dateTime={room.last_at}>{formatDateTime(room.last_at)}</time>
          </button>
        </li>
      ))}
    </ul>
  )
}

function Message({ item }: { item: InboxItem }) {
  const link = inboxLink(item)
  return (
    <li className={item.notification_read_at ? 'inbox-msg' : 'inbox-msg unread'}>
      <div className="inbox-msg-head">
        <b>{inboxSender(item)}</b>
        <span className="status" data-tone={KIND_TONE[item.notification_kind]}>{INBOX_KIND_LABEL[item.notification_kind]}</span>
        <time dateTime={item.notification_scheduled_at}>{formatDateTime(item.notification_scheduled_at)}</time>
      </div>
      <p className="inbox-bubble">{inboxMessage(item)}</p>
      {link && <Link className="btn quiet" to={link}>갭·소명 열기</Link>}
    </li>
  )
}

function Room({ room }: { room: InboxRoom }) {
  return (
    <section className="inbox-room" aria-label={`${room.organization_name} 알림`}>
      <h2>{room.organization_name}</h2>
      <ol className="inbox-msgs" aria-label="알림 메시지">
        {room.items.map((item) => <Message key={item.notification_id} item={item} />)}
      </ol>
    </section>
  )
}

/** 고른 방에 안 읽은 알림이 있으면 한 번만 읽음 처리한다. 화면에는 읽기 전 상태(굵은 표시)를 그대로 둔다. */
function useMarkRead(room: InboxRoom | undefined) {
  const done = useRef(new Set<string>())
  useEffect(() => {
    if (!room || room.unread === 0 || done.current.has(room.organization_id)) return
    done.current.add(room.organization_id)
    api.markInboxRead(room.organization_id).catch((error: unknown) => console.warn('알림 읽음 처리 실패', error))
  }, [room])
}

function InboxBody({ items }: { items: InboxItem[] }) {
  const [params, setParams] = useSearchParams()
  const rooms = inboxRooms(items)
  const selected = rooms.find((room) => room.organization_id === params.get('org')) ?? rooms[0]
  useEffect(() => {
    if (selected && params.get('org') !== selected.organization_id) setParams({ org: selected.organization_id }, { replace: true })
  }, [selected, params, setParams])
  useMarkRead(selected)
  if (rooms.length === 0) return <Empty title="받은 알림이 없습니다">책임 정·부로 지정된 조직에 Ping·리마인드·반려가 오면 조직별 방에 쌓입니다.</Empty>
  return (
    <div className="inbox-split">
      <RoomList rooms={rooms} selected={selected?.organization_id ?? null} onSelect={(org) => setParams({ org })} />
      {selected && <Room room={selected} />}
    </div>
  )
}

/** 받은 알림함. 조직별 방에 Ping·리마인드·반려를 시간순으로 쌓는다(읽기 전용, 12/1 PM 결정). 답은 갭·소명 화면에서 한다. */
export function Inbox() {
  const state = useAsync(() => api.inbox(), [])
  return (
    <Page title="받은 알림" purpose="내가 받은 Ping·리마인드·반려를 조직별로 모아 봅니다. 방을 열면 읽음으로 바뀝니다.">
      <Async state={state}>{(items) => <InboxBody items={items} />}</Async>
    </Page>
  )
}
