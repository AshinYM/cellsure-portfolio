import { useState } from 'react'
import { useSearchParams } from 'react-router'
import { api } from '../../api/endpoints'
import type { AgentThread } from '../../api/schema'
import { useAsync } from '../../app/hooks'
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

/** WBS 4.5.8·4.5.9. Agent 사이에 오간 협업 대화(API-AX-13·14)와 사람이 확인한 단계·감사 기록을 읽기 전용으로 보인다(자유 채팅 입력 없음). */
export function PingPongStatus({ onOpenRun }: { onOpenRun?: () => void }) {
  const [params, setParams] = useSearchParams()
  const [onlyPending, setOnlyPending] = useState(false)
  const selected = parseThreadParam(params.get('thread'))
  const threads = useAsync(() => api.agentThreads(), [])
  return (
    <div className="agent-proposals">
      <Async state={threads}>
        {(items) => {
          if (items.length === 0 && !selected) {
            return (
              <Empty title="보여 줄 대화방이 없습니다" description={EMPTY_LIST_HINT} action={(
                <>
                  {onOpenRun && <button type="button" className="btn primary" onClick={onOpenRun}>Agent에게 맡기기</button>}
                  <button type="button" className="btn" onClick={threads.reload}>새로 고침</button>
                </>
              )} />
            )
          }
          const rooms = roomsOf(items)
          const pendingCount = rooms.filter((room) => room.threads.some(({ pending_count }) => pending_count > 0)).length
          const selectedRoom = rooms.find((room) => room.threads.some(({ ref }) => selected && threadParam(ref) === threadParam(selected)))
          const visible = onlyPending ? rooms.filter((room) => room.threads.some(({ pending_count }) => pending_count > 0)) : rooms
          const select = (ref: ThreadRef) => setParams({ view: 'pingpong', thread: threadParam(ref) })
          return (
            <>
              <div className="agent-filterbar">
                <div className="agent-fgroup" role="group" aria-label="대화방 필터">
                  <button type="button" className="agent-fchip" aria-pressed={!onlyPending} onClick={() => setOnlyPending(false)}>전체 {rooms.length}</button>
                  <button type="button" className="agent-fchip" aria-pressed={onlyPending} onClick={() => setOnlyPending(true)}>확인 필요 {pendingCount}</button>
                </div>
                <button type="button" className="btn agent-refresh" onClick={threads.reload}>새로 고침</button>
              </div>
              <div className="agent-split pp-split">
                {visible.length === 0 ? (
                  <div className="agent-detail agent-empty-pane">
                    <h3>확인 필요한 대화방이 없습니다</h3>
                    <p className="muted">전체 필터로 바꾸면 이전 협업 기록을 볼 수 있습니다.</p>
                  </div>
                ) : (
                  <aside className="pp-rooms" aria-label="조직별 대화방">
                    <h3>조직별 대화방</h3>
                    {visible.map((room) => {
                      const latest = room.threads[0]
                      const next = onlyPending ? room.threads.find(({ pending_count }) => pending_count > 0) ?? latest : latest
                      const count = room.threads.reduce((sum, thread) => sum + thread.pending_count, 0)
                      return <button type="button" className="pp-room" key={threadParam(latest.ref)} aria-label={room.title} aria-pressed={room === selectedRoom} onClick={() => select(next.ref)}>
                        <strong>{room.title}</strong>
                        <span className="muted">{latest.last_text || threadTitle(latest)}</span>
                        <time className="muted" dateTime={latest.last_at ?? undefined}>{formatDateTime(latest.last_at)}</time>
                        <PendingBadge count={count} />
                      </button>
                    })}
                  </aside>
                )}
                {selected ? (
                  <div className="pp-conversation">
                    {selectedRoom && selectedRoom.threads.length > 1 && (
                      <label className="pp-thread-picker">대화 대상
                        <select value={threadParam(selected)} onChange={(event) => {
                          const ref = parseThreadParam(event.target.value)
                          if (ref) select(ref)
                        }}>
                          {selectedRoom.threads.map((thread) => <option key={threadParam(thread.ref)} value={threadParam(thread.ref)}>{threadTitle(thread)}</option>)}
                        </select>
                      </label>
                    )}
                    <ThreadDetail key={threadParam(selected)} target={selected} />
                  </div>
                ) : (
                  <div className="agent-detail agent-empty-pane">
                    <h3>대화방을 고르세요</h3>
                    <p className="muted">조직을 고르면 요청과 회신, 확인이 필요한 제안이 보입니다.</p>
                  </div>
                )}
              </div>
            </>
          )
        }}
      </Async>
    </div>
  )
}
