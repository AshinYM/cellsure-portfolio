import { useEffect, useRef, useState } from 'react'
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
  const feed = useRef<HTMLDivElement>(null)
  useEffect(() => { if (feed.current) feed.current.scrollTop = feed.current.scrollHeight }, [runs.length])
  return (
    <section className="agent-conversation agent-run-thread" aria-label="업무 요청">
      <header className="agent-conversation-head">
        <div><h2>업무 요청</h2><p>요청을 받은 Agent가 협업해 제안을 만들고, 제안은 사람이 확인해 확정합니다.</p></div>
      </header>
      <div className="agent-feed" ref={feed} tabIndex={0} aria-label="요청과 답변">
        {runs.length === 0 ? (
          <Empty title="아직 보낸 요청이 없습니다">아래에서 소명 작성·검토·집계 검토를 Agent에게 맡기세요. 숫자 질문은 대화 탭에서 할 수 있습니다.</Empty>
        ) : (
          <div className="agent-thread">
            {runs.map((run, index) => <RunCard key={run.agent_run_id} initial={run} canFollowUp={index === runs.length - 1} onFollowUp={setParent} onOpenProposal={onOpenProposal} />)}
          </div>
        )}
      </div>
      <div className="agent-dock">
        <div className="agent-dock-inner">
          <RunComposer key={parent?.agent_run_id ?? 'new'} parent={parent} onCancelParent={() => setParent(null)} onCreated={(run) => { setRuns((previous) => [...previous, run]); setParent(null) }} />
        </div>
      </div>
    </section>
  )
}

/** 업무 요청 기록과 입력. RAG 질문(ASK)과 리포트 초안은 각각 대화·리포트 탭에 있어 여기서 뺀다. */
export function RunPanel({ onOpenProposal }: { onOpenProposal: (proposalId: string) => void }) {
  const history = useAsync(() => api.agentRuns(), [])
  return (
    <Async state={history}>
      {(runs) => <Thread initial={runs.filter((run) => run.agent_run_kind !== 'ASK' && !reportMeta(run)).slice(0, HISTORY_LIMIT).reverse()} onOpenProposal={onOpenProposal} />}
    </Async>
  )
}
