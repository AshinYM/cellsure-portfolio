import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { ApiError } from '../api/client'
import { api } from '../api/endpoints'
import type {
  AgentMessage, AgentProposal, AgentThread, GapCell, NotificationItem, ReasonView, ReviewEvent,
} from '../api/types'
import { useLoad } from '../app/hooks'
import { openExternal } from '../app/native'
import { useSession } from '../app/session'
import { Icon } from '../components/Icon'
import {
  agentName, avatarOf, cardCopy, clock, contentOf, decidedLine, findPlaceholders, gapDeltaSummary, hasPlaceholder,
  messageKindLabel, parseGapCell, threadProgressStep, threadTitle, timeline,
} from '../domain/thread'
import mascot from '../assets/mascot-mark.png'
import { EditSheet, ReasonSheet, RejectSheet } from './ThreadSheets'

interface ThreadData {
  thread: AgentThread | null
  title: string
  versionNo: number | null
  workflowStatus: string | null
  versionRowVersion: number | null
  uploaderId: string | null
  parseRunId: string | null
  messages: AgentMessage[]
  proposals: AgentProposal[]
  gaps: GapCell[]
  reasons: ReasonView[]
  events: ReviewEvent[]
  notifications: NotificationItem[]
}

async function loadThreadData(client: ReturnType<typeof useSession>['client'], kind: 'version' | 'cycle', id: string): Promise<ThreadData> {
  if (kind === 'cycle') {
    const d = await api.thread(client, 'cycle', id)
    return {
      thread: d.thread,
      title: threadTitle(d.thread),
      versionNo: null,
      workflowStatus: null,
      versionRowVersion: null,
      uploaderId: null,
      parseRunId: null,
      messages: d.messages,
      proposals: d.proposals,
      gaps: [],
      reasons: [],
      events: [],
      notifications: [],
    }
  }

  const [threadRes, gapsRes, reasonsRes, historyRes, recRes, cyclesRes] = await Promise.allSettled([
    api.thread(client, 'version', id),
    api.gaps(client, id),
    api.reasons(client, id),
    api.reviewHistory(client, id),
    api.recognition(client, id),
    api.cycles(client),
  ])

  const threadDetail = threadRes.status === 'fulfilled' ? threadRes.value : null
  const gapsView = gapsRes.status === 'fulfilled' ? gapsRes.value : null
  const reasons = reasonsRes.status === 'fulfilled' ? reasonsRes.value : []
  const events = historyRes.status === 'fulfilled' ? historyRes.value.events : []
  const recognition = recRes.status === 'fulfilled' ? recRes.value : null

  if (!threadDetail && !gapsView) {
    throw threadRes.status === 'rejected' ? threadRes.reason : new Error('대화방을 불러오지 못했습니다.')
  }

  let subTitle: string | null = null
  let notifications: NotificationItem[] = []
  if (cyclesRes.status === 'fulfilled') {
    const activeCycle = cyclesRes.value.find((c) => c.collection_cycle_status === 'OPEN') ?? cyclesRes.value.at(-1)
    if (activeCycle) {
      const subs = await api.submissions(client, activeCycle.collection_cycle_id).catch(() => [])
      const match = subs.find((s) => s.versions.some((v) => v.document_version_id === id))
      if (match) {
        const ver = match.versions.find((v) => v.document_version_id === id)
        const org = match.ledger.organization_name || match.ledger.ledger_name.replace(/\s+첨부.*$/, '')
        const baseName = match.ledger.ledger_name.startsWith(org) ? match.ledger.ledger_name : `${org} · ${match.ledger.ledger_name}`
        subTitle = `${baseName}${ver ? ` v${ver.document_version_version_no}` : ''}`
        notifications = match.notifications.filter((n) => n.document_version_id === id)
      }
    }
  }

  const ver = gapsView?.version ?? recognition?.version
  const title = threadDetail ? threadTitle(threadDetail.thread) : (subTitle ?? `버전 v${ver?.document_version_version_no ?? id}`)
  const versionNo = threadDetail?.thread.document_version_version_no ?? ver?.document_version_version_no ?? null
  const parseRunId = gapsView?.comparisons[0]?.current_parse_run_id ?? recognition?.parse_run.parse_run_id ?? null

  return {
    thread: threadDetail?.thread ?? null,
    title,
    versionNo,
    workflowStatus: ver?.document_version_workflow_status ?? null,
    versionRowVersion: ver?.document_version_row_version ?? null,
    uploaderId: ver?.app_user_id ?? null,
    parseRunId,
    messages: threadDetail?.messages ?? [],
    proposals: threadDetail?.proposals ?? [],
    gaps: gapsView?.gaps ?? [],
    reasons,
    events,
    notifications,
  }
}

