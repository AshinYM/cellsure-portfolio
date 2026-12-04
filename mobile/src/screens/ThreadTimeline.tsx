import type { RefObject } from 'react'
import type { AgentMessage, AgentProposal, GapCell, NotificationItem, ReasonView, ReviewEvent } from '../api/types'
import mascot from '../assets/mascot-mark.png'
import { Icon } from '../components/Icon'
import {
  agentName, avatarOf, cardCopy, clock, contentOf, decidedLine, findPlaceholders, latestOriginalRevision,
  messageKindLabel, parseGapCell, splitByPlaceholder, type TimelineItem,
} from '../domain/thread'
import type { ThreadData } from './threadData'

const MAX_GAP_ROWS = 12
const MAX_BLOCKER_ROWS = 5

function dayLabel(iso: string): string {
  const d = new Date(iso)
  const today = new Date()
  return d.toDateString() === today.toDateString() ? '오늘' : `${d.getMonth() + 1}월 ${d.getDate()}일`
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
        {exceededGaps.slice(0, MAX_GAP_ROWS).map((g) => {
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
        {exceededGaps.length > MAX_GAP_ROWS && (
          <p className="muted" style={{ fontSize: 'var(--fs-1)' }}>외 {exceededGaps.length - MAX_GAP_ROWS}칸은 웹에서 자세히 볼 수 있어요.</p>
        )}
      </div>
      {reasons.length > 0 && (
        <div style={{ borderTop: '1px solid var(--line)', paddingTop: 8, display: 'grid', gap: 6 }}>
          <span className="muted" style={{ fontSize: 'var(--fs-1)', fontWeight: 600 }}>작성된 소명 {reasons.length}건</span>
          {reasons.map((r) => {
            const orig = latestOriginalRevision(r.revisions)
            return orig ? <p key={r.reason.gap_reason_id} style={{ fontSize: 'var(--fs-1)', color: 'var(--ink-2)' }}>{orig.reason_revision_content}</p> : null
          })}
        </div>
      )}
    </details>
  )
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
  const parts = splitByPlaceholder(text)
  return <>{parts.map((part, i) => (/^\[.*\]$/.test(part) ? <span key={i} className="placeholder-mark">{part}</span> : part))}</>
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
          {payload.blockers.slice(0, MAX_BLOCKER_ROWS).map((b, i) => (
            <li key={i}>{b.organization_name ?? b.ledger_name ?? `원장 ${b.ledger_id}`}{b.reason ? ` — ${b.reason}` : ''}</li>
          ))}
        </ul>
      </div>
    )
  }
  return null
}

function DecidedCard({ proposal, decided, kindClass }: { proposal: AgentProposal; decided: string; kindClass: string }) {
  const copy = cardCopy(proposal)
  const failed = proposal.agent_proposal_status === 'FAILED'
  return (
    <section className={'confirm decided' + kindClass} aria-label="처리한 확인 카드">
      <div className="label">{copy.label}</div>
      <div style={{ fontSize: 'var(--fs-2)', color: 'var(--ink-2)', whiteSpace: 'pre-wrap' }}>{copy.contentLabel}: {contentOf(proposal)}</div>
      <div className={failed ? 'result failed' : 'result'}>{!failed && <Icon name="check" size={16} />}{decided}</div>
    </section>
  )
}

function ConfirmCard({ proposal, me, versionNo, deltaSummary }: {
  proposal: AgentProposal
  me: string | null
  versionNo?: number | null
  deltaSummary?: string | null
}) {
  const copy = cardCopy(proposal)
  const content = contentOf(proposal)
  const decided = decidedLine(proposal, me)
  const kindClass = proposal.agent_proposal_kind === 'SUBMIT_REASON' ? ' kind-submit' : ''
  if (decided) return <DecidedCard proposal={proposal} decided={decided} kindClass={kindClass} />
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

interface ThreadContentProps {
  kind: 'version' | 'cycle'
  data: ThreadData | null
  loading: boolean
  error: string | null
  items: readonly TimelineItem[]
  firstPendingId: string | null
  pendingRef: RefObject<HTMLDivElement | null>
  me: string | null
  deltaSummary: string | null
  exceededGaps: readonly GapCell[]
  linkedIds: ReadonlySet<string>
  onBackToList: () => void
}

/** 본문: 불러오기 오류 · 시간순 대화 · 기준 초과 갭 요약 */
export function ThreadContent(props: ThreadContentProps) {
  const { kind, data, items, firstPendingId, pendingRef, me, exceededGaps } = props
  return (
    <div className="content">
      {props.error && !data && (
        <div className="empty">
          <b>{props.error}</b>
          <button type="button" className="btn" onClick={props.onBackToList}>목록으로</button>
        </div>
      )}
      {props.loading && !data && <p className="empty">불러오는 중…</p>}
      <div className="timeline">
        {items.length > 0 && <div className="day">{dayLabel(items[0].at)}</div>}
        {data && data.messages.length === 0 && (
          <NoticeTimeline notifications={data.notifications} events={data.events} />
        )}
        {items.map((item) => item.type === 'message'
          ? <Message key={item.key} message={item.message} />
          : (
            <div key={item.key} ref={item.proposal.agent_proposal_id === firstPendingId ? pendingRef : undefined}>
              <ConfirmCard proposal={item.proposal} me={me} versionNo={data?.versionNo ?? null} deltaSummary={props.deltaSummary} />
            </div>
          ))}
        {kind === 'version' && exceededGaps.length > 0 && (
          <GapSummaryBox exceededGaps={exceededGaps} linkedIds={props.linkedIds} reasons={data?.reasons ?? []} />
        )}
      </div>
    </div>
  )
}
