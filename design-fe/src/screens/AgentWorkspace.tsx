import { useState } from 'react'
import { useSearchParams } from 'react-router'
import type { ProposalScope } from '../api/agent'
import { api } from '../api/endpoints'
import { useAsync } from '../app/hooks'
import { useSession } from '../app/session'
import { Async, Empty, Page, UnderlineTabs } from '../components/ui'
import { ChatPanel } from './agent/ChatPanel'
import { ProposalDetail } from './agent/ProposalDetail'
import { ProposalFilters, ProposalList, type StatusFilter } from './agent/ProposalList'
import { PingPongStatus } from './agent/PingPongStatus'
import { ReportPanel } from './agent/ReportPanel'
import { RunPanel } from './agent/RunPanel'

const VIEWS = [
  { key: 'proposals', label: '확인할 제안' },
  { key: 'run', label: 'Agent에게 맡기기' },
  { key: 'chat', label: '분석 대화' },
  { key: 'pingpong', label: 'Agent 협업 현황' },
  { key: 'report', label: '리포트' },
] as const

type View = (typeof VIEWS)[number]['key']

function viewParams(view: View, proposalId: string | null = null) {
  return new URLSearchParams(view !== 'proposals' ? { view } : proposalId ? { proposal: proposalId } : {})
}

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
  const emptyHint = '새 제안은 에이전트가 만들면 여기에 쌓입니다. 상태나 범위를 바꿔 보거나, ‘Agent에게 맡기기’ 탭에서 에이전트에게 작업을 맡겨 보세요.'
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
          <div className="agent-split">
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
  const view = views.find(({ key }) => key === params.get('view'))?.key ?? 'proposals'
  const selectedId = params.get('proposal')
  const show = (next: View, proposalId: string | null = null) => setParams(viewParams(next, proposalId))
  const tabs = views.map(({ key, label }) => ({ key, label, active: view === key, to: `?${viewParams(key, selectedId)}` }))
  const purpose = isPlanning
    ? '에이전트가 만든 제안을 확인해 확정하거나 버리고, 소명 검토·집계 검토·분석 대화를 한곳에서 처리합니다. 확정은 항상 사람이 합니다.'
    : '소명 초안 작성과 분석 질문을 Agent에게 맡기고, 만들어진 제안을 확인해 확정합니다. 확정은 항상 사람이 합니다.'
  return (
    <Page title="Agent" purpose={purpose}>
      <div className="agent-workspace">
        <UnderlineTabs label="Agent 화면" items={tabs} />
        {view === 'proposals' && <ProposalsView selectedId={selectedId} onSelect={(proposalId) => show('proposals', proposalId)} onOpenRun={() => show('run')} />}
        {view === 'run' && <RunPanel onOpenProposal={(proposalId) => show('proposals', proposalId)} />}
        {view === 'chat' && <ChatPanel />}
        {view === 'pingpong' && <PingPongStatus onOpenRun={() => show('run')} />}
        {view === 'report' && <ReportPanel />}
      </div>
    </Page>
  )
}
