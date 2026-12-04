import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router'
import type { ProposalScope } from '../api/agent'
import { api } from '../api/endpoints'
import { useAsync } from '../app/hooks'
import { useSession } from '../app/session'
import { Icon } from '../components/Icon'
import { Async, Empty, Page, UnderlineTabs } from '../components/ui'
import { ChatPanel } from './agent/ChatPanel'
import { ProposalDetail } from './agent/ProposalDetail'
import { ProposalFilters, ProposalList, type StatusFilter } from './agent/ProposalList'
import { PingPongStatus } from './agent/PingPongStatus'
import { ReportPanel } from './agent/ReportPanel'
import { PROPOSALS_CHANGED } from './agent/RunCard'
import { RunPanel } from './agent/RunPanel'

const VIEWS = [
  { key: 'chat', label: '대화' },
  { key: 'pingpong', label: '협업 현황' },
  { key: 'report', label: '리포트' },
] as const

type View = (typeof VIEWS)[number]['key']

function ProposalsView({
  selectedId,
  onSelect,
  onOpenRun,
}: {
  selectedId: string | null
  onSelect: (proposalId: string) => void
  onOpenRun: () => void
}) {
  const [scope, setScope] = useState<ProposalScope>('team')
  const [status, setStatus] = useState<StatusFilter>('PENDING')
  const proposals = useAsync(() => api.agentProposals(scope, status || undefined), [scope, status])
  const emptyHint = '새 제안은 에이전트가 만들면 여기에 쌓입니다. 상태나 범위를 바꿔 보거나, 대화의 업무 요청에서 작업을 맡겨 보세요.'
  return (
    <div className="agent-proposals">
      <ProposalFilters scope={scope} status={status} onScope={setScope} onStatus={setStatus} />
      <Async state={proposals}>
        {(items) => items.length === 0 && !selectedId ? (
          <Empty
            title="보여 줄 제안이 없습니다"
            description={emptyHint}
            action={<button type="button" className="btn primary" onClick={onOpenRun}>Agent에게 맡기기</button>}
          />
        ) : (
          <div className="agent-proposal-selection">
            <ProposalList proposals={items} selectedId={selectedId} onSelect={onSelect} emptyHint={emptyHint} onOpenRun={onOpenRun} />
            <ProposalDetail proposalId={selectedId} onChanged={() => { proposals.reload(); window.dispatchEvent(new Event(PROPOSALS_CHANGED)) }} />
          </div>
        )}
      </Async>
    </div>
  )
}

/** 머리 줄의 확인할 제안 단추. 내 팀의 확인 대기 제안 수를 함께 보인다. */
function QueueButton({ open, onToggle }: { open: boolean; onToggle: () => void }) {
  const pending = useAsync(() => api.agentProposals('team', 'PENDING'), [])
  const { reload } = pending
  useEffect(() => {
    window.addEventListener(PROPOSALS_CHANGED, reload)
    return () => window.removeEventListener(PROPOSALS_CHANGED, reload)
  }, [reload])
  const count = pending.data?.length
  return (
    <button className="btn" type="button" aria-expanded={open} aria-label={count == null ? '확인할 제안' : `확인할 제안 ${count}건`} onClick={onToggle}>
      <Icon name="submissions" size={16} />확인할 제안{count != null && <span className="agent-count" aria-hidden="true">{count}</span>}
    </button>
  )
}

/** UI-16. 대화는 RAG 질문, 협업 현황은 Agent 간 협업과 업무 요청·제안 확인(HITL), 리포트는 경영기획 초안. 접근 범위는 서버가 정한다(부서는 자기 조직, 경영기획은 전사). */
export function AgentWorkspace() {
  const [params, setParams] = useSearchParams()
  const { isPlanning } = useSession()
  const views = VIEWS.filter(({ key }) => key !== 'report' || isPlanning)
  const route = params.get('view')
  const selectedId = params.get('proposal')
  const thread = params.get('thread')
  const queueOpen = selectedId !== null || route === 'proposals' || params.get('panel') === 'proposals'
  // 예전 주소(view=run·proposals)는 협업 현황으로 연다.
  const showRequests = route === 'run'
  const view: View = queueOpen || showRequests ? 'pingpong' : views.find(({ key }) => key === route)?.key ?? 'chat'
  const tabs = views.map(({ key, label }) => ({ key, label, active: view === key, to: `?view=${key}` }))
  const place = () => (showRequests ? { view: 'run' } : { view: 'pingpong', ...(thread ? { thread } : {}) })
  const showRun = () => setParams({ view: 'run', ...(queueOpen ? { panel: 'proposals' } : {}) })
  const closeQueue = () => setParams(place())
  const openQueue = (proposalId?: string) => setParams({ ...place(), panel: 'proposals', ...(proposalId ? { proposal: proposalId } : {}) })
  const queue = queueOpen ? (
    <aside className="agent-side agent-proposal-tray" aria-label="확인할 제안">
      <header><h2>확인할 제안</h2><button className="btn quiet agent-icon-button" type="button" onClick={closeQueue} aria-label="제안 패널 닫기"><Icon name="close" size={18} /></button></header>
      <div className="agent-side-body"><ProposalsView selectedId={selectedId} onSelect={openQueue} onOpenRun={showRun} /></div>
    </aside>
  ) : undefined
  return (
    <Page title="Agent" purpose="숫자를 묻고, 업무를 맡기고, Agent끼리 협업한 제안을 확인합니다." fill actions={<QueueButton open={queueOpen} onToggle={queueOpen ? closeQueue : () => openQueue()} />}>
      <div className="agent-workspace agent-card">
        <UnderlineTabs label="Agent 화면" items={tabs} />
        <div className="agent-card-body" data-view={view}>
          {view === 'chat' && <ChatPanel />}
          {view === 'pingpong' && <PingPongStatus showRequests={showRequests} onShowRequests={showRun} requests={<RunPanel onOpenProposal={openQueue} />} sidePanel={queue} />}
          {view === 'report' && <ReportPanel />}
        </div>
      </div>
    </Page>
  )
}
