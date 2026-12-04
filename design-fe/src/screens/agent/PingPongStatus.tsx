import { useState, type ReactNode } from 'react'
import { useSearchParams } from 'react-router'
import { api } from '../../api/endpoints'
import type { AgentThread } from '../../api/schema'
import { useAsync } from '../../app/hooks'
import { Icon } from '../../components/Icon'
import { Async, Empty } from '../../components/ui'
import { formatDateTime } from '../../domain/format'
import { ThreadDetail } from './PingPongDetail'
import { parseThreadParam, threadParam, threadRefOf, threadTitle, type ThreadRef } from './pingpongModel'

const EMPTY_LIST_HINT = '에이전트가 소명·검토·집계 제안을 주고받으면 협업 대화방이 여기에 쌓입니다. 경영기획은 전체, 조직 담당자는 자기 조직의 대화방만 보입니다.'

function PendingBadge({ count }: { count: number }) {
  return count > 0
    ? <span className="status" data-tone="pending">확인 대기 {count}건</span>
    : <span className="status" data-tone="muted">확인할 것 없음</span>
}

function roomsOf(threads: readonly AgentThread[]) {
  const rooms = new Map<string, { title: string; threads: (AgentThread & { ref: ThreadRef })[] }>()
  for (const thread of threads) {
    const ref = threadRefOf(thread)
    if (!ref) continue
    const title = ref.kind === 'cycle' ? '전사 집계' : thread.organization_name || threadTitle(thread)
    const key = ref.kind === 'cycle' ? 'cycle' : thread.organization_name ? `organization:${thread.organization_name}` : threadParam(ref)
    const room = rooms.get(key) ?? { title, threads: [] }
    room.threads.push({ ...thread, ref })
    rooms.set(key, room)
  }
  return [...rooms.values()].map((room) => ({
    ...room,
    threads: room.threads.toSorted((a, b) => (b.last_at ?? '').localeCompare(a.last_at ?? '')),
  })).sort((a, b) => (b.threads[0].last_at ?? '').localeCompare(a.threads[0].last_at ?? ''))
}

type Room = ReturnType<typeof roomsOf>[number]

const hasPending = (room: Room) => room.threads.some(({ pending_count }) => pending_count > 0)

function RoomButton({ room, selected, onlyPending, onSelect }: { room: Room; selected: boolean; onlyPending: boolean; onSelect: (ref: ThreadRef) => void }) {
  const latest = room.threads[0]
  const next = onlyPending ? room.threads.find(({ pending_count }) => pending_count > 0) ?? latest : latest
  const count = room.threads.reduce((sum, thread) => sum + thread.pending_count, 0)
  return <button type="button" className="pp-room" aria-label={room.title} aria-pressed={selected} onClick={() => onSelect(next.ref)}>
    <strong>{room.title}</strong>
    <span className="muted">{latest.last_text || threadTitle(latest)}</span>
    <time className="muted" dateTime={latest.last_at ?? undefined}>{formatDateTime(latest.last_at)}</time>
    <PendingBadge count={count} />
  </button>
}

function RoomList({ items, selected, onlyPending, setOnlyPending, onSelect }: {
  items: readonly AgentThread[]; selected: ThreadRef | null; onlyPending: boolean
  setOnlyPending: (onlyPending: boolean) => void; onSelect: (ref: ThreadRef) => void
}) {
  if (items.length === 0) return <p className="muted pp-side-empty">아직 협업 대화방이 없습니다.</p>
  const rooms = roomsOf(items)
  const visible = onlyPending ? rooms.filter(hasPending) : rooms
  const selectedRoom = rooms.find((room) => room.threads.some(({ ref }) => selected && threadParam(ref) === threadParam(selected)))
  return (
    <>
      <div className="agent-fgroup" role="group" aria-label="대화방 필터">
        <button type="button" className="agent-fchip" aria-pressed={!onlyPending} onClick={() => setOnlyPending(false)}>전체 {rooms.length}</button>
        <button type="button" className="agent-fchip" aria-pressed={onlyPending} onClick={() => setOnlyPending(true)}>확인 필요 {rooms.filter(hasPending).length}</button>
      </div>
      {visible.length === 0 ? <p className="muted pp-side-empty">확인 필요한 대화방이 없습니다. 전체로 바꾸면 이전 기록을 볼 수 있습니다.</p> : (
        <aside className="pp-rooms" aria-label="조직별 대화방">
          <h3>조직별 대화방</h3>
          {visible.map((room) => <RoomButton key={threadParam(room.threads[0].ref)} room={room} selected={room === selectedRoom} onlyPending={onlyPending} onSelect={onSelect} />)}
        </aside>
      )}
    </>
  )
}

