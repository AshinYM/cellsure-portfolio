import { Link } from 'react-router'
import { PROPOSAL_KIND_LABEL, PROPOSAL_STATUS_VIEW, type AgentProposal } from '../../api/agent'
import { api } from '../../api/endpoints'
import type { AgentMessage, AgentThreadDetail } from '../../api/schema'
import { useAsync } from '../../app/hooks'
import { useSession } from '../../app/session'
import { Async, Empty } from '../../components/ui'
import { formatDateTime } from '../../domain/format'
import { agentName, auditRows, deciderRole, stageDecision, stagesOf, summarize, threadTitle, THREAD_KIND_LABEL, type StageView, type ThreadRef } from './pingpongModel'

const NO_RECORD = '기록 없음'
const BEFORE_DECISION = '확인 전'
const TIMELINE_SUMMARY_MAX = 120
const AUDIT_TEXT_MAX = 80

function StageItem({ stage, index, nameOf }: { stage: StageView; index: number; nameOf: (proposal: AgentProposal) => string }) {
  const { proposal } = stage
  const decided = proposal !== null && proposal.agent_proposal_status !== 'PENDING'
  const decision = proposal ? stageDecision(proposal) : null
  const name = proposal ? nameOf(proposal) : ''
  const who = !decided ? BEFORE_DECISION : proposal.decided_by_app_user_id ? [deciderRole(proposal), name].filter(Boolean).join(' · ') : NO_RECORD
  const at = !decided ? BEFORE_DECISION : proposal.agent_proposal_decided_at ? formatDateTime(proposal.agent_proposal_decided_at) : NO_RECORD
  return (
    <li className="pp-stage" aria-label={stage.label} data-empty={proposal ? undefined : 'true'}>
      <span className="pp-step" aria-hidden="true">{index + 1}</span>
      <b>{stage.label}</b>
      {decision ? <span className="status" data-tone={decision.tone}>{decision.label}</span> : <span className="muted">{NO_RECORD}</span>}
      {proposal && (
        <dl>
          <dt>확정자</dt><dd>{who}</dd>
          <dt>시각</dt><dd>{at}</dd>
        </dl>
      )}
      {stage.count > 1 && <span className="muted">{stage.count}건 중 최근</span>}
    </li>
  )
}

function Timeline({ messages }: { messages: readonly AgentMessage[] }) {
  if (messages.length === 0) return <Empty title="Agent 사이 메시지가 없습니다">Agent가 메시지를 남기면 시간순으로 보입니다.</Empty>
  return (
    <ol className="pp-timeline" aria-label="Agent 간 메시지">
      {messages.map((message) => {
        const text = message.agent_message_text
        return (
          <li key={message.agent_message_id}>
            <div className="pp-route">
              <b>{agentName(message.agent_message_from_agent)}</b> → <b>{agentName(message.agent_message_to_agent)}</b>
              <span className="muted">{message.agent_message_kind}</span>
              <time dateTime={message.agent_message_created_at}>{formatDateTime(message.agent_message_created_at)}</time>
            </div>
            <p>{summarize(text, TIMELINE_SUMMARY_MAX)}</p>
            {text.length > TIMELINE_SUMMARY_MAX && <details><summary>전체 보기</summary><p>{text}</p></details>}
          </li>
        )
      })}
    </ol>
  )
}

function Proposals({ proposals }: { proposals: readonly AgentProposal[] }) {
  if (proposals.length === 0) return <p className="muted">이 대화방에 묶인 제안이 없습니다.</p>
  return (
    <ul className="pp-proposals" aria-label="묶인 제안">
      {proposals.map((proposal) => {
        const status = PROPOSAL_STATUS_VIEW[proposal.agent_proposal_status]
        return (
          <li key={proposal.agent_proposal_id}>
            <Link to={`/agent?proposal=${encodeURIComponent(proposal.agent_proposal_id)}`}>{proposal.agent_proposal_summary}</Link>
            <span className="muted">{PROPOSAL_KIND_LABEL[proposal.agent_proposal_kind]}</span>
            <span className="status" data-tone={status.tone}>{status.label}</span>
          </li>
        )
      })}
    </ul>
  )
}

function AuditTable({ detail, nameOf }: { detail: AgentThreadDetail; nameOf: (proposal: AgentProposal) => string }) {
  const rows = auditRows(detail, nameOf)
  if (rows.length === 0) return <Empty title="남은 기록이 없습니다">메시지나 확정 이벤트가 생기면 시간순으로 쌓입니다.</Empty>
  return (
    <div className="table-wrap">
      <table className="data" aria-label="감사 기록">
        <thead><tr><th scope="col">시각</th><th scope="col">누가</th><th scope="col">무엇을</th><th scope="col">내용</th></tr></thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.key}>
              <td><time dateTime={row.at}>{formatDateTime(row.at)}</time></td>
              <td>{row.actor}</td>
              <td>{row.action}</td>
              <td>{summarize(row.text, AUDIT_TEXT_MAX)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function DetailBody({ detail }: { detail: AgentThreadDetail }) {
  const { userName } = useSession()
  // 이름을 알 수 없으면(조직 담당자는 사용자 목록을 못 본다) 역할만 적는다.
  const nameOf = (proposal: AgentProposal) => { const name = userName(proposal.decided_by_app_user_id); return name === '—' ? '' : name }
  const messages = detail.messages.toSorted((a, b) => Date.parse(a.agent_message_created_at) - Date.parse(b.agent_message_created_at))
  return (
    <>
      <header>
        <h3>{threadTitle(detail.thread)}</h3>
        <span className="muted">{THREAD_KIND_LABEL[detail.thread.thread_kind]} 대화방</span>
      </header>
      <section aria-labelledby="pp-stages-title">
        <h4 id="pp-stages-title">사람 확인 4단계</h4>
        <ol className="pp-stages" aria-label="사람 확인 4단계">
          {stagesOf(detail.proposals).map((stage, index) => <StageItem key={stage.key} stage={stage} index={index} nameOf={nameOf} />)}
        </ol>
        <p className="muted">내가 확정할 수 있는 제안만 보입니다. 보이지 않는 단계는 기록 없음으로 표시됩니다.</p>
        <Proposals proposals={detail.proposals} />
      </section>
      <section aria-labelledby="pp-timeline-title"><h4 id="pp-timeline-title">Agent 간 메시지</h4><Timeline messages={messages} /></section>
      <section aria-labelledby="pp-audit-title"><h4 id="pp-audit-title">감사 기록</h4><AuditTable detail={detail} nameOf={nameOf} /></section>
    </>
  )
}

export function ThreadDetail({ target }: { target: ThreadRef }) {
  const state = useAsync(() => api.agentThread(target.kind, target.id), [target.kind, target.id])
  return (
    <section className="agent-detail" aria-label="대화방 상세">
      <Async state={state}>{(detail) => <DetailBody detail={detail} />}</Async>
    </section>
  )
}
