import { Fragment, useEffect, useRef, useState, type ReactNode } from 'react'
import { Link, useLocation } from 'react-router'
import { isRunDone, type AgentRun } from '../../api/agent'
import { api } from '../../api/endpoints'
import { useAsync } from '../../app/hooks'
import { useCurrentCycle, useSession } from '../../app/session'
import { Async, Empty, Field, useAction } from '../../components/ui'
import { bodySegments, splitFootnotes, type SourceNote } from '../../domain/footnotes'
import { formatDateTime, formatMonthLong } from '../../domain/format'
import { MESSAGE_MAX } from './RunComposer'
import { RUN_POLL_MS, useRunPolling } from './RunCard'
import { reportMeta } from './report'

/** 기록으로 보이는 최근 질문 수. 더 오래된 질문은 목록 API(API-AX-08)에 있지만 이 화면은 최근 것만 보인다. */
const HISTORY_LIMIT = 30
const NUMBERS_NOTICE = '답에 쓰인 숫자는 DB 조회 결과이며, 확정은 사람이 합니다. 이 화면은 숫자를 고치거나 계산하지 않습니다.'
const EMPTY_REPLY = '답변이 비어 있습니다.'
const FAILED_REPLY = 'Agent가 질문에 답하지 못했습니다. 잠시 뒤 다시 질문해 주세요.'

const PLANNING_PROMPTS = [
  '이번 회차에서 계획 대비 갭이 가장 큰 계정 3개를 알려 주세요',
  '미제출 조직과 검토 대기 현황을 요약해 주세요',
  '지급수수료 주요 소명 원문을 요약해 주세요',
]
const ORG_PROMPTS = [
  '우리 조직 최신 제출본의 주요 갭 계정을 알려 주세요',
  '우리 조직의 소명 연결 현황을 요약해 주세요',
  '직전 승인본 대비 금액 변동이 큰 항목을 알려 주세요',
]

interface SelectedEvidence {
  runId: string
  askedAt: string
  source: SourceNote
}

function sourceBadge(text: string): { label: string; tone: 'approved' | 'pending' | 'muted' } {
  if (/검토\s*대기|미승인|반려|\b(?:PENDING|REJECTED|UNAPPROVED)\b/i.test(text)) return { label: '검토·제출본 기준', tone: 'pending' }
  if (/승인본|승인됨|\bAPPROVED\b/i.test(text)) return { label: '승인본 기준', tone: 'approved' }
  return { label: '조회 출처', tone: 'muted' }
}

function extractVersionId(text: string): string | null {
  const match = /(?:버전\s*ID|\bdocument_version_id\b)\s*[:=]?\s*(\d+)\b/i.exec(text)
  return match ? match[1] : null
}

function EvidenceDrawer({ evidence, isPlanning, onClose }: { evidence: SelectedEvidence; isPlanning: boolean; onClose: () => void }) {
  const badge = sourceBadge(evidence.source.text)
  const parts = evidence.source.text.split(/\s+[·|]\s+/).filter(Boolean)
  const versionId = extractVersionId(evidence.source.text)
  const destination = versionId
    ? { to: `/versions/${encodeURIComponent(versionId)}/gaps`, label: '해당 버전 작업공간에서 확인 →' }
    : isPlanning
      ? { to: '/gap-analysis', label: '갭 분석에서 확인하기 →' }
      : { to: '/baseline', label: '기준 버전에서 확인하기 →' }
  return (
    <aside className="agent-evidence-drawer" aria-label="출처 근거 미리보기">
      <div className="agent-ev-head">
        <b>출처 [{evidence.source.label}] · 조회 근거</b>
        <button type="button" className="btn quiet" aria-label="근거 닫기" onClick={onClose}>닫기</button>
      </div>
      <span className="status" data-tone={badge.tone}>{badge.label}</span>
      <dl className="agent-ev-kv">
        <dt>출처 원문</dt>
        <dd>{evidence.source.text}</dd>
        {parts.length > 1 && (
          <>
            <dt>세부 항목</dt>
            <dd>
              <ul className="agent-ev-parts">
                {parts.map((part, idx) => <li key={idx}>{part}</li>)}
              </ul>
            </dd>
          </>
        )}
        <dt>질문 시각</dt>
        <dd><time dateTime={evidence.askedAt}>{formatDateTime(evidence.askedAt)}</time></dd>
      </dl>
      <Link className="btn" to={destination.to}>{destination.label}</Link>
      <p className="muted agent-ev-note">답변의 숫자는 DB 조회 결과만 사용하며, 원문 수치는 연결 화면에서 직접 확인할 수 있습니다.</p>
    </aside>
  )
}

