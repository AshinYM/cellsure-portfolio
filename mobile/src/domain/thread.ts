import type { AgentMessage, AgentProposal, AgentThread, ProposalPayload } from '../api/types'

// 대화방 화면의 규칙(설계 v0.1 6절 "확인 카드 규칙"). 화면 코드와 떼어 시험한다.

export type TimelineItem =
  | { type: 'message'; at: string; key: string; message: AgentMessage }
  | { type: 'proposal'; at: string; key: string; proposal: AgentProposal }

/**
 * 메시지와 제안을 시간순으로 한 줄에. 같은 시각이면 메시지가 먼저(제안은 그 대화의 결과이므로).
 * 제안을 설명하는 메시지(agent_proposal_id로 이어진 Agent의 끝낸 말)가 있으면 제안 카드는 그 메시지 바로 뒤에 둔다.
 * Agent는 제안을 먼저 만들고 설명을 나중에 남기므로 시각만 보면 카드가 설명보다 앞에 온다.
 */
export function timeline(messages: readonly AgentMessage[], proposals: readonly AgentProposal[]): TimelineItem[] {
  const explained = new Set(messages.map((m) => m.agent_proposal_id).filter((id): id is string => id != null))
  const items: TimelineItem[] = [
    ...messages.map((m): TimelineItem => ({ type: 'message', at: m.agent_message_created_at, key: 'm' + m.agent_message_id, message: m })),
    ...proposals.filter((p) => !explained.has(p.agent_proposal_id))
      .map((p): TimelineItem => ({ type: 'proposal', at: p.agent_proposal_created_at, key: 'p' + p.agent_proposal_id, proposal: p })),
  ]
  items.sort((a, b) => Date.parse(a.at) - Date.parse(b.at) || (a.type === b.type ? 0 : a.type === 'message' ? -1 : 1))
  const byId = new Map(proposals.map((p) => [p.agent_proposal_id, p]))
  const placed = new Set<string>()
  return items.flatMap((item): TimelineItem[] => {
    const id = item.type === 'message' ? item.message.agent_proposal_id : null
    const p = id ? byId.get(id) : undefined
    if (!p || placed.has(p.agent_proposal_id)) return [item]
    placed.add(p.agent_proposal_id)
    return [item, { type: 'proposal', at: p.agent_proposal_created_at, key: 'p' + p.agent_proposal_id, proposal: p }]
  })
}

export interface CardCopy {
  /** 카드 위 작은 머리글. 예: "반려 제안 · 경영기획 Agent" */
  label: string
  /** 첫 단추. 제안이 실제로 하는 일(승인/반려가 아니라 "반려 확정") */
  primary: string
  /** 본문을 고쳐서 확정할 수 있으면 그 단추 이름 */
  edit: string | null
  /** 본문 앞 이름. 예: "사유" */
  contentLabel: string
}

export function cardCopy(p: AgentProposal): CardCopy {
  const decision = p.agent_proposal_payload.decision
  const by = proposerName(p.agent_proposal_proposed_by)
  switch (p.agent_proposal_kind) {
    case 'SUBMIT_REASON':
      return { label: `소명 제출 제안 · ${by}`, primary: '제출', edit: '고쳐서 제출', contentLabel: '소명' }
    case 'REVIEW_DECISION':
      return decision === 'REJECT'
        ? { label: `반려 제안 · ${by}`, primary: '반려 확정', edit: '사유 고쳐서', contentLabel: '사유' }
        : { label: `승인 제안 · ${by}`, primary: '승인 확정', edit: null, contentLabel: '의견' }
    default:
      return decision === 'HOLD'
        ? { label: `집계 보류 제안 · ${by}`, primary: '보류 확정', edit: null, contentLabel: '이유' }
        : { label: `집계 확정 제안 · ${by}`, primary: '집계 확정', edit: null, contentLabel: '의견' }
  }
}

/** 제안 본문. 고쳐서 확정했으면 고친 것 */
export function contentOf(p: AgentProposal): string {
  const payload: ProposalPayload = p.agent_proposal_final_payload ?? p.agent_proposal_payload
  return typeof payload.content === 'string' ? payload.content : p.agent_proposal_summary
}

/** 초안에 사람이 채울 빈칸([확인 필요] 같은 대괄호)이 남았는지. 남았으면 "고쳐서"를 첫 단추로 올린다(설계 T-01). */
export function hasPlaceholder(text: string): boolean {
  return /\[[^\]\n]{1,20}\]/.test(text)
}

/** 처리한 카드의 한 줄. 정·부 2인 확정이라 다른 사람이 먼저 처리했을 수 있다. */
export function decidedLine(p: AgentProposal, me: string | null): string | null {
  if (p.agent_proposal_status === 'PENDING') return null
  const who = p.decided_by_app_user_id && p.decided_by_app_user_id === me ? '내가' : '다른 담당자가'
  const at = p.agent_proposal_decided_at ? ' ' + clock(p.agent_proposal_decided_at) + '에' : ''
  switch (p.agent_proposal_status) {
    case 'CONFIRMED':
      return `${who}${at} ${cardCopy(p).primary}`
    case 'DISCARDED':
      return `${who}${at} 버렸어요`
    default:
      return `실행하지 못했어요: ${p.agent_proposal_result?.message || 'CellSure가 이유를 주지 않았습니다.'}`
  }
}

