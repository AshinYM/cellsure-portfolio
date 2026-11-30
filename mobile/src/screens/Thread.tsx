import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { ApiError } from '../api/client'
import { api } from '../api/endpoints'
import type { AgentMessage, AgentProposal } from '../api/types'
import { useLoad } from '../app/hooks'
import { openExternal } from '../app/native'
import { useSession } from '../app/session'
import { Icon } from '../components/Icon'
import {
  agentName, avatarOf, cardCopy, clock, contentOf, decidedLine, hasPlaceholder, threadTitle, timeline,
} from '../domain/thread'
import mascot from '../assets/mascot-mark.png'

/** M-03 대화방. Agent끼리의 대화가 근거이고, 확인 카드에서 사람이 정한다 */
export function Thread({ kind, id, wide = false }: { kind: 'version' | 'cycle'; id: string; wide?: boolean }) {
  const session = useSession()
  const navigate = useNavigate()
  const detail = useLoad(() => api.thread(session.client, kind, id), [session.client, kind, id], 15_000)
  const [editing, setEditing] = useState<AgentProposal | null>(null)
  const [discarding, setDiscarding] = useState<AgentProposal | null>(null)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)
  const me = session.me?.user.app_user_id ?? null

  async function act(work: () => Promise<AgentProposal>) {
    setBusy(true)
    setNotice(null)
    try {
      const out = await work()
      if (out.agent_proposal_status === 'FAILED') setNotice('CellSure가 실행하지 못했어요. 카드의 이유를 확인하세요.')
    } catch (e) {
      setNotice(e instanceof ApiError && e.status === 409 ? '다른 담당자가 먼저 처리했어요.' : e instanceof Error ? e.message : '처리하지 못했어요.')
    } finally {
      setEditing(null)
      setDiscarding(null)
      setBusy(false)
      await detail.reload()
    }
  }

  const thread = detail.data?.thread
  const items = detail.data ? timeline(detail.data.messages, detail.data.proposals) : []
  const webPath = kind === 'version' ? `/versions/${id}/gaps` : '/aggregates'

  return (
    <div className="screen">
      <header className="topbar">
        {!wide && (
          <Link to="/threads" className="icon-btn" aria-label="대화방 목록으로"><Icon name="back" /></Link>
        )}
        <div className="title">
          <b>{thread ? threadTitle(thread) : '대화방'}</b>
          <span>{kind === 'cycle' ? '경영기획 Agent · 부서 Agent · 나' : '부서 Agent · 경영기획 Agent · 나'}</span>
        </div>
        <button type="button" className="icon-btn" aria-label="웹에서 열기" onClick={() => void openExternal(session.webBase.replace(/\/+$/, '') + webPath)}>
          <Icon name="external" size={20} />
        </button>
      </header>
      <div className="content">
        {notice && <p className="notice" role="alert" style={{ margin: '12px 16px 0' }}>{notice}</p>}
        {detail.error && !detail.data && (
          <div className="empty">
            <b>{detail.error}</b>
            <button type="button" className="btn" onClick={() => navigate('/threads')}>목록으로</button>
          </div>
        )}
        {detail.loading && !detail.data && <p className="empty">불러오는 중…</p>}
        <div className="timeline">
          {items.length > 0 && <div className="day">{dayLabel(items[0].at)}</div>}
          {items.map((item) => item.type === 'message'
            ? <Message key={item.key} message={item.message} />
            : <ConfirmCard key={item.key} proposal={item.proposal} me={me} busy={busy}
              onConfirm={(p) => void act(() => api.confirm(session.client, p))}
              onEdit={setEditing} onDiscard={setDiscarding} />)}
        </div>
      </div>
      <footer className="footnote"><Icon name="info" size={16} />Agent끼리의 대화입니다. 결정은 확인 카드에서 해요.</footer>
      {editing && (
        <EditSheet proposal={editing} busy={busy} onClose={() => setEditing(null)}
          onSubmit={(text) => void act(() => api.confirm(session.client, editing, text))} />
      )}
      {discarding && (
        <div className="scrim center" role="presentation">
          <div className="dialog" role="alertdialog" aria-modal="true" aria-labelledby="discard-title">
            <h2 id="discard-title" style={{ fontSize: 'var(--fs-4)' }}>이 제안을 버릴까요?</h2>
            <p className="muted">버리면 되돌릴 수 없어요. Agent가 다시 제안하기 전까지 이 건은 진행되지 않아요.</p>
            <div className="btn-row">
              <button type="button" className="btn" onClick={() => setDiscarding(null)}>취소</button>
              <button type="button" className="btn danger" disabled={busy}
                onClick={() => void act(() => api.discard(session.client, discarding))}>버리기</button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

function dayLabel(iso: string): string {
  const d = new Date(iso)
  const today = new Date()
  return d.toDateString() === today.toDateString() ? '오늘' : `${d.getMonth() + 1}월 ${d.getDate()}일`
}

function Message({ message }: { message: AgentMessage }) {
  const avatar = avatarOf(message.agent_message_from_agent)
  return (
    <div className="msg">
      <div className="who">
        <span className={avatar.tone === 'dept' ? 'avatar dept' : 'avatar'} aria-hidden="true">{avatar.text}</span>
        {agentName(message.agent_message_from_agent)}
        <time dateTime={message.agent_message_created_at}>{clock(message.agent_message_created_at)}</time>
      </div>
      <div className="bubble">
        {message.agent_message_text}
        <br />
        <span className="kind">{message.agent_message_kind}</span>
      </div>
    </div>
  )
}

/** 초안의 [확인 필요] 같은 빈칸을 눈에 띄게 */
function Highlighted({ text }: { text: string }) {
  const parts = text.split(/(\[[^\]\n]{1,20}\])/)
  return <>{parts.map((part, i) => (/^\[.*\]$/.test(part) ? <span key={i} className="placeholder-mark">{part}</span> : part))}</>
}

export function ConfirmCard({ proposal, me, busy, onConfirm, onEdit, onDiscard }: {
  proposal: AgentProposal
  me: string | null
  busy: boolean
  onConfirm: (p: AgentProposal) => void
  onEdit: (p: AgentProposal) => void
  onDiscard: (p: AgentProposal) => void
}) {
  const copy = cardCopy(proposal)
  const content = contentOf(proposal)
  const decided = decidedLine(proposal, me)
  const kindClass = proposal.agent_proposal_kind === 'SUBMIT_REASON' ? ' kind-submit' : ''
  if (decided) {
    const failed = proposal.agent_proposal_status === 'FAILED'
    return (
      <section className={'confirm decided' + kindClass} aria-label="처리한 확인 카드">
        <div className="label">{copy.label}</div>
        <div style={{ fontSize: 'var(--fs-2)', color: 'var(--ink-2)', whiteSpace: 'pre-wrap' }}>{copy.contentLabel}: {content}</div>
        <div className={failed ? 'result failed' : 'result'}>{!failed && <Icon name="check" size={16} />}{decided}</div>
      </section>
    )
  }
  const placeholder = hasPlaceholder(content)
  const editFirst = copy.edit !== null && placeholder
  return (
    <section className={'confirm' + kindClass} aria-label="확인 카드">
      <div className="ask">
        <img src={mascot} alt="" />
        <b>확인할 게 1건 있어요.<br />어떻게 처리하시겠어요?</b>
      </div>
      <div className="proposal">
        <div className="label">{copy.label}</div>
        {copy.contentLabel}: <Highlighted text={content} />
      </div>
      <Evidence proposal={proposal} />
      {editFirst ? (
        <>
          <button type="button" className="btn primary block" disabled={busy} onClick={() => onEdit(proposal)}>{copy.edit}</button>
          <div className="btn-row">
            <button type="button" className="btn" disabled={busy} onClick={() => onConfirm(proposal)}>그대로 {copy.primary}</button>
            <button type="button" className="btn danger" disabled={busy} onClick={() => onDiscard(proposal)}>버리기</button>
          </div>
          <p className="muted" style={{ fontSize: 'var(--fs-1)' }}>초안에 빈칸이 있어 고쳐서 처리를 먼저 권해요.</p>
        </>
      ) : (
        <>
          <button type="button" className="btn primary block" disabled={busy} onClick={() => onConfirm(proposal)}>{copy.primary}</button>
          <div className={copy.edit ? 'btn-row' : ''}>
            {copy.edit && <button type="button" className="btn" disabled={busy} onClick={() => onEdit(proposal)}>{copy.edit}</button>}
            <button type="button" className={copy.edit ? 'btn danger' : 'btn danger block'} disabled={busy} onClick={() => onDiscard(proposal)}>버리기</button>
          </div>
        </>
      )}
    </section>
  )
}

/** 근거 요약: 소명은 연결한 갭 셀 수, 집계 보류는 막는 원장. 금액은 웹에서 본다 */
function Evidence({ proposal }: { proposal: AgentProposal }) {
  const payload = proposal.agent_proposal_payload
  if (proposal.agent_proposal_kind === 'SUBMIT_REASON' && payload.gap_cell_ids?.length) {
    return <div className="evidence">연결한 갭 셀 {payload.gap_cell_ids.length}개 · 금액과 셀 위치는 웹에서 볼 수 있어요</div>
  }
  if (payload.blockers?.length) {
    return (
      <div className="evidence">
        막고 있는 원장 {payload.blockers.length}개
        <ul>
          {payload.blockers.slice(0, 5).map((b, i) => (
            <li key={i}>{b.organization_name ?? b.ledger_name ?? `원장 ${b.ledger_id}`}{b.reason ? ` — ${b.reason}` : ''}</li>
          ))}
        </ul>
      </div>
    )
  }
  return null
}

/** M-04 고쳐서 처리. Agent 원안은 접어 두고, 고친 본문으로 확정한다(BE가 원안과 고친 것을 함께 남긴다) */
export function EditSheet({ proposal, busy, onClose, onSubmit }: {
  proposal: AgentProposal
  busy: boolean
  onClose: () => void
  onSubmit: (text: string) => void
}) {
  const copy = cardCopy(proposal)
  const original = typeof proposal.agent_proposal_payload.content === 'string' ? proposal.agent_proposal_payload.content : ''
  const [text, setText] = useState(original)
  const changed = text.trim() !== original.trim()
  return (
    <div className="scrim" role="presentation" onClick={(e) => { if (e.target === e.currentTarget) onClose() }}>
      <section className="sheet" role="dialog" aria-modal="true" aria-labelledby="edit-title">
        <div className="grip" aria-hidden="true" />
        <header>
          <h2 id="edit-title">{copy.edit}</h2>
          <button type="button" className="icon-btn" aria-label="닫기" onClick={onClose}><Icon name="close" size={20} /></button>
        </header>
        <details>
          <summary>{proposerNameOf(proposal)} 원안 보기</summary>
          <p style={{ marginTop: 8, color: 'var(--ink-2)', whiteSpace: 'pre-wrap' }}>{original}</p>
        </details>
        <div className="field" style={{ flex: 1 }}>
          <label htmlFor="final-content">{copy.contentLabel}</label>
          <textarea id="final-content" value={text} onChange={(e) => setText(e.target.value)} />
          <span className="hint">Agent 원안과 다르게 고친 내용은 확정 기록에 함께 남아요.</span>
        </div>
        <button type="button" className="btn primary large block" disabled={busy || !text.trim()}
          onClick={() => onSubmit(text.trim())}>
          {changed ? `이 내용으로 ${copy.primary}` : `원안 그대로 ${copy.primary}`}
        </button>
      </section>
    </div>
  )
}

function proposerNameOf(p: AgentProposal): string {
  return cardCopy(p).label.split(' · ')[1] ?? 'Agent'
}
