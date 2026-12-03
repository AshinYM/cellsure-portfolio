import { useEffect, useState } from 'react'
import { isRunDone, RUN_KIND_LABEL, RUN_STATUS_LABEL, type AgentRun, type AgentRunStatus } from '../../api/agent'
import { ApiError, errorMessage } from '../../api/client'
import { api } from '../../api/endpoints'
import { Banner } from '../../components/ui'
import type { StatusTone } from '../../domain/codes'
import { formatDateTime } from '../../domain/format'
import { RichText } from './RichText'

/** 실행 요청은 AX가 대기열에서 가져가 처리한다. 끝날 때까지 이 간격으로 상태를 다시 읽는다(BE 계약 초안 3.3). */
export const RUN_POLL_MS = 2000

const RUN_TONE: Record<AgentRunStatus, StatusTone> = { PENDING: 'pending', RUNNING: 'pending', SUCCEEDED: 'approved', FAILED: 'rejected' }
/** 권한이 없거나 없어진 요청은 다시 읽어도 같다. 그 밖의 실패(네트워크 등)는 계속 다시 읽는다. */
const STOP_POLLING_STATUSES = [401, 403, 404]

/** R3-06: 실제 저장된 제안 ID가 비어 있는데 답변 본문이 '제안함'이라고 주장하는지 판별한다. */
const FALSE_PROPOSAL_CLAIM = /상태\s*:\s*제안함|제안함\s*\(\s*pending_id\s*=\s*(?:없음|null|none|미생성|-)\s*\)|pending_id\s*=\s*(?:없음|null|none)/i

export function hasUnbackedProposalClaim(run: AgentRun): boolean {
  if (run.agent_run_status !== 'SUCCEEDED' || run.agent_run_kind === 'ASK' || run.agent_proposal_ids.length > 0) return false
  return FALSE_PROPOSAL_CLAIM.test(run.agent_run_reply_text ?? '')
}

/** 끝나지 않은 실행을 2초마다 읽어 갱신한다. 새로 고침으로 돌아와도 이어서 따라간다. */
/** 실행이 제안을 만들고 끝났음을 알린다. 머리 줄 "확인할 제안" 수가 처음 한 번만 읽혀 새로 고침해야 바뀌었다(QA A-7, 12/4). */
export const PROPOSALS_CHANGED = 'cellsure:agent-proposals-changed'
function announceProposalsChanged() {
  window.dispatchEvent(new Event(PROPOSALS_CHANGED))
}

export function useRunPolling(initial: AgentRun): { run: AgentRun; pollError: string | null } {
  const [run, setRun] = useState(initial)
  const [pollError, setPollError] = useState<string | null>(null)
  useEffect(() => {
    if (isRunDone(initial.agent_run_status)) return
    let cancelled = false
    let timer: ReturnType<typeof setTimeout>
    const schedule = () => { timer = setTimeout(() => void poll(), RUN_POLL_MS) }
    async function poll() {
      try {
        const next = await api.agentRun(initial.agent_run_id)
        if (cancelled) return
        setPollError(null)
        setRun(next)
        if (!isRunDone(next.agent_run_status)) schedule()
        else if (next.agent_proposal_ids.length > 0) announceProposalsChanged()
      } catch (error) {
        if (cancelled) return
        setPollError(errorMessage(error))
        if (!(error instanceof ApiError && STOP_POLLING_STATUSES.includes(error.status))) schedule()
      }
    }
    schedule()
    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [initial])
  return { run, pollError }
}

interface Props {
  initial: AgentRun
  canFollowUp: boolean
  onFollowUp: (run: AgentRun) => void
  onOpenProposal: (proposalId: string) => void
}

export function RunCard({ initial, canFollowUp, onFollowUp, onOpenProposal }: Props) {
  const { run, pollError } = useRunPolling(initial)
  const done = isRunDone(run.agent_run_status)
  const missingProposal = run.agent_run_status === 'SUCCEEDED' && run.agent_run_kind !== 'ASK' && run.agent_proposal_ids.length === 0
  const unbackedClaim = hasUnbackedProposalClaim(run)
  const badgeTone: StatusTone = missingProposal ? 'pending' : RUN_TONE[run.agent_run_status]
  const badgeLabel = missingProposal ? '제안 미생성' : RUN_STATUS_LABEL[run.agent_run_status]
  return (
    <article className="agent-run" aria-label={`${RUN_KIND_LABEL[run.agent_run_kind]} 요청`}>
      <header>
        <h3>{RUN_KIND_LABEL[run.agent_run_kind]}</h3>
        <span className="status" data-tone={badgeTone}>{badgeLabel}</span>
        <time className="muted" dateTime={run.agent_run_created_at}>{formatDateTime(run.agent_run_created_at)}</time>
      </header>
      {run.agent_run_message && <p className="agent-ask">{run.agent_run_message}</p>}
      {!done && <p className="muted" role="status">Agent가 작업하는 중입니다. {RUN_POLL_MS / 1000}초마다 확인합니다.</p>}
      {pollError && !done && <p className="form-error" role="alert">상태를 읽지 못했습니다. 다시 시도합니다. {pollError}</p>}
      {run.agent_run_status === 'SUCCEEDED' && (
        <div className="agent-reply">
          {unbackedClaim ? (
            <Banner tone="warn">
              <span>실제 제안이 저장되지 않았습니다. 아래 답변에 ‘제안함’으로 적혀 있어도 확정할 제안이 없으므로, 필요한 내용을 보충해 ‘이어 묻기’로 다시 요청해 주세요.</span>
            </Banner>
          ) : missingProposal ? (
            <Banner tone="info">
              <span>확정할 제안은 아직 만들어지지 않았습니다. 필요한 정보를 보충해 ‘이어 묻기’로 다시 요청해 주세요.</span>
            </Banner>
          ) : null}
          {run.agent_run_reply_text ? <RichText text={run.agent_run_reply_text} /> : <p>답변이 비어 있습니다.</p>}
          {run.agent_proposal_ids.length > 0 && (
            <div className="row-actions">
              {run.agent_proposal_ids.map((id, index) => (
                <button key={id} type="button" className="btn tonal" onClick={() => onOpenProposal(id)}>
                  만들어진 제안 열기{run.agent_proposal_ids.length > 1 ? ` ${index + 1}` : ''}
                </button>
              ))}
            </div>
          )}
        </div>
      )}
      {run.agent_run_status === 'FAILED' && (
        <p className="form-error" role="alert">{run.agent_run_error_message || 'Agent가 요청을 처리하지 못했습니다.'}{run.agent_run_error_code ? ` (${run.agent_run_error_code})` : ''}</p>
      )}
      {done && canFollowUp && <div className="row-actions"><button type="button" className="btn" onClick={() => onFollowUp(run)}>이어 묻기</button></div>}
    </article>
  )
}