/** "CellSure 부서 Agent · 영업1팀" → "부서 Agent · 영업1팀" */
export function agentName(raw: string | null | undefined): string {
  if (!raw) return 'Agent'
  return raw.replace(/^CellSure\s+/, '')
}

/** 제안을 만든 Agent. BE는 "서비스/Agent 이름"(예: ax-mcp/dept-agent)으로 준다 */
export function proposerName(proposedBy: string): string {
  const agent = proposedBy.split('/').slice(1).join('/') || proposedBy
  if (/dept/i.test(agent)) return '부서 Agent'
  if (/planner/i.test(agent)) return '경영기획 Agent'
  return 'Agent'
}

/** 말풍선 옆 작은 표시. 부서 Agent는 부서 이름 앞 두 글자, 경영기획은 "경" */
export function avatarOf(name: string): { text: string; tone: 'dept' | 'planner' | 'person' } {
  const display = agentName(name)
  if (display.startsWith('경영기획 Agent')) return { text: '경', tone: 'planner' }
  // "사업부2 (조직B)"처럼 괄호에 조직 이름이 있으면 그것을 쓴다(실제 부서 Agent 이름, 실기기에서 "사업"으로 보였다)
  const named = /·\s*(.+)$/.exec(display)?.[1]
  const dept = named ? (/\(([^)]+)\)\s*$/.exec(named)?.[1] ?? named) : undefined
  if (display.startsWith('부서 Agent')) return { text: dept ? dept.slice(0, 2) : '부서', tone: 'dept' }
  return { text: display.slice(0, 1), tone: 'person' }
}

export function threadTitle(t: AgentThread): string {
  if (t.thread_kind === 'CYCLE') {
    const month = t.collection_cycle_collection_month ? Number(t.collection_cycle_collection_month.slice(5, 7)) : null
    return `${t.collection_cycle_planning_year ?? ''}년 ${month ?? ''}월 회차 전사 집계`.trim()
  }
  const version = t.document_version_version_no != null ? ` v${t.document_version_version_no}` : ''
  return [t.organization_name, (t.ledger_name ?? '') + version].filter(Boolean).join(' · ')
}

/** 목록 왼쪽 네모. 조직 이름 앞 두 글자, 회차는 "집계" */
export function threadBadge(t: AgentThread): string {
  return t.thread_kind === 'CYCLE' ? '집계' : (t.organization_name ?? '버전').slice(0, 2)
}

export function threadPath(t: Pick<AgentThread, 'thread_kind' | 'document_version_id' | 'collection_cycle_id'>): string {
  return t.thread_kind === 'CYCLE' ? `/threads/cycle/${t.collection_cycle_id}` : `/threads/version/${t.document_version_id}`
}

/** 확인할 것이 있는 방 → 그 밖(서버가 이미 이렇게 주지만 화면이 순서를 믿고 묶는다) */
export function groupThreads(threads: readonly AgentThread[]) {
  return { pending: threads.filter((t) => t.pending_count > 0), rest: threads.filter((t) => t.pending_count === 0) }
}

export function pendingTotal(threads: readonly AgentThread[]): number {
  return threads.reduce((sum, t) => sum + t.pending_count, 0)
}

const pad = (n: number) => String(n).padStart(2, '0')

export function clock(iso: string): string {
  const d = new Date(iso)
  return `${pad(d.getHours())}:${pad(d.getMinutes())}`
}

/** 목록 시각: 오늘이면 11:40, 어제면 "어제", 그 전이면 11/28 */
export function shortTime(iso: string | null, now: Date = new Date()): string {
  if (!iso) return ''
  const d = new Date(iso)
  const day = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime()
  const diff = Math.round((day(now) - day(d)) / 86_400_000)
  if (diff <= 0) return clock(iso)
  if (diff === 1) return '어제'
  return `${d.getMonth() + 1}/${d.getDate()}`
}

/** 푸시·딥링크 경로 → 앱 화면. /versions/{id} → 그 버전 대화방, /agent?proposal={id} → 제안을 찾아 그 대화방 */
export function routeForLink(link: string | null | undefined): { kind: 'version'; id: string } | { kind: 'proposal'; id: string } | null {
  if (!link) return null
  const version = /^\/versions\/(\d+)/.exec(link)
  if (version) return { kind: 'version', id: version[1] }
  const proposal = /[?&]proposal=(\d+)/.exec(link)
  if (link.startsWith('/agent') && proposal) return { kind: 'proposal', id: proposal[1] }
  return null
}