function ReplyBody({
  run,
  selectedKey,
  onSelectSource,
}: {
  run: AgentRun
  selectedKey: string | null
  onSelectSource: (source: SourceNote) => void
}) {
  const { body, sources } = splitFootnotes(run.agent_run_reply_text || EMPTY_REPLY)
  const byLabel = new Map(sources.map((s) => [s.label, s]))
  return (
    <>
      <p className="agent-chat-text">
        {bodySegments(body, sources).map((segment, index) => {
          if (!('cite' in segment)) return <Fragment key={index}>{segment.text}</Fragment>
          const source = byLabel.get(segment.cite)
          const active = selectedKey === `${run.agent_run_id}:${segment.cite}`
          return source ? (
            <button
              key={index}
              type="button"
              className="agent-cite-btn"
              aria-pressed={active}
              aria-label={`출처 ${segment.cite} 근거 보기`}
              onClick={() => onSelectSource(source)}
            >
              [{segment.cite}]
            </button>
          ) : <sup key={index} className="agent-cite">{segment.cite}</sup>
        })}
      </p>
      {sources.length > 0 && (
        <section className="agent-sources" aria-label="출처">
          <h4>출처 (눌러서 근거 보기)</h4>
          <ul>
            {sources.map((source) => {
              const active = selectedKey === `${run.agent_run_id}:${source.label}`
              return (
                <li key={source.label}>
                  <button
                    type="button"
                    className="agent-source-item"
                    aria-pressed={active}
                    onClick={() => onSelectSource(source)}
                  >
                    <span className="agent-cite-label">{source.label}</span>
                    <span>{source.text}</span>
                  </button>
                </li>
              )
            })}
          </ul>
        </section>
      )}
    </>
  )
}

function Reply({
  run,
  pollError,
  selectedKey,
  onSelectSource,
}: {
  run: AgentRun
  pollError: string | null
  selectedKey: string | null
  onSelectSource: (source: SourceNote) => void
}) {
  if (!isRunDone(run.agent_run_status)) {
    return (
      <>
        <p className="muted" role="status">답을 만드는 중입니다. {RUN_POLL_MS / 1000}초마다 확인합니다.</p>
        {pollError && <p className="form-error" role="alert">상태를 읽지 못했습니다. 다시 시도합니다. {pollError}</p>}
      </>
    )
  }
  if (run.agent_run_status === 'FAILED') return <p className="form-error" role="alert">{run.agent_run_error_message || FAILED_REPLY}</p>
  return <ReplyBody run={run} selectedKey={selectedKey} onSelectSource={onSelectSource} />
}

/** 질문 말풍선과 답 말풍선 한 쌍. 끝나지 않은 질문은 이어서 상태를 읽는다. */
function ChatTurn({
  initial,
  selectedKey,
  onSelectSource,
}: {
  initial: AgentRun
  selectedKey: string | null
  onSelectSource: (run: AgentRun, source: SourceNote) => void
}) {
  const { run, pollError } = useRunPolling(initial)
  return (
    <article className="agent-chat-turn" aria-label="질문과 답">
      <div className="agent-bubble agent-bubble-ask">
        <header><span className="agent-bubble-who">나</span><time className="muted" dateTime={run.agent_run_created_at}>{formatDateTime(run.agent_run_created_at)}</time></header>
        <p className="agent-chat-text">{run.agent_run_message}</p>
      </div>
      <div className="agent-bubble agent-bubble-reply">
        <header><span className="agent-bubble-who">CellSure 분석 Agent</span></header>
        <Reply run={run} pollError={pollError} selectedKey={selectedKey} onSelectSource={(source) => onSelectSource(run, source)} />
      </div>
    </article>
  )
}

