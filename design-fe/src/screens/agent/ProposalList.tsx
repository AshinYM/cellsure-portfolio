import { PROPOSAL_KIND_LABEL, PROPOSAL_STATUS_VIEW, type AgentProposal, type ProposalScope, type ProposalStatus } from '../../api/agent'
import { formatDateTime } from '../../domain/format'

export type StatusFilter = ProposalStatus | ''

export const SCOPE_LABEL: Record<ProposalScope, string> = { team: '내가 확정할 수 있는 전체', mine: '내가 받은 제안' }
const STATUS_FILTERS: ReadonlyArray<{ value: StatusFilter; label: string }> = [
  { value: 'PENDING', label: '확인 대기' }, { value: '', label: '전체' }, { value: 'CONFIRMED', label: '확정' }, { value: 'DISCARDED', label: '버림' }, { value: 'FAILED', label: '실패' },
]

interface FilterProps {
  scope: ProposalScope
  status: StatusFilter
  onScope: (scope: ProposalScope) => void
  onStatus: (status: StatusFilter) => void
}

export function ProposalFilters({ scope, status, onScope, onStatus }: FilterProps) {
  return (
    <div className="agent-filterbar">
      <div className="agent-fgroup" role="group" aria-label="제안 범위">
        {(Object.keys(SCOPE_LABEL) as ProposalScope[]).map((value) => (
          <button key={value} type="button" className="agent-fchip" aria-pressed={scope === value} onClick={() => onScope(value)}>{SCOPE_LABEL[value]}</button>
        ))}
      </div>
      <span className="agent-fsep" aria-hidden="true" />
      <div className="agent-fgroup" role="group" aria-label="제안 상태">
        {STATUS_FILTERS.map(({ value, label }) => (
          <button key={value || 'all'} type="button" className="agent-fchip" aria-pressed={status === value} onClick={() => onStatus(value)}>{label}</button>
        ))}
      </div>
    </div>
  )
}

interface ListProps {
  proposals: readonly AgentProposal[]
  selectedId: string | null
  onSelect: (proposalId: string) => void
  emptyHint: string
  onOpenRun?: () => void
}

export function ProposalList({ proposals, selectedId, onSelect, emptyHint, onOpenRun }: ListProps) {
  if (proposals.length === 0) {
    return (
      <div className="agent-detail agent-empty-pane">
        <h3>보여 줄 제안이 없습니다</h3>
        <p className="muted">{emptyHint}</p>
        {onOpenRun && <div className="row-actions"><button type="button" className="btn primary" onClick={onOpenRun}>Agent에게 맡기기</button></div>}
      </div>
    )
  }
  return (
    <div className="table-wrap">
      <table className="data" aria-label="Agent 제안 목록">
        <thead><tr><th scope="col">제안</th><th scope="col">종류</th><th scope="col">상태</th><th scope="col">받은 시각</th></tr></thead>
        <tbody>
          {proposals.map((proposal) => {
            const picked = proposal.agent_proposal_id === selectedId
            const status = PROPOSAL_STATUS_VIEW[proposal.agent_proposal_status]
            return (
              <tr key={proposal.agent_proposal_id} className={picked ? 'picked' : undefined}>
                <th scope="row" className="cell-btn"><button type="button" aria-pressed={picked} onClick={() => onSelect(proposal.agent_proposal_id)}>{proposal.agent_proposal_summary}</button></th>
                <td>{PROPOSAL_KIND_LABEL[proposal.agent_proposal_kind]}</td>
                <td><span className="status" data-tone={status.tone}>{status.label}</span></td>
                <td><time dateTime={proposal.agent_proposal_created_at}>{formatDateTime(proposal.agent_proposal_created_at)}</time></td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}
