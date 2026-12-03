import { useState } from 'react'
import {
  decisionMessage, PROPOSAL_KIND_LABEL, PROPOSAL_STATUS_VIEW, proposalBasis, proposalContent, proposalDecisionLabel, proposalOriginal, proposalResultLines,
  type AgentProposal, type ProposalKind,
} from '../../api/agent'
import { api } from '../../api/endpoints'
import { useAsync } from '../../app/hooks'
import { useSession } from '../../app/session'
import { Async, Banner, Dialog, Field, useAction, useToast } from '../../components/ui'
import { formatDateTime } from '../../domain/format'

const CONTENT_LABEL: Record<ProposalKind, string> = { SUBMIT_REASON: '소명 본문', REVIEW_DECISION: '검토 의견', AGGREGATE_DECISION: '집계 결정 사유' }

/** 확정하면 무슨 일이 일어나는지. 되돌리기 어려운 일(승인·회차 마감)은 확인 상자에서 먼저 알린다. */
function consequence(proposal: AgentProposal): string {
  if (proposal.agent_proposal_kind === 'SUBMIT_REASON') return '소명을 저장하고 경영기획에 검토를 요청합니다. 확정하는 사람의 이름으로 기록됩니다.'
  if (proposal.agent_proposal_kind === 'REVIEW_DECISION') return `이 버전을 ${proposalDecisionLabel(proposal) ?? '처리'}합니다. 올린 사람은 자기 제출을 승인·반려할 수 없습니다.`
  return proposal.agent_proposal_payload.decision === 'CONFIRM'
    ? '회차를 실제로 마감합니다. 마감하면 업로드·소명·승인·조정이 막히고, 경영기획이 다시 열어야 풀립니다.'
    : '보류 결정만 기록합니다. 회차는 열려 있습니다.'
}

interface BodyProps {
  proposal: AgentProposal
  onSettled: () => void
  onStale: (text: string) => void
}

function ProposalBody({ proposal, onSettled, onStale }: BodyProps) {
  const { userName } = useSession()
  const toast = useToast()
  const action = useAction()
  const [draft, setDraft] = useState(proposalContent(proposal))
  const [dialog, setDialog] = useState<'confirm' | 'discard' | null>(null)
  const pending = proposal.agent_proposal_status === 'PENDING'
  const original = proposalOriginal(proposal)
  const edited = draft !== original
  const basis = proposalBasis(proposal)
  const decision = proposalDecisionLabel(proposal)
  const status = PROPOSAL_STATUS_VIEW[proposal.agent_proposal_status]
  const resultLines = proposalResultLines(proposal)
  const contentLabel = CONTENT_LABEL[proposal.agent_proposal_kind]

  const decide = (kind: 'confirm' | 'discard') => action.run(async () => {
    const rowVersion = { agent_proposal_row_version: proposal.agent_proposal_row_version }
    try {
      const done = kind === 'confirm'
        ? await api.confirmAgentProposal(proposal.agent_proposal_id, { ...rowVersion, ...(edited ? { final_content: draft } : {}) })
        : await api.discardAgentProposal(proposal.agent_proposal_id, rowVersion)
      setDialog(null)
      toast(kind === 'discard' ? '제안을 버렸습니다.' : done.agent_proposal_status === 'FAILED' ? '확정을 실행하지 못했습니다. 이유를 확인하세요.' : '제안을 확정했습니다.')
      onSettled()
    } catch (error) {
      const message = decisionMessage(error)
      setDialog(null)
      if (message.stale) onStale(message.text)
      throw new Error(message.text)
    }
  })

  return (
    <article className="agent-detail" aria-labelledby={`proposal-${proposal.agent_proposal_id}`}>
      <header>
        <h3 id={`proposal-${proposal.agent_proposal_id}`}>{proposal.agent_proposal_summary}</h3>
        <p className="muted">
          {PROPOSAL_KIND_LABEL[proposal.agent_proposal_kind]} · <span className="status" data-tone={status.tone}>{status.label}</span>
          {decision && <> · 권하는 결정 <b>{decision}</b></>}
        </p>
        <p className="muted">제안 {proposal.agent_proposal_proposed_by} · 받은 시각 {formatDateTime(proposal.agent_proposal_created_at)}</p>
      </header>

      {basis.length > 0 && (
        <section aria-label="제안 근거">
          <h4>근거</h4>
          <dl className="agent-basis">{basis.map((line, index) => <div key={index}><dt>{line.label}</dt><dd>{line.text}</dd></div>)}</dl>
        </section>
      )}

      {pending ? (
        <Field label={contentLabel} hint="고치면 고친 본문으로 확정되고, 원안은 기록에 남습니다.">
          {(props) => <textarea {...props} rows={7} value={draft} onChange={(event) => setDraft(event.target.value)} />}
        </Field>
      ) : (
        <section aria-label={contentLabel}>
          <h4>{contentLabel}</h4>
          <p className="agent-content">{proposalContent(proposal) || '—'}</p>
          {proposal.agent_proposal_final_payload && original !== proposalContent(proposal) && (
            <details><summary>에이전트 원안 보기</summary><p className="agent-content">{original}</p></details>
          )}
        </section>
      )}

      {resultLines.length > 0 && (
        <div className={proposal.agent_proposal_status === 'FAILED' ? 'banner' : 'banner info'} role={proposal.agent_proposal_status === 'FAILED' ? 'alert' : 'status'}>
          <span>{resultLines.map((line) => <span key={line} className="agent-line">{line}</span>)}</span>
        </div>
      )}
      {!pending && proposal.agent_proposal_decided_at && (
        <p className="muted">처리 {userName(proposal.decided_by_app_user_id)} · {formatDateTime(proposal.agent_proposal_decided_at)}</p>
      )}

      {action.error && <p className="form-error" role="alert">{action.error}</p>}
      {pending && (
        <div className="row-actions">
          <button type="button" className="btn primary" disabled={action.busy || draft.trim() === ''} onClick={() => { action.clear(); setDialog('confirm') }}>확정</button>
          <button type="button" className="btn" disabled={action.busy} onClick={() => { action.clear(); setDialog('discard') }}>버리기</button>
        </div>
      )}

      {dialog === 'confirm' && (
        <Dialog title="이 제안을 확정할까요?" onClose={() => setDialog(null)} actions={<button type="button" className="btn primary" disabled={action.busy} onClick={() => void decide('confirm')}>확정</button>}>
          <p>{consequence(proposal)}</p>
          {edited && <p className="muted">고친 본문으로 확정합니다.</p>}
        </Dialog>
      )}
      {dialog === 'discard' && (
        <Dialog title="이 제안을 버릴까요?" onClose={() => setDialog(null)} actions={<button type="button" className="btn danger" disabled={action.busy} onClick={() => void decide('discard')}>버리기</button>}>
          <p>버린 제안은 되살릴 수 없습니다. 업무 데이터는 바뀌지 않습니다.</p>
        </Dialog>
      )}
    </article>
  )
}

