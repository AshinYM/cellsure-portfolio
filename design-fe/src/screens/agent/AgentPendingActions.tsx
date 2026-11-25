import { useId } from 'react'
import type { AgentPendingAction } from '../../api/agent'
import { formatDateTime } from '../../domain/format'

const statusView = {
  PENDING: { label: '확인 대기', tone: 'pending' },
  CONFIRMED: { label: '확정', tone: 'approved' },
  DISCARDED: { label: '반려', tone: 'muted' },
  FAILED: { label: '실패', tone: 'rejected' },
}

function PendingActionRow({ item }: { item: AgentPendingAction }) {
  const { label, tone } = statusView[item.status]
  return (
    <tr>
      <th scope="row">{item.summary}</th>
      <td>{item.proposed_by}</td>
      <td><time dateTime={item.created_at}>{formatDateTime(item.created_at)}</time></td>
      <td>
        <span className="status" data-tone={tone}>{label}</span>
        {item.status === 'FAILED' && <p className="amount-note">{item.result.message || '실패 원인을 받지 못했습니다.'}</p>}
      </td>
    </tr>
  )
}

export function AgentPendingActions({ items }: { items?: readonly AgentPendingAction[] }) {
  const id = useId()
  return (
    <section className="home-section" aria-labelledby={`${id}-title`}>
      <header className="home-section-head"><h3 id={`${id}-title`}>사람 확인 대기</h3></header>
      {items && items.length > 0 && (
        <div className="table-wrap">
          <table className="data" aria-label="사람 확인 기록">
            <thead><tr>
              <th scope="col">제안</th><th scope="col">제안자</th><th scope="col">제안 시각</th><th scope="col">상태</th>
            </tr></thead>
            <tbody>{items.map((item) => <PendingActionRow key={item.pending_id} item={item} />)}</tbody>
          </table>
        </div>
      )}
      <p className="amount-note" id={`${id}-connection`}>A2A 서비스 연결 후 확인 대기와 실패 이력을 보고, 대기 중인 제안을 처리할 수 있습니다.</p>
      <div className="row-actions">
        <button type="button" className="btn" aria-describedby={`${id}-connection`} disabled>확정</button>
        <button type="button" className="btn" aria-describedby={`${id}-connection`} disabled>반려</button>
      </div>
    </section>
  )
}
