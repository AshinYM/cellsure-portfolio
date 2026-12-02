import { useState } from 'react'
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
            <ProposalDetail proposalId={selectedId} onChanged={proposals.reload} />
          </div>
        )}
      </Async>
    </div>
  )
}

/** UI-16. 에이전트가 만든 제안을 사람이 확인·확정하고(HITL), 소명 작성·검토·집계 검토를 대화로 맡긴다. 접근 범위는 서버가 정한다(부서는 자기 조직, 경영기획은 전사). */
export function AgentWorkspace() {
  const [params, setParams] = useSearchParams()
  const { isPlanning } = useSession()
  const views = VIEWS.filter(({ key }) => key !== 'report' || isPlanning)
  const route = params.get('view')
  const selectedId = params.get('proposal')
  const queueOpen = selectedId !== null || route === 'proposals' || params.get('panel') === 'proposals'
  const view: View = queueOpen ? 'chat' : views.find(({ key }) => key === route)?.key ?? 'chat'
  const mode = route === 'run' ? 'run' : 'chat'
  const tabs = views.map(({ key, label }) => ({ key, label, active: view === key, to: `?view=${key}` }))
  const showRun = () => setParams({ view: 'run' })
  const closeQueue = () => setParams({ view: mode })
  const openQueue = (proposalId?: string) => setParams({ view: mode, panel: 'proposals', ...(proposalId ? { proposal: proposalId } : {}) })
  const queue = queueOpen ? (
    <aside className="agent-proposal-tray" aria-label="확인할 제안">
      <header><h2>확인할 제안</h2><button className="btn quiet" type="button" onClick={closeQueue} aria-label="제안 패널 닫기">닫기</button></header>
      <ProposalsView selectedId={selectedId} onSelect={openQueue} onOpenRun={showRun} />
    </aside>
  ) : null
  return (
    <Page title="Agent" purpose="질문하고, 업무를 맡기고, 제안의 근거를 확인합니다." actions={(
      <button className="btn" type="button" aria-expanded={queueOpen} onClick={queueOpen ? closeQueue : () => openQueue()}><Icon name="submissions" size={16} />확인할 제안</button>
    )}>
      <div className="agent-workspace">
        <UnderlineTabs label="Agent 화면" items={tabs} />
        {view === 'chat' && (
          <div className="agent-conversation-workspace">
            <nav className="agent-mode" aria-label="대화 방식">
              <button type="button" className="agent-fchip" aria-pressed={mode === 'chat'} onClick={() => setParams({ view: 'chat' })}>질문</button>
              <button type="button" className="agent-fchip" aria-pressed={mode === 'run'} onClick={showRun}>업무 요청</button>
            </nav>
            {mode === 'run' ? <RunPanel onOpenProposal={openQueue} sidePanel={queue} /> : <ChatPanel sidePanel={queue} onSourceSelected={queueOpen ? closeQueue : undefined} />}
          </div>
        )}
        {view === 'pingpong' && <PingPongStatus onOpenRun={showRun} />}
        {view === 'report' && <ReportPanel />}
      </div>
    </Page>
  )
}
