import { Link, NavLink } from 'react-router'
import { api } from '../api/endpoints'
import type { AgentThread } from '../api/types'
import { useLoad } from '../app/hooks'
import { useSession } from '../app/session'
import { Icon } from '../components/Icon'
import { groupThreads, pendingTotal, shortTime, threadBadge, threadPath, threadTitle } from '../domain/thread'
import mascot from '../assets/mascot-mark.png'

const ROLE: Record<string, string> = { PLANNER: '경영기획', ORG_MEMBER: '부서 담당자', UNASSIGNED: '역할 지정 대기' }

/** M-02 대화방 목록(홈). 확인할 게 있는 방이 위로 */
export function Inbox({ activePath, compact = false }: { activePath?: string; compact?: boolean }) {
  const session = useSession()
  const threads = useLoad(() => api.threads(session.client), [session.client])
  const total = threads.data ? pendingTotal(threads.data) : 0
  const groups = groupThreads(threads.data ?? [])
  const role = ROLE[session.me?.user.app_user_role ?? ''] ?? ''

  return (
    <div className="screen">
      <header className="topbar home">
        <span className="wordmark">Cell<i>Sure</i></span>
        <span style={{ marginLeft: 'auto' }} className="chip">{role || '사용자'}</span>
        <button type="button" className="icon-btn" aria-label="새로 고침" onClick={() => void threads.reload()}>
          <Icon name="refresh" size={20} />
        </button>
      </header>
      <div className="content">
        {threads.data && (
          <section className={total > 0 ? 'summary' : 'summary clear'} aria-live="polite">
            <img src={mascot} alt="" />
            <div>
              {total > 0 ? <b>확인할 게 <em>{total}건</em> 있어요</b> : <b>지금은 확인할 게 없어요</b>}
              <span>{total > 0 ? 'Agent가 근거와 함께 기다리고 있어요' : '새 확인 건이 생기면 알려 드릴게요'}</span>
            </div>
          </section>
        )}
        {threads.error && <p className="notice" role="alert" style={{ margin: '0 16px 12px' }}>{threads.error}</p>}
        {threads.loading && !threads.data && <p className="empty">불러오는 중…</p>}
        {threads.data && threads.data.length === 0 && (
          <div className="empty">
            <img src={mascot} alt="" />
            <b>아직 Agent 대화가 없어요</b>
            <span>Agent가 소명을 제출하거나 검토를 시작하면 여기에 방이 생겨요.</span>
          </div>
        )}
        {groups.pending.length > 0 && <div className="section-label">확인 필요</div>}
        {groups.pending.map((t) => <Row key={threadPath(t)} thread={t} active={activePath === threadPath(t)} />)}
        {groups.rest.length > 0 && <div className="section-label">진행 중 · 끝남</div>}
        {groups.rest.map((t) => <Row key={threadPath(t)} thread={t} active={activePath === threadPath(t)} />)}
      </div>
      {!compact && <TabBar />}
    </div>
  )
}

function Row({ thread, active }: { thread: AgentThread; active: boolean }) {
  return (
    <Link to={threadPath(thread)} className={thread.pending_count > 0 ? 'thread-row' : 'thread-row done'} aria-current={active ? 'page' : undefined}>
      <span className={thread.thread_kind === 'CYCLE' ? 'badge-box cycle' : 'badge-box'} aria-hidden="true">{threadBadge(thread)}</span>
      <span className="body">
        <span className="line1">
          <b>{threadTitle(thread)}</b>
          <time dateTime={thread.last_at ?? undefined}>{shortTime(thread.last_at)}</time>
        </span>
        <span className="last">{thread.last_text ?? '대화 없음'}</span>
      </span>
      {thread.pending_count > 0 && <span className="count" aria-label={`확인 ${thread.pending_count}건`}>{thread.pending_count}</span>}
    </Link>
  )
}

export function TabBar() {
  return (
    <nav className="tabbar" aria-label="아래 탭">
      <NavLink to="/threads" end><Icon name="chat" />대화</NavLink>
      <NavLink to="/settings"><Icon name="settings" />설정</NavLink>
    </nav>
  )
}
