import { useEffect, useRef, useState } from 'react'
import { Link, Navigate, useSearchParams } from 'react-router'
import { api } from '../api/endpoints'
import { INBOX_KIND_LABEL, INBOX_KIND_TONE, inboxLink, inboxLinkLabel, inboxPath, inboxMessage, inboxRooms, inboxSender, type InboxItem, type InboxKind, type InboxRoom } from '../api/inbox'
import { useAsync } from '../app/hooks'
import { useSession } from '../app/session'
import { FilterCard } from '../components/cards'
import { Async, Empty } from '../components/ui'
import { Icon } from '../components/Icon'
import { formatDateTime } from '../domain/format'

/** 필터 단추 순서. 역할마다 늘 보이는 종류가 있고, 그 밖의 종류는 받은 것이 있을 때만 덧붙인다(12/4) */
const KINDS: InboxKind[] = ['REVIEW_REQUESTED', 'AGENT_PROPOSAL', 'PING', 'REMINDER', 'REJECTED']
const BASE_KINDS: Record<'planning' | 'org', InboxKind[]> = {
  planning: ['REVIEW_REQUESTED', 'AGENT_PROPOSAL'],
  org: ['PING', 'REMINDER', 'REJECTED'],
}

function filterKinds(items: InboxItem[], isPlanning: boolean): InboxKind[] {
  const base = BASE_KINDS[isPlanning ? 'planning' : 'org']
  return KINDS.filter((kind) => base.includes(kind) || items.some((item) => item.notification_kind === kind))
}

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
  const { isPlanning } = useSession()
  const link = inboxLink(item)
  return (
    <li className={item.notification_read_at ? 'inbox-msg' : 'inbox-msg unread'}>
      <div className="inbox-msg-head">
        <b>{inboxSender(item)}</b>
        <span className="status" data-tone={INBOX_KIND_TONE[item.notification_kind]}>{INBOX_KIND_LABEL[item.notification_kind]}</span>
        <time dateTime={item.notification_scheduled_at}>{formatDateTime(item.notification_scheduled_at)}</time>
      </div>
      <p className="inbox-bubble">{inboxMessage(item)}</p>
      {link && <Link className="btn tonal" to={link}>{inboxLinkLabel(isPlanning, item.notification_kind)}</Link>}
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

type InboxFilter = InboxKind | 'all' | 'unread'

function InboxFilters({ filter, kinds, onChange }: { filter: InboxFilter; kinds: InboxKind[]; onChange: (next: InboxFilter) => void }) {
  return (
    <FilterCard label="알림 필터">
      <div className="seg" role="group" aria-label="알림 종류와 읽음 상태">
        <button type="button" aria-pressed={filter === 'all'} onClick={() => onChange('all')}>전체</button>
        <button type="button" aria-pressed={filter === 'unread'} onClick={() => onChange('unread')}>안 읽음</button>
        {kinds.map((kind) => (
          <button key={kind} type="button" aria-pressed={filter === kind} onClick={() => onChange(kind)}>
            {INBOX_KIND_LABEL[kind]}
          </button>
        ))}
      </div>
    </FilterCard>
  )
}

type Selection = { selectedOrg: string | null; onSelect: (organizationId: string) => void }

function InboxBody({ items, selectedOrg, onSelect }: { items: InboxItem[] } & Selection) {
  const { isPlanning } = useSession()
  const [filter, setFilter] = useState<InboxFilter>('all')
  const filtered = items.filter((item) => filter === 'all'
    || (filter === 'unread' ? item.notification_read_at === null : item.notification_kind === filter))
  const rooms = inboxRooms(filtered)
  const selected = rooms.find((room) => room.organization_id === selectedOrg) ?? rooms[0]
  useEffect(() => {
    if (selected && selectedOrg !== selected.organization_id) onSelect(selected.organization_id)
  }, [selected, selectedOrg, onSelect])
  useMarkRead(selected)

  if (items.length === 0) {
    return isPlanning ? (
      <Empty
        title="받은 알림이 없습니다"
        description="조직이 검토를 요청하거나 Agent가 확인할 제안을 올리면 여기에 쌓입니다. 경영기획이 보낸 Ping·반려는 아래 제출 표의 최근 알림에서 볼 수 있습니다."
        action={<>
          <Link className="btn" to="/settings">Ping 설정 열기</Link>
        </>}
      />
    ) : (
      <Empty
        title="받은 알림이 없습니다"
        description="책임 정·부로 지정된 조직에 Ping·리마인드·반려가 오면 조직별 방에 쌓입니다."
      />
    )
  }

  return (
    <>
      <InboxFilters filter={filter} kinds={filterKinds(items, isPlanning)} onChange={setFilter} />
      {rooms.length === 0 ? (
        <Empty
          title="조건에 맞는 알림이 없습니다"
          action={<button type="button" className="btn" onClick={() => setFilter('all')}>필터 초기화</button>}
        />
      ) : (
        <div className="inbox-split">
          <RoomList rooms={rooms} selected={selected?.organization_id ?? null} onSelect={onSelect} />
          {selected && <Room room={selected} />}
        </div>
      )}
    </>
  )
}

/**
 * 받은 알림 패널(제출 현황 안). 조직별 방에 Ping·리마인드·반려를 시간순으로 쌓는다(읽기 전용, 12/1 PM 결정).
 * 답은 알림의 작업 링크(갭·소명)에서 한다. 닫아도 제출 현황의 회차·필터는 그대로다.
 */
export function InboxPanel({ selectedOrg, onSelect, onClose }: Selection & { onClose: () => void }) {
  const state = useAsync(() => api.inbox(), [])
  return (
    <section className="inbox-panel" aria-label="받은 알림">
      <header className="inbox-panel-head">
        <div>
          <h2>받은 알림</h2>
          <p className="muted">내가 받은 알림(Ping·리마인드·반려·검토 요청·Agent 제안)을 조직별로 모아 봅니다. 조직이 없는 제안은 전사 방에 있습니다. 방을 열면 읽음으로 바뀝니다.</p>
        </div>
        <button type="button" className="btn" aria-label="알림 닫기" onClick={onClose}><Icon name="close" size={15} />닫기</button>
      </header>
      <Async state={state}>{(items) => <InboxBody items={items} selectedOrg={selectedOrg} onSelect={onSelect} />}</Async>
    </section>
  )
}

/** 예전 받은 알림 주소(/inbox?org=…)를 제출 현황 알림 패널로 잇는다. */
export function InboxRedirect() {
  const [params] = useSearchParams()
  return <Navigate replace to={inboxPath(params.get('org'))} />
}
