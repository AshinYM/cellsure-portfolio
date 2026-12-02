import { useState, type ReactNode } from 'react'
import type { AgentRun } from '../../api/agent'
import { api } from '../../api/endpoints'
import { useAsync } from '../../app/hooks'
import { Async, Empty } from '../../components/ui'
import { RunCard } from './RunCard'
import { RunComposer } from './RunComposer'
import { reportMeta } from './report'

/** 이어서 보는 최근 요청 수. 더 오래된 요청은 목록 API(API-AX-08)로 받지만 이 화면은 최근 것만 보인다. */
const HISTORY_LIMIT = 10

function Thread({ initial, onOpenProposal }: { initial: AgentRun[]; onOpenProposal: (proposalId: string) => void }) {
  const [runs, setRuns] = useState(initial)
  const [parent, setParent] = useState<AgentRun | null>(null)
  return (
    <div className="agent-run-thread">
      <section aria-label="요청과 답변">
        {runs.length === 0 ? (
          <Empty title="아직 보낸 요청이 없습니다">아래에서 소명 작성·검토·질문을 Agent에게 맡기세요. 결과로 만들어진 제안은 사람이 확인해 확정합니다.</Empty>
        ) : (
          <div className="agent-thread">
            {runs.map((run, index) => <RunCard key={run.agent_run_id} initial={run} canFollowUp={index === runs.length - 1} onFollowUp={setParent} onOpenProposal={onOpenProposal} />)}
          </div>
        )}
      </section>
      <aside aria-label="새 요청">
        <RunComposer key={parent?.agent_run_id ?? 'new'} parent={parent} onCancelParent={() => setParent(null)} onCreated={(run) => { setRuns((previous) => [...previous, run]); setParent(null) }} />
      </aside>
    </div>
  )
}

export function RunPanel({ onOpenProposal, sidePanel }: { onOpenProposal: (proposalId: string) => void; sidePanel?: ReactNode }) {
  const history = useAsync(() => api.agentRuns(), [])
  return (
    <div className={sidePanel ? 'agent-rag-grid has-drawer' : 'agent-rag-grid'}>
      <Async state={history}>
        {(runs) => <Thread initial={runs.filter((run) => !reportMeta(run)).slice(0, HISTORY_LIMIT).reverse()} onOpenProposal={onOpenProposal} />}
      </Async>
      {sidePanel}
    </div>
  )
}