interface CollabProps {
  /** 내가 Agent에게 맡긴 업무 요청을 가운데에 보이는 중인지 */
  showRequests: boolean
  onShowRequests: () => void
  /** 업무 요청 화면(요청 기록과 입력) */
  requests: ReactNode
  /** 오른쪽에 열 확인할 제안 패널 */
  sidePanel?: ReactNode
}

/**
 * WBS 4.5.8·4.5.9. Agent 사이에 오간 협업 대화(API-AX-13·14)와 사람이 확인한 단계·감사 기록을 보인다.
 * 업무 요청(소명 작성·검토·집계 검토)은 이 협업을 시작하는 입력이라 같은 탭 왼쪽 위에 둔다. RAG 질문은 대화 탭에서 한다.
 */
export function PingPongStatus({ showRequests, onShowRequests, requests, sidePanel }: CollabProps) {
  const [params, setParams] = useSearchParams()
  const [onlyPending, setOnlyPending] = useState(false)
  const selected = showRequests ? null : parseThreadParam(params.get('thread'))
  const threads = useAsync(() => api.agentThreads(), [])
  const select = (ref: ThreadRef) => setParams({ view: 'pingpong', thread: threadParam(ref), ...(params.get('panel') ? { panel: 'proposals' } : {}) })
  return (
    <div className="pp-grid" data-side={sidePanel ? 'true' : undefined}>
      <div className="pp-side">
        <div className="pp-side-head">
          <h2>협업 현황</h2>
          <button type="button" className="btn quiet agent-icon-button" aria-label="새로 고침" onClick={threads.reload}><Icon name="refresh" size={16} /></button>
        </div>
        <button type="button" className="pp-room pp-room-requests" aria-pressed={showRequests} onClick={onShowRequests}>
          <strong>업무 요청</strong>
          <span className="muted" aria-hidden="true">소명 작성·검토·집계 검토 맡기기</span>
        </button>
        <Async state={threads}>
          {(items) => <RoomList items={items} selected={selected} onlyPending={onlyPending} setOnlyPending={setOnlyPending} onSelect={select} />}
        </Async>
      </div>
      <section className="pp-main" aria-label={showRequests ? '업무 요청 영역' : '협업 대화'}>
        {showRequests ? requests : <ThreadPane selected={selected} threads={threads.data ?? null} onSelect={select} onShowRequests={onShowRequests} />}
      </section>
      {sidePanel}
    </div>
  )
}

function ThreadPane({ selected, threads, onSelect, onShowRequests }: {
  selected: ThreadRef | null
  threads: readonly AgentThread[] | null
  onSelect: (ref: ThreadRef) => void
  onShowRequests: () => void
}) {
  if (threads && threads.length === 0 && !selected) {
    return (
      <Empty title="보여 줄 대화방이 없습니다" description={EMPTY_LIST_HINT} action={<button type="button" className="btn primary" onClick={onShowRequests}>Agent에게 맡기기</button>} />
    )
  }
  if (!selected) {
    return (
      <div className="agent-empty-pane pp-pick">
        <h3>대화방을 고르세요</h3>
        <p className="muted">조직을 고르면 Agent끼리 주고받은 요청과 회신, 확인이 필요한 제안이 대화로 보입니다.</p>
      </div>
    )
  }
  const room = threads ? roomsOf(threads).find((item) => item.threads.some(({ ref }) => threadParam(ref) === threadParam(selected))) : undefined
  return (
    <>
      <div className="pp-scroll" tabIndex={0} aria-label="협업 대화 내역">
        {room && room.threads.length > 1 && (
          <label className="pp-thread-picker">대화 대상
            <select value={threadParam(selected)} onChange={(event) => {
              const ref = parseThreadParam(event.target.value)
              if (ref) onSelect(ref)
            }}>
              {room.threads.map((thread) => <option key={threadParam(thread.ref)} value={threadParam(thread.ref)}>{threadTitle(thread)}</option>)}
            </select>
          </label>
        )}
        <ThreadDetail key={threadParam(selected)} target={selected} />
      </div>
      <footer className="pp-footer">
        <Icon name="sparkles" size={16} />
        <span>Agent끼리 주고받은 기록입니다. 새 일을 맡기려면 업무 요청을 쓰세요.</span>
        <button type="button" className="btn" onClick={onShowRequests}>업무 요청 쓰기</button>
      </footer>
    </>
  )
}
