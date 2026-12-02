import { useState } from 'react'
import { useSearchParams } from 'react-router'
import { api } from '../../api/endpoints'
import type { AgentThread } from '../../api/schema'
import { useAsync } from '../../app/hooks'
import { Async, Empty } from '../../components/ui'
import { formatDateTime } from '../../domain/format'
import { ThreadDetail } from './PingPongDetail'
import { parseThreadParam, threadParam, threadRefOf, threadTitle, THREAD_KIND_LABEL, type ThreadRef } from './pingpongModel'

const EMPTY_LIST_HINT = '에이전트가 소명·검토·집계 제안을 주고받으면 협업 대화방이 여기에 쌓입니다. 경영기획은 전체, 조직 담당자는 자기 조직의 대화방만 보입니다.'

function PendingBadge({ count }: { count: number }) {
  return count > 0
    ? <span className="status" data-tone="pending">확인 대기 {count}건</span>
    : <span className="status" data-tone="muted">확인할 것 없음</span>
}

interface ListProps {
  threads: readonly AgentThread[]
  selected: ThreadRef | null
  onSelect: (ref: ThreadRef) => void
}

function ThreadTable({ threads, selected, onSelect }: ListProps) {
  return (
    <div className="table-wrap">
      <table className="data" aria-label="대화방 목록">
        <thead><tr><th scope="col">대화방</th><th scope="col">종류</th><th scope="col">최근 메시지</th><th scope="col">상태</th></tr></thead>
        <tbody>
          {threads.map((thread) => {
            const ref = threadRefOf(thread)
            if (!ref) return null
            const picked = selected !== null && threadParam(selected) === threadParam(ref)
            return (
              <tr key={threadParam(ref)} className={picked ? 'picked' : undefined}>
                <th scope="row" className="cell-btn"><button type="button" aria-pressed={picked} onClick={() => onSelect(ref)}>{threadTitle(thread)}</button></th>
                <td>{THREAD_KIND_LABEL[thread.thread_kind]}</td>
                <td><time dateTime={thread.last_at ?? undefined}>{formatDateTime(thread.last_at)}</time></td>
                <td><PendingBadge count={thread.pending_count} /></td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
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
          const pendingCount = items.filter((item) => item.pending_count > 0).length
          const visible = onlyPending ? items.filter((item) => item.pending_count > 0) : items
          return (
            <>
              <div className="agent-filterbar">
                <div className="agent-fgroup" role="group" aria-label="대화방 필터">
                  <button type="button" className="agent-fchip" aria-pressed={!onlyPending} onClick={() => setOnlyPending(false)}>전체 {items.length}</button>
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
                  <ThreadTable threads={visible} selected={selected} onSelect={(ref) => setParams({ view: 'pingpong', thread: threadParam(ref) })} />
                )}
                {selected ? (
                  <ThreadDetail key={threadParam(selected)} target={selected} />
                ) : (
                  <div className="agent-detail agent-empty-pane">
                    <h3>대화방을 고르세요</h3>
                    <p className="muted">왼쪽 목록에서 대화방을 고르면 Agent 간 협업 타임라인과 사람이 확인한 단계가 보입니다.</p>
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
