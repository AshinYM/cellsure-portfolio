import { Fragment, useState } from 'react'
import { isRunDone, type AgentRun } from '../../api/agent'
import { api } from '../../api/endpoints'
import { useAsync } from '../../app/hooks'
import { Async, Empty, Field, useAction } from '../../components/ui'
import { bodySegments, splitFootnotes } from '../../domain/footnotes'
import { formatDateTime } from '../../domain/format'
import { MESSAGE_MAX } from './RunComposer'
import { RUN_POLL_MS, useRunPolling } from './RunCard'

/** 기록으로 보이는 최근 질문 수. 더 오래된 질문은 목록 API(API-AX-08)에 있지만 이 화면은 최근 것만 보인다. */
const HISTORY_LIMIT = 30
const NUMBERS_NOTICE = '답에 쓰인 숫자는 DB 조회 결과이며, 확정은 사람이 합니다. 이 화면은 숫자를 고치거나 계산하지 않습니다.'
const EMPTY_REPLY = '답변이 비어 있습니다.'
const FAILED_REPLY = 'Agent가 질문에 답하지 못했습니다. 잠시 뒤 다시 질문해 주세요.'

function ReplyBody({ text }: { text: string }) {
  const { body, sources } = splitFootnotes(text)
  return (
    <>
      <p className="agent-chat-text">
        {bodySegments(body, sources).map((segment, index) => (
          <Fragment key={index}>{'cite' in segment ? <sup className="agent-cite">{segment.cite}</sup> : segment.text}</Fragment>
        ))}
      </p>
      {sources.length > 0 && (
        <section className="agent-sources" aria-label="출처">
          <h4>출처</h4>
          <ul>
            {sources.map((source) => (
              <li key={source.label}><span className="agent-cite-label">{source.label}</span><span>{source.text}</span></li>
            ))}
          </ul>
        </section>
      )}
    </>
  )
}

function Reply({ run, pollError }: { run: AgentRun; pollError: string | null }) {
  if (!isRunDone(run.agent_run_status)) {
    return (
      <>
        <p className="muted" role="status">답을 만드는 중입니다. {RUN_POLL_MS / 1000}초마다 확인합니다.</p>
        {pollError && <p className="form-error" role="alert">상태를 읽지 못했습니다. 다시 시도합니다. {pollError}</p>}
      </>
    )
  }
  if (run.agent_run_status === 'FAILED') return <p className="form-error" role="alert">{run.agent_run_error_message || FAILED_REPLY}</p>
  return <ReplyBody text={run.agent_run_reply_text || EMPTY_REPLY} />
}

/** 질문 말풍선과 답 말풍선 한 쌍. 끝나지 않은 질문은 이어서 상태를 읽는다. */
function ChatTurn({ initial }: { initial: AgentRun }) {
  const { run, pollError } = useRunPolling(initial)
  return (
    <article className="agent-chat-turn" aria-label="질문과 답">
      <div className="agent-bubble agent-bubble-ask">
        <header><span className="agent-bubble-who">나</span><time className="muted" dateTime={run.agent_run_created_at}>{formatDateTime(run.agent_run_created_at)}</time></header>
        <p className="agent-chat-text">{run.agent_run_message}</p>
      </div>
      <div className="agent-bubble agent-bubble-reply">
        <header><span className="agent-bubble-who">Agent</span></header>
        <Reply run={run} pollError={pollError} />
      </div>
    </article>
  )
}

function AskForm({ onCreated }: { onCreated: (run: AgentRun) => void }) {
  const action = useAction()
  const [message, setMessage] = useState('')
  const tooLong = message.length > MESSAGE_MAX
  const canSend = message.trim() !== '' && !tooLong && !action.busy
  const send = () => action.run(async () => {
    const run = await api.createAgentRun({ agent_run_kind: 'ASK', message })
    setMessage('')
    onCreated(run)
  })
  return (
    <form className="agent-composer" aria-label="분석 질문" onSubmit={(event) => { event.preventDefault(); if (canSend) void send() }}>
      <Field label="질문" hint={`${message.length} / ${MESSAGE_MAX}자`} error={tooLong ? `${MESSAGE_MAX}자까지 쓸 수 있습니다.` : null}>
        {(props) => <textarea {...props} rows={3} value={message} onChange={(event) => setMessage(event.target.value)} placeholder="예: ORG-A의 4월 지급수수료 계획 대비 갭은?" />}
      </Field>
      {action.error && <p className="form-error" role="alert">{action.error}</p>}
      <div className="row-actions"><button type="submit" className="btn primary" disabled={!canSend}>{action.busy ? '보내는 중' : '질문 보내기'}</button></div>
    </form>
  )
}

function Conversation({ initial }: { initial: AgentRun[] }) {
  const [runs, setRuns] = useState(initial)
  return (
    <div className="agent-chat">
      <p className="muted agent-chat-notice">{NUMBERS_NOTICE}</p>
      <AskForm onCreated={(run) => setRuns((previous) => [run, ...previous])} />
      {runs.length === 0
        ? <Empty title="아직 한 질문이 없습니다">위에 질문을 쓰면 Agent가 DB를 조회해 답합니다. 답의 숫자 출처는 답 아래에 나옵니다.</Empty>
        : <section className="agent-thread" aria-label="대화 기록">{runs.map((run) => <ChatTurn key={run.agent_run_id} initial={run} />)}</section>}
    </div>
  )
}

/** UI-16 분석 대화(FR-M6-01·04·08·13). 질문은 ASK 실행(API-AX-07)으로 보내고 답은 같은 실행을 읽어 보인다. 열람 범위는 서버가 정한다. */
export function ChatPanel() {
  const history = useAsync(() => api.agentRuns(), [])
  return (
    <Async state={history}>
      {(runs) => <Conversation initial={runs.filter((run) => run.agent_run_kind === 'ASK').toSorted((a, b) => b.agent_run_created_at.localeCompare(a.agent_run_created_at)).slice(0, HISTORY_LIMIT)} />}
    </Async>
  )
}