/** M-03 대화방 · Ping/반려 확인 · 소명 작성 · 경영기획 승인/반려 */
export function Thread({ kind, id, wide = false }: { kind: 'version' | 'cycle'; id: string; wide?: boolean }) {
  const session = useSession()
  const navigate = useNavigate()
  const detail = useLoad(() => loadThreadData(session.client, kind, id), [session.client, kind, id], 15_000)
  const [editing, setEditing] = useState<AgentProposal | null>(null)
  const [discarding, setDiscarding] = useState<AgentProposal | null>(null)
  const [writingReason, setWritingReason] = useState(false)
  const [rejectingDirect, setRejectingDirect] = useState(false)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)
  const [toast, setToast] = useState<string | null>(null)
  const pendingRef = useRef<HTMLDivElement | null>(null)

  const me = session.me?.user.app_user_id ?? null
  const isPlanner = session.me?.user.app_user_role === 'PLANNER'

  useEffect(() => {
    if (!toast) return undefined
    const timer = window.setTimeout(() => setToast(null), 4000)
    return () => window.clearTimeout(timer)
  }, [toast])

  const data = detail.data
  const pendingProposals = (data?.proposals ?? []).filter((p) => p.agent_proposal_status === 'PENDING')
  const firstPendingId = pendingProposals[0]?.agent_proposal_id ?? null

  useEffect(() => {
    if (firstPendingId && pendingRef.current && typeof pendingRef.current.scrollIntoView === 'function') {
      pendingRef.current.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
    }
  }, [firstPendingId])

  async function runAction(work: () => Promise<void>, successToast?: string) {
    setBusy(true)
    setNotice(null)
    try {
      await work()
      if (successToast) setToast(successToast)
    } catch (e) {
      setNotice(e instanceof ApiError && e.status === 409
        ? '다른 담당자가 먼저 처리했어요. 최신 상태를 불러오세요.'
        : e instanceof Error ? e.message : '처리하지 못했어요.')
    } finally {
      setEditing(null)
      setDiscarding(null)
      setWritingReason(false)
      setRejectingDirect(false)
      setBusy(false)
      await detail.reload()
    }
  }

  async function actProposal(work: () => Promise<AgentProposal>) {
    await runAction(async () => {
      const out = await work()
      if (out.agent_proposal_status === 'FAILED') {
        setNotice('CellSure가 실행하지 못했어요. 카드의 이유를 확인하세요.')
        return
      }
      if (out.agent_proposal_status === 'CONFIRMED' && out.agent_proposal_kind === 'REVIEW_DECISION') {
        setToast(`${out.agent_proposal_payload.decision === 'REJECT' ? '반려' : '승인'} 확정 완료 · ${clock(out.agent_proposal_decided_at ?? new Date().toISOString())}`)
      }
    })
  }

  const exceededGaps = (data?.gaps ?? []).filter((g) => g.gap_cell_exceeds_threshold)
  const linkedIds = new Set((data?.reasons ?? []).flatMap((r) => r.links.map((l) => l.gap_cell_id)))
  const unexplainedGaps = exceededGaps.filter((g) => !linkedIds.has(g.gap_cell_id))
  const hasSubmitEvent = (data?.events ?? []).some((e) => e.review_event_action === 'SUBMIT')
  const items = data ? timeline(data.messages, data.proposals) : []
  const progress = threadProgressStep({
    kind,
    workflowStatus: data?.workflowStatus ?? null,
    proposals: data?.proposals ?? [],
    hasSubmitEvent,
    unexplainedCount: unexplainedGaps.length,
  })
  const webPath = kind === 'version' ? `/versions/${id}/gaps` : '/aggregates'
  const activeProposal = pendingProposals[0] ?? null
  const deltaSummary = gapDeltaSummary(exceededGaps)

  async function handleSaveReason(opts: { content: string; gapCellIds: string[]; reviseReasonId: string | null; submitAfter: boolean }) {
    await runAction(async () => {
      const saved = opts.reviseReasonId
        ? await api.reviseReason(session.client, opts.reviseReasonId, opts.content, opts.gapCellIds)
        : await api.saveReason(session.client, id, opts.content, opts.gapCellIds)
      if (opts.submitAfter && data?.versionRowVersion != null) {
        const revIds = (data.reasons ?? [])
          .filter((r) => r.reason.gap_reason_id !== saved.reason.gap_reason_id)
          .map((r) => [...r.revisions].filter((rev) => rev.reason_revision_reason_kind === 'ORIGINAL').at(-1)?.reason_revision_id)
          .filter((x): x is string => Boolean(x))
        const latestSavedRev = [...saved.revisions].filter((rev) => rev.reason_revision_reason_kind === 'ORIGINAL').at(-1)?.reason_revision_id
        if (latestSavedRev) revIds.push(latestSavedRev)
        await api.requestReview(session.client, id, revIds, data.versionRowVersion)
      }
    }, opts.submitAfter ? '소명 저장 및 검토 요청을 보냈어요.' : '소명을 저장했어요.')
  }

  async function handleSubmitReview() {
    if (!data || data.versionRowVersion == null) return
    const revIds = data.reasons
      .map((r) => [...r.revisions].filter((rev) => rev.reason_revision_reason_kind === 'ORIGINAL').at(-1)?.reason_revision_id)
      .filter((x): x is string => Boolean(x))
    await runAction(async () => {
      await api.requestReview(session.client, id, revIds, data.versionRowVersion!)
    }, '경영기획에 검토를 요청했어요.')
  }

  async function handleRequestAgentDraft() {
    await runAction(async () => {
      await api.createAgentRun(session.client, {
        agent_run_kind: data?.workflowStatus === 'REJECTED' ? 'REVISE_REASON' : 'DRAFT_REASON',
        document_version_id: id,
        message: '미소명 갭을 확인해 소명 초안을 작성해 주세요.',
      })
    }, '부서 Agent에게 소명 초안을 요청했어요.')
  }

  async function handleApproveDirect() {
    if (!data || data.versionRowVersion == null || !data.parseRunId) return
    await runAction(async () => {
      await api.approve(session.client, id, data.parseRunId!, data.versionRowVersion!)
    }, `승인 완료 · ${clock(new Date().toISOString())}`)
  }

  async function handleRejectDirect(comment: string) {
    if (!data || data.versionRowVersion == null || !data.parseRunId) return
    await runAction(async () => {
      await api.reject(session.client, id, data.parseRunId!, comment, data.versionRowVersion!)
    }, `반려 확정 · ${clock(new Date().toISOString())}`)
  }

  return (
    <div className="screen">
      <header className="topbar">
        {!wide && (
          <Link to="/threads" className="icon-btn" aria-label="대화방 목록으로"><Icon name="back" /></Link>
        )}
        <div className="title">
          <b>{data ? data.title : '대화방'}</b>
          <span>{kind === 'cycle' ? '경영기획 Agent · 부서 Agent · 나' : '부서 Agent · 경영기획 Agent · 나'}</span>
        </div>
        <button type="button" className="icon-btn" aria-label="웹에서 열기" onClick={() => void openExternal(session.webBase.replace(/\/+$/, '') + webPath)}>
          <Icon name="external" size={20} />
        </button>
      </header>
      {data && (
        <div className="mini-steps" aria-label="진행 단계">
          <span><b>{progress.label}</b> ({progress.steps.length}단계 중)</span>
          <div className="dots" aria-hidden="true">
            {progress.steps.map((s, idx) => (
              <i key={s} className={(progress.completed ? idx + 1 <= progress.step : idx + 1 < progress.step) ? 'done' : idx + 1 === progress.step ? 'now' : undefined} />
            ))}
          </div>
        </div>
      )}
      <div className="content">
        {detail.error && !data && (
          <div className="empty">
            <b>{detail.error}</b>
            <button type="button" className="btn" onClick={() => navigate('/threads')}>목록으로</button>
          </div>
        )}
        {detail.loading && !data && <p className="empty">불러오는 중…</p>}
        <div className="timeline">
          {items.length > 0 && <div className="day">{dayLabel(items[0].at)}</div>}
          {data && data.messages.length === 0 && (
            <NoticeTimeline notifications={data.notifications} events={data.events} />
          )}
          {items.map((item) => item.type === 'message'
            ? <Message key={item.key} message={item.message} />
            : (
              <div key={item.key} ref={item.proposal.agent_proposal_id === firstPendingId ? pendingRef : undefined}>
                <ConfirmCard proposal={item.proposal} me={me} versionNo={data?.versionNo ?? null} deltaSummary={deltaSummary} />
              </div>
            ))}
          {kind === 'version' && exceededGaps.length > 0 && (
            <GapSummaryBox exceededGaps={exceededGaps} linkedIds={linkedIds} reasons={data?.reasons ?? []} />
          )}
        </div>
      </div>

      {/* 처리 결과는 누른 버튼(하단 바) 바로 위에 띄운다. 본문 맨 위에 두면 아래로 내린 상태에서 실패 안내가 안 보였다(QA A-8, 12/4) */}
      {(toast || notice) && (
        <div className="action-feedback">
          {toast && <div className="toast" role="status"><Icon name="check" size={16} />{toast}</div>}
          {notice && (
            <div className="notice notice-row" role="alert">
              <span>{notice}</span>
              <button type="button" className="btn" style={{ minHeight: 34, padding: '0 10px' }} onClick={() => void detail.reload()}>새로 고침</button>
            </div>
          )}
        </div>
      )}
      <ThumbBar
        kind={kind}
        activeProposal={activeProposal}
        workflowStatus={data?.workflowStatus ?? null}
        isPlanner={isPlanner}
        isSelfUpload={Boolean(data?.uploaderId && me && data.uploaderId === me)}
        exceededCount={exceededGaps.length}
        unexplainedCount={unexplainedGaps.length}
        hasSubmitEvent={hasSubmitEvent}
        canActDirect={Boolean(data?.parseRunId && data?.versionRowVersion != null)}
        busy={busy}
        onConfirmProposal={(p) => void actProposal(() => api.confirm(session.client, p))}
        onEditProposal={setEditing}
        onDiscardProposal={setDiscarding}
        onOpenReason={() => setWritingReason(true)}
        onRequestAgentDraft={() => void handleRequestAgentDraft()}
        onSubmitReview={() => void handleSubmitReview()}
        onApproveDirect={() => void handleApproveDirect()}
        onOpenReject={() => setRejectingDirect(true)}
        onOpenWeb={() => void openExternal(session.webBase.replace(/\/+$/, '') + webPath)}
      />

      {editing && (
        <EditSheet proposal={editing} busy={busy} onClose={() => setEditing(null)}
          onSubmit={(text) => void actProposal(() => api.confirm(session.client, editing, text))} />
      )}
      {writingReason && (
        <ReasonSheet
          exceededGaps={exceededGaps}
          linkedIds={linkedIds}
          existingReason={unexplainedGaps.length === 0 ? (data?.reasons[0] ?? null) : null}
          busy={busy}
          onClose={() => setWritingReason(false)}
          onSave={(opts) => void handleSaveReason(opts)}
        />
      )}
      {rejectingDirect && (
        <RejectSheet busy={busy} onClose={() => setRejectingDirect(false)} onReject={(c) => void handleRejectDirect(c)} />
      )}
      {discarding && (
        <div className="scrim center" role="presentation">
          <div className="dialog" role="alertdialog" aria-modal="true" aria-labelledby="discard-title">
            <h2 id="discard-title" style={{ fontSize: 'var(--fs-4)' }}>이 제안을 버릴까요?</h2>
            <p className="muted">버리면 되돌릴 수 없어요. Agent가 다시 제안하기 전까지 이 건은 진행되지 않아요.</p>
            <div className="btn-row">
              <button type="button" className="btn" onClick={() => setDiscarding(null)}>취소</button>
              <button type="button" className="btn danger" disabled={busy}
                onClick={() => void actProposal(() => api.discard(session.client, discarding))}>버리기</button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

function NoticeTimeline({ notifications, events }: { notifications: readonly NotificationItem[]; events: readonly ReviewEvent[] }) {
  const rows = [
    ...notifications.map((n) => ({
      key: 'n' + n.notification_id,
      at: n.notification_scheduled_at,
      kind: messageKindLabel(n.notification_kind),
      text: n.notification_kind === 'REJECTED' ? '경영기획에서 반려했어요. 사유를 확인하고 소명을 보완해 주세요.' : '기준 초과 갭에 대한 소명 요청(Ping)이 도착했어요.',
    })),
    ...events.filter((e) => e.review_event_action !== 'SUPERSEDE').map((e) => ({
      key: 'e' + e.review_event_id,
      at: e.review_event_acted_at,
      kind: messageKindLabel(e.review_event_action),
      text: e.review_event_review_comment || `${messageKindLabel(e.review_event_action)} 처리되었어요.`,
    })),
  ].sort((a, b) => Date.parse(a.at) - Date.parse(b.at))
  if (rows.length === 0) return null
  return (
    <>
      {rows.map((r) => (
        <div key={r.key} className="msg">
          <div className="who">
            <span className="avatar" aria-hidden="true">알</span>
            <span>CellSure 안내</span>
            <time dateTime={r.at}>{clock(r.at)}</time>
          </div>
          <div className="bubble">
            {r.text}
            <br />
            <span className="kind">{r.kind}</span>
          </div>
        </div>
      ))}
    </>
  )
}

function GapSummaryBox({ exceededGaps, linkedIds, reasons }: {
  exceededGaps: readonly GapCell[]
  linkedIds: ReadonlySet<string>
  reasons: readonly ReasonView[]
}) {
  const unexplained = exceededGaps.filter((g) => !linkedIds.has(g.gap_cell_id))
  return (
    <details className="gap-box" open={unexplained.length > 0}>
      <summary>
        <span>기준 초과 갭 {exceededGaps.length}칸 · 미소명 {unexplained.length}칸</span>
        <span className={unexplained.length > 0 ? 'tag warn' : 'tag ok'}>{unexplained.length > 0 ? '확인 필요' : '소명 완료'}</span>
      </summary>
      <div className="gap-list">
        {exceededGaps.slice(0, 12).map((g) => {
          const p = parseGapCell(g)
          const linked = linkedIds.has(g.gap_cell_id)
          return (
            <div key={g.gap_cell_id} className="gap-item">
              <span className="meta">
                <b>{p.accountKey} · {p.periodLabel}</b>
                <span className="muted">{linked ? '소명 연결됨' : '미소명'}</span>
              </span>
              <span className="delta">{p.deltaText}{p.rateText ? ` (${p.rateText})` : ''}</span>
            </div>
          )
        })}
        {exceededGaps.length > 12 && (
          <p className="muted" style={{ fontSize: 'var(--fs-1)' }}>외 {exceededGaps.length - 12}칸은 웹에서 자세히 볼 수 있어요.</p>
        )}
      </div>
      {reasons.length > 0 && (
        <div style={{ borderTop: '1px solid var(--line)', paddingTop: 8, display: 'grid', gap: 6 }}>
          <span className="muted" style={{ fontSize: 'var(--fs-1)', fontWeight: 600 }}>작성된 소명 {reasons.length}건</span>
          {reasons.map((r) => {
            const orig = [...r.revisions].filter((rev) => rev.reason_revision_reason_kind === 'ORIGINAL').at(-1)
            return orig ? <p key={r.reason.gap_reason_id} style={{ fontSize: 'var(--fs-1)', color: 'var(--ink-2)' }}>{orig.reason_revision_content}</p> : null
          })}
        </div>
      )}
    </details>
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
        <span className="kind">{messageKindLabel(message.agent_message_kind)}</span>
      </div>
    </div>
  )
}

/** 초안의 [확인 필요] 같은 빈칸을 눈에 띄게 */
function Highlighted({ text }: { text: string }) {
  const parts = text.split(/(\[[^\]\n]{1,20}\])/)
  return <>{parts.map((part, i) => (/^\[.*\]$/.test(part) ? <span key={i} className="placeholder-mark">{part}</span> : part))}</>
}

export function ConfirmCard({ proposal, me, versionNo, deltaSummary }: {
  proposal: AgentProposal
  me: string | null
  versionNo?: number | null
  deltaSummary?: string | null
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
  const tokens = findPlaceholders(content)
  const gapCount = proposal.agent_proposal_payload.gap_cell_ids?.length
  return (
    <section className={'confirm' + kindClass} aria-label="확인 카드">
      <div className="ask">
        <img src={mascot} alt="" />
        <b>확인할 게 1건 있어요.<br />아래 엄지 영역에서 바로 처리하세요.</b>
      </div>
      {tokens.length > 0 && (
        <div className="warn-banner">초안에 빈칸 {tokens.length}개가 있어 '고쳐서 처리'를 먼저 권해요</div>
      )}
      <div className="ev-chips">
        {versionNo != null && <span>버전 v{versionNo}</span>}
        <span>{copy.label.split(' · ')[0]}</span>
        {gapCount ? <span>연결 갭 {gapCount}칸</span> : null}
        {deltaSummary && proposal.agent_proposal_kind !== 'AGGREGATE_DECISION' && <span>{deltaSummary}</span>}
      </div>
      <div className="proposal">
        <div className="label">{copy.label}</div>
        {copy.contentLabel}: <Highlighted text={content} />
      </div>
      <Evidence proposal={proposal} />
    </section>
  )
}

function ThumbBar(props: {
  kind: 'version' | 'cycle'
  activeProposal: AgentProposal | null
  workflowStatus: string | null
  isPlanner: boolean
  isSelfUpload: boolean
  exceededCount: number
  unexplainedCount: number
  hasSubmitEvent: boolean
  canActDirect: boolean
  busy: boolean
  onConfirmProposal: (p: AgentProposal) => void
  onEditProposal: (p: AgentProposal) => void
  onDiscardProposal: (p: AgentProposal) => void
  onOpenReason: () => void
  onRequestAgentDraft: () => void
  onSubmitReview: () => void
  onApproveDirect: () => void
  onOpenReject: () => void
  onOpenWeb: () => void
}) {
  const { activeProposal, busy } = props
  if (activeProposal) {
    const copy = cardCopy(activeProposal)
    const editFirst = copy.edit !== null && hasPlaceholder(contentOf(activeProposal))
    return (
      <div className="thumb-bar" role="region" aria-label="하단 주 행동 바">
        {editFirst ? (
          <>
            <button type="button" className="btn primary block" disabled={busy} onClick={() => props.onEditProposal(activeProposal)}>{copy.edit}</button>
            <div className="btn-row">
              <button type="button" className="btn sub" disabled={busy} onClick={() => props.onConfirmProposal(activeProposal)}>그대로 {copy.primary}</button>
              <button type="button" className="btn sub danger" disabled={busy} onClick={() => props.onDiscardProposal(activeProposal)}>버리기</button>
            </div>
          </>
        ) : (
          <>
            <button type="button" className="btn primary block" disabled={busy} onClick={() => props.onConfirmProposal(activeProposal)}>{copy.primary}</button>
            <div className={copy.edit ? 'btn-row' : undefined}>
              {copy.edit && <button type="button" className="btn sub" disabled={busy} onClick={() => props.onEditProposal(activeProposal)}>{copy.edit}</button>}
              <button type="button" className={copy.edit ? 'btn sub danger' : 'btn sub danger block'} disabled={busy} onClick={() => props.onDiscardProposal(activeProposal)}>버리기</button>
            </div>
          </>
        )}
      </div>
    )
  }

  const isInQueue = props.hasSubmitEvent || props.exceededCount === 0
  if (props.kind === 'version' && props.canActDirect) {
    if (!props.isPlanner && props.workflowStatus === 'REJECTED') {
      return (
        <div className="thumb-bar" role="region" aria-label="하단 주 행동 바">
          {props.exceededCount > 0 ? (
            <>
              <button type="button" className="btn primary block" disabled={busy} onClick={props.onOpenReason}>소명 보완·재요청</button>
              <div className="btn-row">
                <button type="button" className="btn sub" disabled={busy} onClick={props.onRequestAgentDraft}>Agent 초안 요청</button>
                <button type="button" className="btn sub" disabled={busy} onClick={props.onOpenWeb}>웹에서 열기</button>
              </div>
            </>
          ) : (
            <button type="button" className="btn primary block" disabled={busy} onClick={props.onOpenWeb}>웹에서 새 버전 올리기</button>
          )}
        </div>
      )
    }
    if (!props.isPlanner && props.workflowStatus === 'PENDING_REVIEW' && !props.hasSubmitEvent) {
      return (
        <div className="thumb-bar" role="region" aria-label="하단 주 행동 바">
          {props.unexplainedCount > 0 ? (
            <button type="button" className="btn primary block" disabled={busy} onClick={props.onOpenReason}>소명 작성하기</button>
          ) : (
            <button type="button" className="btn primary block" disabled={busy} onClick={props.onSubmitReview}>검토 요청하기</button>
          )}
          <div className="btn-row">
            <button type="button" className="btn sub" disabled={busy} onClick={props.onRequestAgentDraft}>Agent 초안 요청</button>
            <button type="button" className="btn sub" disabled={busy} onClick={props.onOpenWeb}>웹에서 열기</button>
          </div>
        </div>
      )
    }
    if (props.isPlanner && props.workflowStatus === 'PENDING_REVIEW' && !props.isSelfUpload && isInQueue) {
      return (
        <div className="thumb-bar" role="region" aria-label="하단 주 행동 바">
          <button type="button" className="btn primary block" disabled={busy} onClick={props.onApproveDirect}>승인하기</button>
          <div className="btn-row">
            <button type="button" className="btn sub danger" disabled={busy} onClick={props.onOpenReject}>반려하기</button>
            <button type="button" className="btn sub" disabled={busy} onClick={props.onOpenWeb}>웹에서 열기</button>
          </div>
        </div>
      )
    }
  }

  const footnoteText = props.workflowStatus === 'APPROVED'
    ? '경영기획 최종 승인이 완료된 버전이에요.'
    : props.isSelfUpload && props.isPlanner && props.workflowStatus === 'PENDING_REVIEW'
      ? '내가 올린 버전은 다른 경영기획 담당자가 검토해요.'
      : !props.isPlanner && props.workflowStatus === 'PENDING_REVIEW' && props.hasSubmitEvent
        ? '소명 제출을 마쳤어요. 경영기획 검토를 기다리고 있어요.'
        : props.isPlanner && props.workflowStatus === 'PENDING_REVIEW' && !isInQueue
          ? '조직 담당자의 소명·검토 요청을 기다리고 있어요.'
          : 'Agent끼리의 대화입니다. 결정은 확인 카드에서 해요.'

  return <footer className="footnote"><Icon name="info" size={16} />{footnoteText}</footer>
}

/** 근거 요약: 소명은 연결한 갭 셀 수, 집계 보류는 막는 원장. 금액은 웹에서 본다 */
function Evidence({ proposal }: { proposal: AgentProposal }) {
  const payload = proposal.agent_proposal_payload
  if (proposal.agent_proposal_kind === 'SUBMIT_REASON' && payload.gap_cell_ids?.length) {
    return <div className="evidence">연결한 갭 셀 {payload.gap_cell_ids.length}개 · 상세 격자는 웹에서 볼 수 있어요</div>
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
