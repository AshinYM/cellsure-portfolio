import { useState } from 'react'
import { Link, NavLink } from 'react-router'
import type { Client } from '../api/client'
import { api } from '../api/endpoints'
import type { AgentThread, Cycle, Submission } from '../api/types'
import { useLoad } from '../app/hooks'
import { useSession } from '../app/session'
import { Icon } from '../components/Icon'
import { ROLE_LABEL, buildInboxItems, filterInboxItems, shortTime, type InboxFilter, type InboxItem } from '../domain/thread'
import mascot from '../assets/mascot-mark.png'

const FILTERS: { key: InboxFilter; label: string }[] = [
  { key: 'all', label: '전체' },
  { key: 'pending', label: '확인 필요' },
  { key: 'reason', label: '소명' },
  { key: 'review', label: '검토·승인' },
  { key: 'ping', label: 'Ping' },
]

interface InboxData {
  threads: AgentThread[]
  submissions: Submission[]
  dueAt: string | null
}

async function loadInboxData(client: Client): Promise<InboxData> {
  const [threadsRes, cyclesRes] = await Promise.allSettled([api.threads(client), api.cycles(client)])
  const threads = threadsRes.status === 'fulfilled' ? threadsRes.value : null
  const cycles: Cycle[] | null = cyclesRes.status === 'fulfilled' ? cyclesRes.value : null
  if (threads === null && cycles === null) {
    throw threadsRes.status === 'rejected' ? threadsRes.reason : new Error('목록을 불러오지 못했습니다.')
  }
  const activeCycle = cycles?.find((c) => c.collection_cycle_status === 'OPEN') ?? cycles?.at(-1) ?? null
  let submissions: Submission[] = []
  if (activeCycle) {
    submissions = await api.submissions(client, activeCycle.collection_cycle_id).catch(() => [])
  }
  return { threads: threads ?? [], submissions, dueAt: activeCycle?.collection_cycle_due_at ?? null }
}

function InboxHeader({ role, onRefresh }: { role: string; onRefresh: () => void }) {
  return (
    <header className="topbar home">
      <span className="wordmark">Cell<i>Sure</i></span>
      <span style={{ marginLeft: 'auto' }} className="chip">{role || '사용자'}</span>
      <button type="button" className="icon-btn" aria-label="새로 고침" onClick={onRefresh}>
        <Icon name="refresh" size={20} />
      </button>
    </header>
  )
}

function InboxSummary({ total }: { total: number }) {
  return (
    <section className={total > 0 ? 'summary' : 'summary clear'} aria-live="polite">
      <img src={mascot} alt="" />
      <div>
        {total > 0 ? <b>확인할 게 <em>{total}건</em> 있어요</b> : <b>지금은 확인할 게 없어요</b>}
        <span>{total > 0 ? 'Agent가 소명 초안과 근거를 준비해 기다리고 있어요' : '새 확인 건이 생기면 알려 드릴게요'}</span>
      </div>
    </section>
  )
}

function FilterChips({ items, filter, onSelect }: { items: readonly InboxItem[]; filter: InboxFilter; onSelect: (key: InboxFilter) => void }) {
  const countFor = (key: InboxFilter) =>
    key === 'all' ? items.length : items.filter((item) => item.categories.has(key)).length
  return (
    <div className="chips" role="group" aria-label="모바일 퀵 필터">
      {FILTERS.map((f) => {
        const n = countFor(f.key)
        if (f.key !== 'all' && n === 0) return null
        return (
          <button key={f.key} type="button" className={filter === f.key ? 'fchip on' : 'fchip'}
            aria-pressed={filter === f.key} onClick={() => onSelect(f.key)}>
            {f.label} {n}
          </button>
        )
      })}
    </div>
  )
}

/** M-02 대화방 · Ping · 반려 · 승인 큐 통합 목록(홈) */
export function Inbox({ activePath, compact = false }: { activePath?: string; compact?: boolean }) {
  const session = useSession()
  const [filter, setFilter] = useState<InboxFilter>('all')
  const loaded = useLoad(() => loadInboxData(session.client), [session.client])
  const roleCode = session.me?.user.app_user_role ?? ''

  const items = loaded.data
    ? buildInboxItems({ threads: loaded.data.threads, submissions: loaded.data.submissions, role: roleCode, dueAt: loaded.data.dueAt })
    : []
  const total = items.reduce((sum, item) => sum + item.pendingCount, 0)
  const visible = filterInboxItems(items, filter)
  const pendingItems = visible.filter((item) => item.pendingCount > 0)
  const restItems = visible.filter((item) => item.pendingCount === 0)

  return (
    <div className="screen">
      <InboxHeader role={ROLE_LABEL[roleCode] ?? ''} onRefresh={() => void loaded.reload()} />
      <div className="content">
        {loaded.data && (
          <>
            <InboxSummary total={total} />
            {items.length > 0 && <FilterChips items={items} filter={filter} onSelect={setFilter} />}
          </>
        )}
        {loaded.error && <p className="notice" role="alert" style={{ margin: '0 16px 12px' }}>{loaded.error}</p>}
        {loaded.loading && !loaded.data && <p className="empty">불러오는 중…</p>}
        {loaded.data && items.length === 0 && (
          <div className="empty">
            <img src={mascot} alt="" />
            <b>아직 Agent 대화가 없어요</b>
            <span>Agent가 소명을 제출하거나 검토를 시작하면 여기에 방이 생겨요.</span>
          </div>
        )}
        {loaded.data && items.length > 0 && visible.length === 0 && (
          <div className="empty">
            <b>해당하는 건이 없어요</b>
            <button type="button" className="btn" onClick={() => setFilter('all')}>전체 보기</button>
          </div>
        )}
        {pendingItems.length > 0 && <div className="section-label">확인 필요</div>}
        {pendingItems.map((item) => <Row key={item.key} item={item} active={activePath === item.path} />)}
        {restItems.length > 0 && <div className="section-label">진행 중 · 끝남</div>}
        {restItems.map((item) => <Row key={item.key} item={item} active={activePath === item.path} />)}
      </div>
      {!compact && <TabBar />}
    </div>
  )
}

function Row({ item, active }: { item: InboxItem; active: boolean }) {
  return (
    <Link to={item.path} className={item.pendingCount > 0 ? 'thread-row' : 'thread-row done'} aria-current={active ? 'page' : undefined}>
      <span className={item.kind === 'cycle' ? 'badge-box cycle' : 'badge-box'} aria-hidden="true">{item.badge}</span>
      <span className="body">
        <span className="line1">
          <b>{item.title}</b>
          <time dateTime={item.lastAt ?? undefined}>{shortTime(item.lastAt)}</time>
        </span>
        <span className="last">{item.lastText}</span>
        {item.tags.length > 0 && (
          <span className="tags">
            {item.tags.map((t) => (
              <span key={t.label} className={t.tone === 'neutral' ? 'tag' : `tag ${t.tone}`}>{t.label}</span>
            ))}
          </span>
        )}
      </span>
      {item.pendingCount > 0 && <span className="count" aria-label={`확인 ${item.pendingCount}건`}>{item.pendingCount}</span>}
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
