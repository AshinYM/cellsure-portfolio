import { useEffect, useId, useRef, useState, type Ref } from 'react'
import { Link, useLocation } from 'react-router'
import type { AgentRun } from '../../api/agent'
import { api } from '../../api/endpoints'
import { useAsync } from '../../app/hooks'
import { useCurrentCycle, useSession } from '../../app/session'
import { Icon } from '../../components/Icon'
import { Async, Empty, useAction } from '../../components/ui'
import type { SourceNote } from '../../domain/footnotes'
import { formatMonthLong } from '../../domain/format'
import { ChatTurn, EvidencePanel, type SelectedEvidence } from './chatParts'
import { MESSAGE_MAX } from './RunComposer'
import { reportMeta } from './report'
import '../insights/analysisChat.css'

/** 기록으로 보이는 최근 질문 수. 더 오래된 질문은 목록 API(API-AX-08)에 있지만 이 화면은 최근 것만 보인다. */
const HISTORY_LIMIT = 30
/** '새 대화'를 누를 때 마지막 질문 번호를 사용자별로 기억한다. 그 뒤 새 질문이 없으면 다시 열어도 빈 대화로 시작한다 */
const NEW_CONVERSATION_KEY = 'cellsure.agent.newConversationAfter'

function readNewConversationMark(userId: string): string | null {
  try {
    return localStorage.getItem(`${NEW_CONVERSATION_KEY}:${userId}`)
  } catch {
    return null // 저장소를 막아 둔 브라우저에서는 다시 열면 마지막 대화가 보인다
  }
}

function saveNewConversationMark(userId: string, runId: string) {
  try {
    localStorage.setItem(`${NEW_CONVERSATION_KEY}:${userId}`, runId)
  } catch {
    // 저장소를 막아 둔 브라우저에서는 이번 화면에만 새 대화가 적용된다
  }
}

/**
 * 가장 최근 대화 하나(최신 순). 대화는 이어 묻기(parent_agent_run_id)로 이어진 질문들이다(API-AX-07).
 * 리포트 초안 등 ASK가 아닌 요청은 뺀다. '새 대화' 뒤 새 질문이 없으면(마지막 질문이 기억한 번호) 빈 대화다.
 */
export function latestConversation(runs: AgentRun[], newConversationAfter: string | null): AgentRun[] {
  const asks = runs.filter((run) => run.agent_run_kind === 'ASK' && !reportMeta(run))
    .toSorted((a, b) => b.agent_run_created_at.localeCompare(a.agent_run_created_at))
  const head = asks[0]
  if (!head || head.agent_run_id === newConversationAfter) return []
  const byId = new Map(asks.map((run) => [run.agent_run_id, run]))
  const thread: AgentRun[] = []
  for (let run: AgentRun | undefined = head; run && thread.length < HISTORY_LIMIT;
    run = run.parent_agent_run_id ? byId.get(run.parent_agent_run_id) : undefined) {
    thread.push(run)
  }
  return thread
}
const NUMBERS_NOTICE = '답에 쓰인 숫자는 DB 조회 결과이며, 확정은 사람이 합니다.'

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

const INSIGHTS_PROMPTS = [
  { label: '계획 대비 차이', icon: 'gap', prompt: PLANNING_PROMPTS[0] },
  { label: '미제출·검토 대기', icon: 'submissions', prompt: PLANNING_PROMPTS[1] },
  { label: '소명 근거 확인', icon: 'ledgers', prompt: '지급수수료의 주요 소명과 출처를 알려 주세요' },
] as const

interface AskProps {
  message: string
  /** 이어 물을 바로 앞 질문(API-AX-07 parent_agent_run_id). 첫 질문이면 null이고 필드를 보내지 않는다 */
  parentRunId: string | null
  onChange: (next: string) => void
  onCreated: (run: AgentRun) => void
}

function useAsk({ message, parentRunId, onChange, onCreated }: AskProps) {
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
  return { action, tooLong, canSend, send }
}

