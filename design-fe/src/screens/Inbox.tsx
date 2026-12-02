import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { api } from '../api/endpoints'
import { INBOX_KIND_LABEL, inboxLink, inboxMessage, inboxRooms, inboxSender, type InboxItem, type InboxKind, type InboxRoom } from '../api/inbox'
import { useAsync } from '../app/hooks'
import { useSession } from '../app/session'
import { Async, Empty, Page, TermTooltip } from '../components/ui'
import { formatDateTime } from '../domain/format'

const KIND_TONE: Record<InboxKind, string> = { PING: 'pending', REMINDER: 'muted', REJECTED: 'rejected' }
const KINDS: InboxKind[] = ['PING', 'REMINDER', 'REJECTED']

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
      {link && <Link className="btn tonal" to={link}>갭·소명 열기</Link>}
    </li>
  )
}

function Room({ room }: { room: InboxRoom }) {
  return (
    <section className="inbox-room" aria-label={`${room.organization_name} 알림`}>
      <header className="inbox-room-head">
        <h2>{room.organization_name}</h2>
        <span className="muted">{room.items.length}건</span>
      </header>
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

function InboxFilters({ kind, unreadOnly, onKind, onUnread }: {
  kind: InboxKind | ''
  unreadOnly: boolean
  onKind: (next: InboxKind | '') => void
  onUnread: (next: boolean) => void
}) {
  return (
    <div className="inbox-filters" role="group" aria-label="알림 필터">
      <div className="seg">
        <button type="button" aria-pressed={kind === '' && !unreadOnly} onClick={() => { onKind(''); onUnread(false) }}>전체</button>
        <button type="button" aria-pressed={unreadOnly} onClick={() => onUnread(!unreadOnly)}>안 읽음</button>
        {KINDS.map((value) => (
          <button key={value} type="button" aria-pressed={kind === value} onClick={() => onKind(kind === value ? '' : value)}>
            {INBOX_KIND_LABEL[value]}
          </button>
        ))}
      </div>
    </div>
  )
}

function InboxBody({ items }: { items: InboxItem[] }) {
  const { isPlanning } = useSession()
  const [params, setParams] = useSearchParams()
  const [kind, setKind] = useState<InboxKind | ''>('')
  const [unreadOnly, setUnreadOnly] = useState(false)
  const filtered = items.filter((item) => (!kind || item.notification_kind === kind) && (!unreadOnly || item.notification_read_at === null))
  const rooms = inboxRooms(filtered)
  const selected = rooms.find((room) => room.organization_id === params.get('org')) ?? rooms[0]
  useEffect(() => {
    if (selected && params.get('org') !== selected.organization_id) setParams({ org: selected.organization_id }, { replace: true })
  }, [selected, params, setParams])
  useMarkRead(selected)

  if (items.length === 0) {
    return isPlanning ? (
      <Empty
        title="받은 알림이 없습니다"
        description="경영기획은 조직의 소명을 요청하거나 반려할 때 알림을 보냅니다. 보낸 요청과 소명 상태는 제출 현황에서 확인할 수 있습니다."
        action={<>
          <Link className="btn primary" to="/submissions?status=reason">제출 현황에서 Ping 보내기</Link>
          <Link className="btn" to="/settings">Ping 설정 열기</Link>
        </>}
      />
    ) : (
      <Empty
        title="받은 알림이 없습니다"
        description="책임 정·부로 지정된 조직에 Ping·리마인드·반려가 오면 조직별 방에 쌓입니다."
        action={<Link className="btn" to="/submissions">제출 현황 보기</Link>}
      />
    )
  }

  return (
    <>
      <InboxFilters kind={kind} unreadOnly={unreadOnly} onKind={setKind} onUnread={setUnreadOnly} />
      {rooms.length === 0 ? (
        <Empty
          title="조건에 맞는 알림이 없습니다"
          action={<button type="button" className="btn" onClick={() => { setKind(''); setUnreadOnly(false) }}>필터 초기화</button>}
        />
      ) : (
        <div className="inbox-split">
          <RoomList rooms={rooms} selected={selected?.organization_id ?? null} onSelect={(org) => setParams({ org })} />
          {selected && <Room room={selected} />}
        </div>
      )}
    </>
  )
}

/** 받은 알림함. 조직별 방에 Ping·리마인드·반려를 시간순으로 쌓는다(읽기 전용, 12/1 PM 결정). 답은 갭·소명 화면에서 한다. */
export function Inbox() {
  const state = useAsync(() => api.inbox(), [])
  return (
    <Page title="받은 알림" purpose={<>내가 받은 Ping<TermTooltip term="Ping" />·리마인드·반려를 조직별로 모아 봅니다. 방을 열면 읽음으로 바뀝니다.</>}>
      <Async state={state}>{(items) => <InboxBody items={items} />}</Async>
    </Page>
  )
}
