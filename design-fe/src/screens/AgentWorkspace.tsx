import { useSearchParams } from 'react-router'
import type { ProposalScope } from '../api/agent'
import { api } from '../api/endpoints'
import { useAsync } from '../app/hooks'
import { useSession } from '../app/session'
import { Page } from '../components/ui'
import { ChatPanel } from './agent/ChatPanel'
import { ProposalDetail } from './agent/ProposalDetail'
import { ProposalFilters, ProposalList, type StatusFilter } from './agent/ProposalList'
import { PingPongStatus } from './agent/PingPongStatus'
import { ReportPanel } from './agent/ReportPanel'
import { RunPanel } from './agent/RunPanel'
import { useState } from 'react'

type View = 'proposals' | 'run' | 'chat' | 'pingpong' | 'report'
/** 주소의 ?view= 값 중 화면이 아는 것. 모르는 값은 확인할 제안으로 연다. 리포트는 경영기획만 연다. */
const VIEWS: readonly View[] = ['run', 'chat', 'pingpong', 'report']

function ProposalsView({ selectedId, onSelect }: { selectedId: string | null; onSelect: (proposalId: string) => void }) {
  const [scope, setScope] = useState<ProposalScope>('team')
  const [status, setStatus] = useState<StatusFilter>('PENDING')
  const proposals = useAsync(() => api.agentProposals(scope, status || undefined), [scope, status])
  return (
    <div className="agent-proposals">
      <ProposalFilters scope={scope} status={status} onScope={setScope} onStatus={setStatus} />
      <div className="agent-split">
        <ProposalList state={proposals} selectedId={selectedId} onSelect={onSelect} emptyHint="새 제안은 에이전트가 만들면 여기에 쌓입니다. 상태나 범위를 바꿔 보거나, 요청 탭에서 에이전트에게 작업을 맡기세요." />
        <ProposalDetail proposalId={selectedId} onChanged={proposals.reload} />
      </div>
    </div>
  )
}

/** UI-16. 에이전트가 만든 제안을 사람이 확인·확정하고(HITL), 소명 작성·검토·집계 검토를 대화로 맡긴다. 접근 범위는 서버가 정한다(부서는 자기 조직, 경영기획은 전사). */
export function AgentWorkspace() {
  const [params, setParams] = useSearchParams()
  const { isPlanning } = useSession()
  const requested = VIEWS.find((v) => v === params.get('view')) ?? 'proposals'
  const view: View = requested === 'report' && !isPlanning ? 'proposals' : requested
  const selectedId = params.get('proposal')
  const show = (next: View, proposalId: string | null = null) => setParams(next !== 'proposals' ? { view: next } : proposalId ? { proposal: proposalId } : {})
  return (
    <Page title="Agent" purpose="에이전트가 만든 제안을 확인해 확정하거나 버립니다. 소명 작성·검토·집계 검토도 여기서 맡깁니다. 확정은 항상 사람이 합니다.">
      <div className="agent-workspace">
        <div className="seg" role="group" aria-label="Agent 화면">
          <button type="button" aria-pressed={view === 'proposals'} onClick={() => show('proposals', selectedId)}>확인할 제안</button>
          <button type="button" aria-pressed={view === 'run'} onClick={() => show('run')}>Agent에게 맡기기</button>
          <button type="button" aria-pressed={view === 'chat'} onClick={() => show('chat')}>분석 대화</button>
          <button type="button" aria-pressed={view === 'pingpong'} onClick={() => show('pingpong')}>Ping-Pong 현황</button>
          {isPlanning && <button type="button" aria-pressed={view === 'report'} onClick={() => show('report')}>리포트</button>}
        </div>
        {view === 'proposals' && <ProposalsView selectedId={selectedId} onSelect={(proposalId) => show('proposals', proposalId)} />}
        {view === 'run' && <RunPanel onOpenProposal={(proposalId) => show('proposals', proposalId)} />}
        {view === 'chat' && <ChatPanel />}
        {view === 'pingpong' && <PingPongStatus />}
        {view === 'report' && <ReportPanel />}
      </div>
    </Page>
  )
}