/** Agent 대화 아래쪽 입력 막대. Enter로 보내고 Shift+Enter로 줄을 바꾼다(한글 조합 중에는 보내지 않는다). */
function AskBar(props: AskProps & { inputRef?: Ref<HTMLTextAreaElement>; placeholder?: string }) {
  const { message, onChange, inputRef, placeholder } = props
  const { action, tooLong, canSend, send } = useAsk(props)
  const id = useId()
  return (
    <form className="agent-dock" aria-label="분석 질문" onSubmit={(event) => { event.preventDefault(); if (canSend) void send() }}>
      <div className="agent-dock-inner">
        <div className="agent-dock-input" data-invalid={tooLong || undefined}>
          <label className="sr-only" htmlFor={id}>질문</label>
          <textarea
            ref={inputRef}
            id={id} rows={2} value={message} aria-invalid={tooLong || undefined} aria-describedby={`${id}-hint`}
            placeholder={placeholder ?? '원장 숫자나 소명 근거를 물어보세요'}
            onChange={(event) => onChange(event.target.value)}
            onKeyDown={(event) => {
              if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing) return
              event.preventDefault()
              event.currentTarget.form?.requestSubmit()
            }}
          />
          <button type="submit" className="btn primary" aria-label="질문 보내기" disabled={!canSend}><Icon name="send" size={16} />{action.busy ? '보내는 중' : '보내기'}</button>
        </div>
        <p className="agent-dock-hint" id={`${id}-hint`}>
          {tooLong ? <span className="form-error">{MESSAGE_MAX}자까지 쓸 수 있습니다.</span> : <span>{message.length} / {MESSAGE_MAX}자</span>}
          <span>{NUMBERS_NOTICE}</span>
        </p>
        {action.error && <p className="form-error" role="alert">{action.error}</p>}
      </div>
    </form>
  )
}

function useConversation(initial: AgentRun[], userId: string) {
  const [{ runs, message, revision }, setConversation] = useState({ runs: initial, message: '', revision: 0 })
  const [evidence, setEvidence] = useState<SelectedEvidence | null>(null)
  const setMessage = (next: string) => setConversation((current) => current.revision === revision
    ? { ...current, message: next } : current)
  const select = (run: AgentRun, source: SourceNote, sources: SourceNote[]) =>
    setEvidence({ runId: run.agent_run_id, askedAt: run.agent_run_created_at, cycleId: run.collection_cycle_id ?? null, sources, source })
  const pick = (source: SourceNote) => setEvidence((current) => current && { ...current, source })
  const restart = (clearMessage = false) => {
    if (runs[0]) saveNewConversationMark(userId, runs[0].agent_run_id)
    setConversation((current) => ({ runs: [], message: clearMessage ? '' : current.message, revision: current.revision + 1 }))
    setEvidence(null)
  }
  return {
    runs, message, evidence, setMessage, setEvidence, select, pick, restart,
    selectedKey: evidence ? `${evidence.runId}:${evidence.source.label}` : null,
    add: (run: AgentRun) => setConversation((current) => current.revision === revision
      ? { ...current, runs: [run, ...current.runs] } : current),
  }
}

type ConversationState = ReturnType<typeof useConversation>

function Starter({ onPick }: { onPick: (prompt: string) => void }) {
  const { isPlanning } = useSession()
  return (
    <Empty title="아직 한 질문이 없습니다" description="질문을 보내면 Agent가 DB를 조회해 답합니다. 답의 출처를 누르면 근거가 열립니다.">
      <div className="agent-prompt-chips" role="group" aria-label="추천 질문">
        {(isPlanning ? PLANNING_PROMPTS : ORG_PROMPTS).map((prompt) => (
          <button key={prompt} type="button" className="agent-fchip" onClick={() => onPick(prompt)}>{prompt}</button>
        ))}
      </div>
    </Empty>
  )
}

function Turns({ state, runs, compact }: { state: ConversationState; runs: AgentRun[]; compact?: boolean }) {
  return (
    <section className="agent-thread" aria-label="대화 기록">
      {runs.map((run) => (
        <ChatTurn key={run.agent_run_id} initial={run} selectedKey={state.selectedKey} onSelectSource={state.select} compact={compact} />
      ))}
    </section>
  )
}

/** Agent 대화 탭: RAG Agent와 묻고 답한다. 오른쪽 조회 근거는 늘 열려 있다. */
function AgentConversation({ state }: { state: ConversationState }) {
  const { isPlanning } = useSession()
  const currentCycle = useCurrentCycle()
  const feed = useRef<HTMLDivElement>(null)
  const ordered = state.runs.toReversed()
  useEffect(() => { if (feed.current) feed.current.scrollTop = feed.current.scrollHeight }, [state.runs.length])
  const cycle = currentCycle ? `기준 회차 ${formatMonthLong(currentCycle.collection_cycle_collection_month)}` : null
  const summary = [cycle, ordered.length > 0 ? `질문 ${ordered.length}개` : null].filter(Boolean).join(' · ')
  return (
    <div className="agent-chat-grid">
      <section className="agent-conversation" aria-label="Agent 대화">
        <header className="agent-conversation-head">
          <div><h2>{ordered.length > 0 ? '분석 대화' : '새 대화'}</h2>{summary && <p>{summary}</p>}</div>
          <button type="button" className="btn" onClick={() => state.restart()} disabled={state.runs.length === 0}>새 대화</button>
        </header>
        <div className="agent-feed" ref={feed} tabIndex={0} aria-label="대화 내역">
          {ordered.length === 0 ? <Starter onPick={state.setMessage} /> : <Turns state={state} runs={ordered} />}
        </div>
        <AskBar message={state.message} parentRunId={state.runs[0]?.agent_run_id ?? null} onChange={state.setMessage} onCreated={state.add} />
      </section>
      <EvidencePanel evidence={state.evidence} isPlanning={isPlanning} onPick={state.pick} />
    </div>
  )
}

