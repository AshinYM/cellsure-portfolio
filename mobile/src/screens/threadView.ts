import { gapDeltaSummary, threadProgressStep, timeline } from '../domain/thread'
import type { ThreadData } from './threadData'

/** 불러온 자료에서 화면이 쓰는 값을 계산한다(상태 없음) */
export function deriveThreadView(kind: 'version' | 'cycle', data: ThreadData | null) {
  const pendingProposals = (data?.proposals ?? []).filter((p) => p.agent_proposal_status === 'PENDING')
  const exceededGaps = (data?.gaps ?? []).filter((g) => g.gap_cell_exceeds_threshold)
  const linkedIds = new Set((data?.reasons ?? []).flatMap((r) => r.links.map((l) => l.gap_cell_id)))
  const unexplainedGaps = exceededGaps.filter((g) => !linkedIds.has(g.gap_cell_id))
  const hasSubmitEvent = (data?.events ?? []).some((e) => e.review_event_action === 'SUBMIT')
  return {
    activeProposal: pendingProposals[0] ?? null,
    firstPendingId: pendingProposals[0]?.agent_proposal_id ?? null,
    exceededGaps,
    linkedIds,
    unexplainedGaps,
    hasSubmitEvent,
    items: data ? timeline(data.messages, data.proposals) : [],
    progress: threadProgressStep({
      kind,
      workflowStatus: data?.workflowStatus ?? null,
      proposals: data?.proposals ?? [],
      hasSubmitEvent,
      unexplainedCount: unexplainedGaps.length,
    }),
    deltaSummary: gapDeltaSummary(exceededGaps),
  }
}

export type ThreadView = ReturnType<typeof deriveThreadView>