function AskForm({
  message,
  parentRunId,
  onChange,
  onCreated,
}: {
  message: string
  /** 이어 물을 바로 앞 질문(API-AX-07 parent_agent_run_id). 첫 질문이면 null이고 필드를 보내지 않는다 */
  parentRunId: string | null
  onChange: (next: string) => void
  onCreated: (run: AgentRun) => void
}) {
  const action = useAction()
  const tooLong = message.length > MESSAGE_MAX
  const canSend = message.trim() !== '' && !tooLong && !action.busy
  const send = () => action.run(async () => {
    const run = await api.createAgentRun(parentRunId
      ? { agent_run_kind: 'ASK', message, parent_agent_run_id: parentRunId }
      : { agent_run_kind: 'ASK', message })
    onChange('')
    onCreated(run)
  })
  return (
    <form className="agent-composer" aria-label="분석 질문" onSubmit={(event) => { event.preventDefault(); if (canSend) void send() }}>
      <Field label="질문" hint={`${message.length} / ${MESSAGE_MAX}자`} error={tooLong ? `${MESSAGE_MAX}자까지 쓸 수 있습니다.` : null}>
        {(props) => <textarea {...props} rows={3} value={message} onChange={(event) => onChange(event.target.value)} placeholder="예: 이번 회차에서 계획 대비 갭이 가장 큰 계정과 소명 요약을 알려 주세요" />}
      </Field>
      {action.error && <p className="form-error" role="alert">{action.error}</p>}
      <div className="row-actions"><button type="submit" className="btn primary" disabled={!canSend}>{action.busy ? '보내는 중' : '질문 보내기'}</button></div>
    </form>
  )
}

interface ConversationProps {
  sidePanel?: ReactNode
  onSourceSelected?: () => void
}

function Conversation({ initial, sidePanel, onSourceSelected }: ConversationProps & { initial: AgentRun[] }) {
  const { isPlanning } = useSession()
  const currentCycle = useCurrentCycle()
  const location = useLocation()
  const [runs, setRuns] = useState(initial)
  const [message, setMessage] = useState('')
  const [evidence, setEvidence] = useState<SelectedEvidence | null>(null)
  const inInsights = location.pathname.startsWith('/insights')
  const feed = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (feed.current && !inInsights) feed.current.scrollTop = feed.current.scrollHeight
  }, [inInsights, runs.length])
  const prompts = isPlanning ? PLANNING_PROMPTS : ORG_PROMPTS
  const selectedKey = evidence ? `${evidence.runId}:${evidence.source.label}` : null

  const ask = <AskForm message={message} parentRunId={runs[0]?.agent_run_id ?? null} onChange={setMessage} onCreated={(run) => setRuns((previous) => [run, ...previous])} />
  return (
    <div className="agent-chat-wrap">
      <div className="agent-grounding">
        <span>
          <b>분석 대화</b> · {NUMBERS_NOTICE}
          {inInsights && <> <Link to="/agent?view=chat">Agent 분석 대화로 열기 →</Link></>}
        </span>
        {currentCycle && (
          <span className="agent-grounding-cycle">기준 회차: {formatMonthLong(currentCycle.collection_cycle_collection_month)}</span>
        )}
      </div>
      <div className={evidence || sidePanel ? 'agent-rag-grid has-drawer' : 'agent-rag-grid'}>
        <div className="agent-chat">
          {inInsights && ask}
          <div className="agent-chat-feed" ref={feed}>
            {runs.length === 0 ? (
              <Empty title="아직 한 질문이 없습니다" description="질문을 보내면 Agent가 DB를 조회해 답합니다. 답의 출처를 누르면 근거가 열립니다.">
                <div className="agent-prompt-chips" role="group" aria-label="추천 질문">
                  {prompts.map((prompt) => (
                    <button key={prompt} type="button" className="agent-fchip" onClick={() => setMessage(prompt)}>{prompt}</button>
                  ))}
                </div>
              </Empty>
            ) : (
              <section className="agent-thread" aria-label="대화 기록">
                {(inInsights ? runs : runs.toReversed()).map((run) => (
                  <ChatTurn
                    key={run.agent_run_id}
                    initial={run}
                    selectedKey={selectedKey}
                    onSelectSource={(activeRun, source) => {
                      setEvidence({ runId: activeRun.agent_run_id, askedAt: activeRun.agent_run_created_at, source })
                      onSourceSelected?.()
                    }}
                  />
                ))}
              </section>
            )}
          </div>
          {!inInsights && ask}
        </div>
        {sidePanel || (evidence && <EvidenceDrawer evidence={evidence} isPlanning={isPlanning} onClose={() => setEvidence(null)} />)}
      </div>
    </div>
  )
}

/** UI-16 분석 대화(FR-M6-01·04·08·13). 질문은 ASK 실행(API-AX-07)으로 보내고 답은 같은 실행을 읽어 보인다. 열람 범위는 서버가 정한다. */
export function ChatPanel(props: ConversationProps = {}) {
  const history = useAsync(() => api.agentRuns(), [])
  return (
    <Async state={history}>
      {(runs) => <Conversation {...props} initial={runs.filter((run) => run.agent_run_kind === 'ASK' && !reportMeta(run)).toSorted((a, b) => b.agent_run_created_at.localeCompare(a.agent_run_created_at)).slice(0, HISTORY_LIMIT)} />}
    </Async>
  )
}
