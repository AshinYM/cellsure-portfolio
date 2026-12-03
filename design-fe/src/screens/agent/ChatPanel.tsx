import { useEffect, useId, useRef, useState } from 'react'
import { Link, useLocation } from 'react-router'
import type { AgentRun } from '../../api/agent'
import { api } from '../../api/endpoints'
import { useAsync } from '../../app/hooks'
import { useCurrentCycle, useSession } from '../../app/session'
import { Icon } from '../../components/Icon'
import { Async, Empty, Field, useAction } from '../../components/ui'
import type { SourceNote } from '../../domain/footnotes'
import { formatMonthLong } from '../../domain/format'
import { ChatTurn, EvidencePanel, type SelectedEvidence } from './chatParts'
import { MESSAGE_MAX } from './RunComposer'
import { reportMeta } from './report'

/** 기록으로 보이는 최근 질문 수. 더 오래된 질문은 목록 API(API-AX-08)에 있지만 이 화면은 최근 것만 보인다. */
const HISTORY_LIMIT = 30
const NUMBERS_NOTICE = '답에 쓰인 숫자는 DB 조회 결과이며, 확정은 사람이 합니다.'
const NUMBERS_NOTICE_FULL = `${NUMBERS_NOTICE} 이 화면은 숫자를 고치거나 계산하지 않습니다.`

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

/** 인사이트 분석 대화의 질문 칸(위쪽 배치). */
function AskForm(props: AskProps) {
  const { message, onChange } = props
  const { action, tooLong, canSend, send } = useAsk(props)
  return (
    <form className="agent-composer" aria-label="분석 질문" onSubmit={(event) => { event.preventDefault(); if (canSend) void send() }}>
      <Field label="질문" hint={`${message.length} / ${MESSAGE_MAX}자`} error={tooLong ? `${MESSAGE_MAX}자까지 쓸 수 있습니다.` : null}>
        {(field) => <textarea {...field} rows={3} value={message} onChange={(event) => onChange(event.target.value)} placeholder="예: 이번 회차에서 계획 대비 갭이 가장 큰 계정과 소명 요약을 알려 주세요" />}
      </Field>
      {action.error && <p className="form-error" role="alert">{action.error}</p>}
      <div className="row-actions"><button type="submit" className="btn primary" disabled={!canSend}>{action.busy ? '보내는 중' : '질문 보내기'}</button></div>
    </form>
  )
}

/** Agent 대화 아래쪽 입력 막대. Enter로 보내고 Shift+Enter로 줄을 바꾼다(한글 조합 중에는 보내지 않는다). */
function AskBar(props: AskProps) {
  const { message, onChange } = props
  const { action, tooLong, canSend, send } = useAsk(props)
  const id = useId()
  return (
    <form className="agent-dock" aria-label="분석 질문" onSubmit={(event) => { event.preventDefault(); if (canSend) void send() }}>
      <div className="agent-dock-inner">
        <div className="agent-dock-input" data-invalid={tooLong || undefined}>
          <label className="sr-only" htmlFor={id}>질문</label>
          <textarea
            id={id} rows={2} value={message} aria-invalid={tooLong || undefined} aria-describedby={`${id}-hint`}
            placeholder="원장 숫자나 소명 근거를 물어보세요"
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

function useConversation(initial: AgentRun[]) {
  const [runs, setRuns] = useState(initial)
  const [message, setMessage] = useState('')
  const [evidence, setEvidence] = useState<SelectedEvidence | null>(null)
  const select = (run: AgentRun, source: SourceNote, sources: SourceNote[]) =>
    setEvidence({ runId: run.agent_run_id, askedAt: run.agent_run_created_at, cycleId: run.collection_cycle_id ?? null, sources, source })
  const pick = (source: SourceNote) => setEvidence((current) => current && { ...current, source })
  const restart = () => { setRuns([]); setEvidence(null) }
  return {
    runs, message, evidence, setMessage, setEvidence, select, pick, restart,
    selectedKey: evidence ? `${evidence.runId}:${evidence.source.label}` : null,
    add: (run: AgentRun) => setRuns((previous) => [run, ...previous]),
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

function Turns({ state, runs }: { state: ConversationState; runs: AgentRun[] }) {
  return (
    <section className="agent-thread" aria-label="대화 기록">
      {runs.map((run) => (
        <ChatTurn key={run.agent_run_id} initial={run} selectedKey={state.selectedKey} onSelectSource={state.select} />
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
          <button type="button" className="btn" onClick={state.restart} disabled={state.runs.length === 0}>새 대화</button>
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

/** 인사이트 분석 대화(위에 질문 칸, 최근 질문부터). 근거는 출처를 누를 때만 연다. */
function InsightsConversation({ state }: { state: ConversationState }) {
  const { isPlanning } = useSession()
  const currentCycle = useCurrentCycle()
  return (
    <div className="agent-chat-wrap">
      <div className="agent-grounding">
        <span><b>분석 대화</b> · {NUMBERS_NOTICE_FULL} <Link to="/agent?view=chat">Agent 분석 대화로 열기 →</Link></span>
        {currentCycle && <span className="agent-grounding-cycle">기준 회차: {formatMonthLong(currentCycle.collection_cycle_collection_month)}</span>}
      </div>
      <div className={state.evidence ? 'agent-rag-grid has-drawer' : 'agent-rag-grid'}>
        <div className="agent-chat">
          <AskForm message={state.message} parentRunId={state.runs[0]?.agent_run_id ?? null} onChange={state.setMessage} onCreated={state.add} />
          <div className="agent-chat-feed">
            {state.runs.length === 0 ? <Starter onPick={state.setMessage} /> : <Turns state={state} runs={state.runs} />}
          </div>
        </div>
        {state.evidence && <EvidencePanel evidence={state.evidence} isPlanning={isPlanning} onPick={state.pick} onClose={() => state.setEvidence(null)} />}
      </div>
    </div>
  )
}

function Conversation({ initial }: { initial: AgentRun[] }) {
  const state = useConversation(initial)
  const inInsights = useLocation().pathname.startsWith('/insights')
  return inInsights ? <InsightsConversation state={state} /> : <AgentConversation state={state} />
}

/** UI-16 분석 대화(FR-M6-01·04·08·13). 질문은 ASK 실행(API-AX-07)으로 보내고 답은 같은 실행을 읽어 보인다. 열람 범위는 서버가 정한다. */
export function ChatPanel() {
  const history = useAsync(() => api.agentRuns(), [])
  return (
    <Async state={history}>
      {(runs) => <Conversation initial={runs.filter((run) => run.agent_run_kind === 'ASK' && !reportMeta(run)).toSorted((a, b) => b.agent_run_created_at.localeCompare(a.agent_run_created_at)).slice(0, HISTORY_LIMIT)} />}
    </Async>
  )
}