function InsightsHead({ cycle, onRestart, disabled }: { cycle: ReturnType<typeof useCurrentCycle>; onRestart: () => void; disabled: boolean }) {
  return (
    <header className="insights-chat-head">
      <div className="insights-chat-context">
        <h2>분석 대화</h2>
        {cycle && <span>기준 회차 <strong>{formatMonthLong(cycle.collection_cycle_collection_month)}</strong></span>}
      </div>
      <button type="button" className="btn" onClick={onRestart} disabled={disabled}>새 대화</button>
    </header>
  )
}

function InsightsIntro() {
  return (
    <div className="insights-chat-intro">
      <span className="insights-chat-mark"><Icon name="insights" size={25} /></span>
      <h3>무엇을 확인할까요?</h3>
      <p>계획과 실적의 차이부터 조직별 변동과 소명 근거까지 물어보세요.</p>
    </div>
  )
}

function InsightsPrompts({ onPick }: { onPick: (prompt: string) => void }) {
  return (
    <div className="insights-chat-prompts" role="group" aria-label="추천 질문">
      {INSIGHTS_PROMPTS.map(({ label, icon, prompt }) => (
        <button key={label} type="button" className="btn" onClick={() => onPick(prompt)}>
          <Icon name={icon} size={16} />{label}
        </button>
      ))}
    </div>
  )
}

function InsightsConversation({ state }: { state: ConversationState }) {
  const { isPlanning } = useSession()
  const currentCycle = useCurrentCycle()
  const feed = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLTextAreaElement>(null)
  const ordered = state.runs.toReversed()
  const started = ordered.length > 0
  useEffect(() => { if (feed.current) feed.current.scrollTop = feed.current.scrollHeight }, [state.runs.length])
  const restart = () => {
    state.restart(true)
    input.current?.focus()
  }
  const closeEvidence = () => {
    const selected = feed.current?.querySelector<HTMLButtonElement>('.agent-cite-btn[aria-pressed="true"], .insights-chat-sources [aria-expanded="true"]')
    selected?.focus({ preventScroll: true })
    state.setEvidence(null)
  }
  return (
    <div className="insights-chat">
      <InsightsHead cycle={currentCycle} onRestart={restart} disabled={!started && state.message === ''} />
      <div className="insights-chat-surface" data-evidence={state.evidence != null || undefined}
        onKeyDown={(event) => { if (event.key === 'Escape' && state.evidence) closeEvidence() }}>
        <div className="insights-chat-column" data-started={started || undefined}>
          {started ? (
            <div className="insights-chat-feed" ref={feed} tabIndex={0} aria-label="대화 내역">
              <Turns state={state} runs={ordered} compact />
            </div>
          ) : (
            <InsightsIntro />
          )}
          <AskBar inputRef={input} message={state.message} parentRunId={state.runs[0]?.agent_run_id ?? null}
            placeholder={started ? '이어서 물어보세요' : '원장 숫자나 소명 근거를 물어보세요'}
            onChange={state.setMessage} onCreated={state.add} />
          {!started && <InsightsPrompts onPick={(prompt) => { state.setMessage(prompt); input.current?.focus() }} />}
        </div>
        {state.evidence && <EvidencePanel evidence={state.evidence} isPlanning={isPlanning} onPick={state.pick} onClose={closeEvidence} compact />}
      </div>
      <Link className="insights-chat-agent-link" to="/agent?view=chat">Agent 분석 대화로 열기 <Icon name="chevron-right" size={14} /></Link>
    </div>
  )
}

function Conversation({ initial, userId }: { initial: AgentRun[]; userId: string }) {
  const state = useConversation(initial, userId)
  const inInsights = useLocation().pathname.startsWith('/insights')
  return inInsights ? <InsightsConversation state={state} /> : <AgentConversation state={state} />
}

/** UI-16 분석 대화(FR-M6-01·04·08·13). 질문은 ASK 실행(API-AX-07)으로 보내고 답은 같은 실행을 읽어 보인다. 열람 범위는 서버가 정한다. */
export function ChatPanel() {
  const userId = useSession().identity.user.app_user_id
  const history = useAsync(() => api.agentRuns(), [])
  return (
    <Async state={history}>
      {(runs) => <Conversation userId={userId} initial={latestConversation(runs, readNewConversationMark(userId))} />}
    </Async>
  )
}
