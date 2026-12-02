import { Link } from 'react-router'
import { PROPOSAL_KIND_LABEL, PROPOSAL_STATUS_VIEW, proposalContent, proposalDecisionLabel, type AgentProposal } from '../../api/agent'
import { api } from '../../api/endpoints'
import type { AgentThreadDetail } from '../../api/schema'
import { useAsync } from '../../app/hooks'
import { useSession } from '../../app/session'
import { Async } from '../../components/ui'
import { formatDateTime } from '../../domain/format'
import {
  agentName, agentRoleOf, auditRows, deciderRole, messageKindLabel, splitBlankTokens, stageDecision, stagesOf,
  summarize, threadTitle, THREAD_KIND_LABEL, timelineEntries, type StageView, type ThreadRef, type TimelineEntry,
} from './pingpongModel'

const NO_RECORD = '기록 없음'
const BEFORE_DECISION = '확인 전'
const TIMELINE_SUMMARY_MAX = 240
const AUDIT_TEXT_MAX = 80
const AVATAR_TEXT = { dept: '부', plan: '기', agent: 'A' } as const

function StageItem({ stage, index, nameOf }: { stage: StageView; index: number; nameOf: (proposal: AgentProposal) => string }) {
  const { proposal } = stage
  const decided = proposal !== null && proposal.agent_proposal_status !== 'PENDING'
  const decision = proposal ? stageDecision(proposal) : null
  const name = proposal ? nameOf(proposal) : ''
  const who = !decided ? BEFORE_DECISION : proposal.decided_by_app_user_id ? [deciderRole(proposal), name].filter(Boolean).join(' · ') : NO_RECORD
  const at = !decided ? BEFORE_DECISION : proposal.agent_proposal_decided_at ? formatDateTime(proposal.agent_proposal_decided_at) : NO_RECORD
  const state = !proposal ? 'empty' : proposal.agent_proposal_status === 'PENDING' ? 'now' : 'done'
  return (
    <li className="pp-stage" aria-label={stage.label} data-state={state} data-empty={proposal ? undefined : 'true'}>
      <div className="pp-stage-head">
        <span className="pp-step" aria-hidden="true">{index + 1}</span>
        <b>{stage.label}</b>
      </div>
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

function HighlightedText({ text }: { text: string }) {
  return (
    <>
      {splitBlankTokens(text).map((token, index) => (
        token.kind === 'blank'
          ? <mark key={index} className="agent-blank">{token.text}</mark>
          : <span key={index}>{token.text}</span>
      ))}
    </>
  )
}

function PendingProposalCard({ proposal }: { proposal: AgentProposal }) {
  const decision = proposalDecisionLabel(proposal)
  const body = summarize(proposalContent(proposal), 200)
  const blankCount = splitBlankTokens(proposalContent(proposal)).filter((t) => t.kind === 'blank').length
  return (
    <div className="pp-hitl-card" role="region" aria-label="확인 필요한 제안">
      <div className="pp-hitl-head">
        <b>확인 필요 · {proposal.agent_proposal_summary}</b>
        <span className="status" data-tone="pending">{PROPOSAL_KIND_LABEL[proposal.agent_proposal_kind]}{decision ? ` · ${decision}` : ''}</span>
      </div>
      {body && (
        <p className="pp-hitl-preview">
          <HighlightedText text={body} />
        </p>
      )}
      <div className="row-actions">
        <Link className="btn primary" to={`/agent?proposal=${encodeURIComponent(proposal.agent_proposal_id)}`}>
          {blankCount > 0 ? `수정 후 확정하기 (빈칸 ${blankCount}개)` : '제안 확인·확정하기'} →
        </Link>
      </div>
    </div>
  )
}

function Timeline({ entries }: { entries: readonly TimelineEntry[] }) {
  if (entries.length === 0) {
    return (
      <div className="agent-empty-inline">
        <b>아직 협업 기록이 없습니다</b>
        <p className="muted">Agent가 제안이나 메시지를 남기면 제안·확정·반려·응답 흐름이 시간순으로 보입니다.</p>
      </div>
    )
  }
  return (
    <ol className="pp-timeline" aria-label="Agent 간 메시지">
      {entries.map((entry) => {
        if (entry.kind === 'milestone') {
          return (
            <li key={entry.key} className="pp-milestone" data-tone={entry.tone}>
              <span>{entry.text}</span>
              <time dateTime={entry.at}>{formatDateTime(entry.at)}</time>
            </li>
          )
        }
        const { message } = entry
        const text = message.agent_message_text
        const role = agentRoleOf(message.agent_message_from_agent)
        return (
          <li key={entry.key} className="pp-msg" data-speaker={role}>
            <span className={`pp-av pp-av-${role}`} aria-hidden="true">{AVATAR_TEXT[role]}</span>
            <div className="pp-bubble">
              <div className="pp-route">
                <b>{agentName(message.agent_message_from_agent)}</b>
                <span className="muted">→ {agentName(message.agent_message_to_agent)}</span>
                <span className="pp-kind-tag" title={message.agent_message_kind}>{messageKindLabel(message.agent_message_kind)}</span>
                <time dateTime={message.agent_message_created_at}>{formatDateTime(message.agent_message_created_at)}</time>
              </div>
              <p><HighlightedText text={summarize(text, TIMELINE_SUMMARY_MAX)} /></p>
              {text.length > TIMELINE_SUMMARY_MAX && (
                <details><summary>전체 보기</summary><p className="agent-content"><HighlightedText text={text} /></p></details>
              )}
            </div>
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
  return (
    <details className="pp-audit-details">
      <summary>감사 기록 펼치기 ({rows.length}건 · 타임스탬프 원장)</summary>
      {rows.length === 0 ? (
        <div className="agent-empty-inline pp-audit-empty">
          <b>남은 기록이 없습니다</b>
          <p className="muted">메시지나 확정 이벤트가 생기면 시간순으로 쌓입니다.</p>
        </div>
      ) : (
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
      )}
    </details>
  )
}

function DetailBody({ detail }: { detail: AgentThreadDetail }) {
  const { userName } = useSession()
  // 이름을 알 수 없으면(조직 담당자는 사용자 목록을 못 본다) 역할만 적는다.
  const nameOf = (proposal: AgentProposal) => { const name = userName(proposal.decided_by_app_user_id); return name === '—' ? '' : name }
  const entries = timelineEntries(detail, nameOf)
  const pendingProposals = detail.proposals.filter((proposal) => proposal.agent_proposal_status === 'PENDING')
  const pendingRoles = [...new Set(pendingProposals.map(deciderRole))]
  const versionLink = detail.thread.thread_kind === 'VERSION' && detail.thread.document_version_id
    ? `/versions/${encodeURIComponent(detail.thread.document_version_id)}/gaps`
    : null
  return (
    <>
      <header className="pp-detail-head">
        <div>
          <h3>{threadTitle(detail.thread)}</h3>
          <span className="muted">{THREAD_KIND_LABEL[detail.thread.thread_kind]} 협업 대화방{pendingRoles.length > 0 && ` · ${pendingRoles.join(', ')} 확인 대기`}</span>
        </div>
        {versionLink && <Link className="btn" to={versionLink}>버전 작업공간 열기 →</Link>}
      </header>
      <section aria-labelledby="pp-timeline-title">
        <h4 id="pp-timeline-title">협업 타임라인</h4>
        <Timeline entries={entries} />
        {pendingProposals.map((proposal) => <PendingProposalCard key={proposal.agent_proposal_id} proposal={proposal} />)}
      </section>
      <section aria-labelledby="pp-stages-title">
        <h4 id="pp-stages-title">사람 확인 4단계</h4>
        <ol className="pp-stages" aria-label="사람 확인 4단계">
          {stagesOf(detail.proposals).map((stage, index) => <StageItem key={stage.key} stage={stage} index={index} nameOf={nameOf} />)}
        </ol>
        <p className="muted">내가 확정할 수 있는 제안만 보입니다. 보이지 않는 단계는 기록 없음으로 표시됩니다.</p>
        <Proposals proposals={detail.proposals} />
      </section>
      <section aria-labelledby="pp-audit-title">
        <h4 id="pp-audit-title" className="sr-only">감사 기록</h4>
        <AuditTable detail={detail} nameOf={nameOf} />
      </section>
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
