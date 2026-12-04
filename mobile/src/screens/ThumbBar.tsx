import type { ReactNode } from 'react'
import type { AgentProposal } from '../api/types'
import { Icon } from '../components/Icon'
import { cardCopy, contentOf, hasPlaceholder } from '../domain/thread'

export interface ThumbBarProps {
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
}

const BarShell = ({ children }: { children: ReactNode }) => (
  <div className="thumb-bar" role="region" aria-label="하단 주 행동 바">{children}</div>
)

function ProposalBar({ proposal, props }: { proposal: AgentProposal; props: ThumbBarProps }) {
  const { busy } = props
  const copy = cardCopy(proposal)
  const editFirst = copy.edit !== null && hasPlaceholder(contentOf(proposal))
  return (
    <BarShell>
      {editFirst ? (
        <>
          <button type="button" className="btn primary block" disabled={busy} onClick={() => props.onEditProposal(proposal)}>{copy.edit}</button>
          <div className="btn-row">
            <button type="button" className="btn sub" disabled={busy} onClick={() => props.onConfirmProposal(proposal)}>그대로 {copy.primary}</button>
            <button type="button" className="btn sub danger" disabled={busy} onClick={() => props.onDiscardProposal(proposal)}>버리기</button>
          </div>
        </>
      ) : (
        <>
          <button type="button" className="btn primary block" disabled={busy} onClick={() => props.onConfirmProposal(proposal)}>{copy.primary}</button>
          <div className={copy.edit ? 'btn-row' : undefined}>
            {copy.edit && <button type="button" className="btn sub" disabled={busy} onClick={() => props.onEditProposal(proposal)}>{copy.edit}</button>}
            <button type="button" className={copy.edit ? 'btn sub danger' : 'btn sub danger block'} disabled={busy} onClick={() => props.onDiscardProposal(proposal)}>버리기</button>
          </div>
        </>
      )}
    </BarShell>
  )
}

function RejectedBar(props: ThumbBarProps) {
  const { busy } = props
  return (
    <BarShell>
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
    </BarShell>
  )
}

function PendingReviewBar(props: ThumbBarProps) {
  const { busy } = props
  return (
    <BarShell>
      {props.unexplainedCount > 0 ? (
        <button type="button" className="btn primary block" disabled={busy} onClick={props.onOpenReason}>소명 작성하기</button>
      ) : (
        <button type="button" className="btn primary block" disabled={busy} onClick={props.onSubmitReview}>검토 요청하기</button>
      )}
      <div className="btn-row">
        <button type="button" className="btn sub" disabled={busy} onClick={props.onRequestAgentDraft}>Agent 초안 요청</button>
        <button type="button" className="btn sub" disabled={busy} onClick={props.onOpenWeb}>웹에서 열기</button>
      </div>
    </BarShell>
  )
}

function PlannerReviewBar(props: ThumbBarProps) {
  const { busy } = props
  return (
    <BarShell>
      <button type="button" className="btn primary block" disabled={busy} onClick={props.onApproveDirect}>승인하기</button>
      <div className="btn-row">
        <button type="button" className="btn sub danger" disabled={busy} onClick={props.onOpenReject}>반려하기</button>
        <button type="button" className="btn sub" disabled={busy} onClick={props.onOpenWeb}>웹에서 열기</button>
      </div>
    </BarShell>
  )
}

function footnoteOf(props: ThumbBarProps, isInQueue: boolean): string {
  const pendingReview = props.workflowStatus === 'PENDING_REVIEW'
  if (props.workflowStatus === 'APPROVED') return '경영기획 최종 승인이 완료된 버전이에요.'
  if (props.isSelfUpload && props.isPlanner && pendingReview) return '내가 올린 버전은 다른 경영기획 담당자가 검토해요.'
  if (!props.isPlanner && pendingReview && props.hasSubmitEvent) return '소명 제출을 마쳤어요. 경영기획 검토를 기다리고 있어요.'
  if (props.isPlanner && pendingReview && !isInQueue) return '조직 담당자의 소명·검토 요청을 기다리고 있어요.'
  return 'Agent끼리의 대화입니다. 결정은 확인 카드에서 해요.'
}

/** 상태에 맞는 하단 주 행동 바. 맞는 행동이 없으면 안내 한 줄 */
export function ThumbBar(props: ThumbBarProps) {
  if (props.activeProposal) return <ProposalBar proposal={props.activeProposal} props={props} />

  const isInQueue = props.hasSubmitEvent || props.exceededCount === 0
  if (props.kind === 'version' && props.canActDirect) {
    if (!props.isPlanner && props.workflowStatus === 'REJECTED') return <RejectedBar {...props} />
    if (!props.isPlanner && props.workflowStatus === 'PENDING_REVIEW' && !props.hasSubmitEvent) return <PendingReviewBar {...props} />
    if (props.isPlanner && props.workflowStatus === 'PENDING_REVIEW' && !props.isSelfUpload && isInQueue) return <PlannerReviewBar {...props} />
  }
  return <footer className="footnote"><Icon name="info" size={16} />{footnoteOf(props, isInQueue)}</footer>
}