interface DetailProps {
  proposalId: string | null
  onChanged: () => void
}

/** 고른 제안 한 건. 확정·버리기 뒤에는 서버의 결과를 다시 읽어 보인다. 행 버전이 어긋난 409는 다시 불러와 안내한다. */
export function ProposalDetail({ proposalId, onChanged }: DetailProps) {
  if (!proposalId) {
    return (
      <div className="agent-detail agent-empty-pane">
        <h3>제안을 고르세요</h3>
        <p className="muted">왼쪽 목록에서 제안을 고르면 근거와 본문을 보고 확정하거나 버릴 수 있습니다.</p>
      </div>
    )
  }
  return <LoadedDetail key={proposalId} proposalId={proposalId} onChanged={onChanged} />
}

function LoadedDetail({ proposalId, onChanged }: { proposalId: string; onChanged: () => void }) {
  const { reload: reloadSession } = useSession()
  const state = useAsync(() => api.agentProposal(proposalId), [proposalId])
  const [notice, setNotice] = useState<string | null>(null)
  const settled = (proposal: AgentProposal) => {
    setNotice(null)
    state.reload()
    onChanged()
    // 집계 확정은 회차를 마감한다. 상단의 회차 상태도 새로 읽는다.
    if (proposal.agent_proposal_kind === 'AGGREGATE_DECISION') reloadSession()
  }
  const stale = (text: string) => {
    setNotice(text)
    state.reload()
    onChanged()
  }
  return (
    <section aria-label="제안 상세">
      {notice && <Banner><span>{notice}</span><button type="button" className="btn" onClick={() => setNotice(null)}>확인</button></Banner>}
      <Async state={state}>
        {(proposal) => <ProposalBody key={`${proposal.agent_proposal_id}:${proposal.agent_proposal_row_version}`} proposal={proposal} onSettled={() => settled(proposal)} onStale={stale} />}
      </Async>
    </section>
  )
}
