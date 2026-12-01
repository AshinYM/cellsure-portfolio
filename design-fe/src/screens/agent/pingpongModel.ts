// Ping-Pong 현황(WBS 4.5.8·4.5.9)의 순수 규칙. 화면 코드와 떼어 시험한다. 계약: API-AX-13·14(cellsure-openapi.yaml).
import { PROPOSAL_KIND_LABEL, PROPOSAL_STATUS_VIEW, proposalDecisionLabel, type AgentProposal } from '../../api/agent'
import type { StatusTone } from '../../domain/codes'
import type { AgentThread, AgentThreadDetail } from '../../api/schema'

export type ThreadKind = 'version' | 'cycle'
export interface ThreadRef { kind: ThreadKind; id: string }

export const THREAD_KIND_LABEL: Record<AgentThread['thread_kind'], string> = { VERSION: '버전', CYCLE: '회차 집계' }

export const threadRefOf = (thread: AgentThread): ThreadRef | null => {
  if (thread.thread_kind === 'CYCLE') return thread.collection_cycle_id ? { kind: 'cycle', id: thread.collection_cycle_id } : null
  return thread.document_version_id ? { kind: 'version', id: thread.document_version_id } : null
}

/** 주소의 ?thread= 값. 종류:번호. 모르는 값은 버린다. */
export const threadParam = (ref: ThreadRef): string => `${ref.kind}:${ref.id}`
export function parseThreadParam(value: string | null): ThreadRef | null {
  const match = /^(version|cycle):(.+)$/.exec(value ?? '')
  return match ? { kind: match[1] as ThreadKind, id: match[2] } : null
}

export function threadTitle(thread: AgentThread): string {
  if (thread.thread_kind === 'CYCLE') {
    const month = thread.collection_cycle_collection_month ? Number(thread.collection_cycle_collection_month.slice(5, 7)) : null
    return `${thread.collection_cycle_planning_year ?? ''}년 ${month ?? ''}월 회차 전사 집계`.replace(/\s+/g, ' ').trim()
  }
  const version = thread.document_version_version_no != null ? ` v${thread.document_version_version_no}` : ''
  return [thread.organization_name, (thread.ledger_name ?? '') + version].filter(Boolean).join(' · ')
}

/** "CellSure 부서 Agent · ORG-A" → "부서 Agent · ORG-A" */
export function agentName(raw: string | null | undefined): string {
  return raw ? raw.replace(/^CellSure\s+/, '') : 'Agent'
}

export function summarize(text: string, max: number): string {
  return text.length <= max ? text : `${text.slice(0, max - 1)}…`
}

// --- 사람 확인 4단계 ---------------------------------------------------------------------------------

export interface StageView {
  key: 'submit' | 'review' | 'revise' | 'aggregate'
  label: string
  /** 그 단계의 가장 최근 제안. 없으면 기록 없음 */
  proposal: AgentProposal | null
  /** 그 단계에 묶인 제안 수 */
  count: number
}

const time = (iso: string) => Date.parse(iso)
const isRejectConfirmed = (p: AgentProposal) =>
  p.agent_proposal_kind === 'REVIEW_DECISION' && p.agent_proposal_status === 'CONFIRMED' && p.agent_proposal_payload.decision === 'REJECT'

const latest = (items: readonly AgentProposal[]): AgentProposal | null =>
  items.reduce<AgentProposal | null>((best, p) => (best && time(best.agent_proposal_created_at) >= time(p.agent_proposal_created_at) ? best : p), null)

/**
 * U1 흐름(기획서 11.1): 소명 제출 → 승인·반려 → 보완 → 집계 검토.
 * 계약에는 "보완" 제안 종류가 없다. 확정된 반려(payload.decision = REJECT) 이후에 만든 소명 제안만 보완으로 센다.
 */
export function stagesOf(proposals: readonly AgentProposal[]): StageView[] {
  const rejectedAt = Math.max(-Infinity, ...proposals.filter(isRejectConfirmed).map((p) => time(p.agent_proposal_decided_at ?? p.agent_proposal_created_at)))
  const submits = proposals.filter((p) => p.agent_proposal_kind === 'SUBMIT_REASON')
  const revises = Number.isFinite(rejectedAt) ? submits.filter((p) => time(p.agent_proposal_created_at) > rejectedAt) : []
  const groups: Array<[StageView['key'], string, AgentProposal[]]> = [
    ['submit', '소명 제출', submits.filter((p) => !revises.includes(p))],
    ['review', '승인·반려', proposals.filter((p) => p.agent_proposal_kind === 'REVIEW_DECISION')],
    ['revise', '보완', revises],
    ['aggregate', '집계 검토', proposals.filter((p) => p.agent_proposal_kind === 'AGGREGATE_DECISION')],
  ]
  return groups.map(([key, label, items]) => ({ key, label, proposal: latest(items), count: items.length }))
}

/** 결정: 확정·보류(집계 보류 확정)·버림. 아직 결정 전이면 확인 대기. */
export function stageDecision(proposal: AgentProposal): { label: string; tone: StatusTone } {
  const status = PROPOSAL_STATUS_VIEW[proposal.agent_proposal_status]
  const hold = proposal.agent_proposal_status === 'CONFIRMED' && proposal.agent_proposal_payload.decision === 'HOLD'
  return hold ? { label: '보류', tone: 'pending' } : status
}

/** 계약 3.1: 소명 제안은 조직 담당자(정·부), 검토·집계 제안은 경영기획이 확정한다. */
export const deciderRole = (proposal: AgentProposal): string => (proposal.agent_proposal_kind === 'SUBMIT_REASON' ? '조직 담당자' : '경영기획')

// --- 감사 기록 ---------------------------------------------------------------------------------------

export interface AuditRow { key: string; at: string; actor: string; action: string; text: string }

/** 메시지와 확정·버림·실패 이벤트를 시간순으로. 같은 시각이면 메시지가 먼저. nameOf는 확정한 사람의 이름(모르면 비움). */
export function auditRows(detail: AgentThreadDetail, nameOf: (proposal: AgentProposal) => string): AuditRow[] {
  const messages = detail.messages.map((m): AuditRow => ({
    key: `m-${m.agent_message_id}`, at: m.agent_message_created_at, actor: agentName(m.agent_message_from_agent),
    action: `${m.agent_message_kind} · ${agentName(m.agent_message_to_agent)}에게`, text: m.agent_message_text,
  }))
  const decisions = detail.proposals.filter((p) => p.agent_proposal_decided_at).map((p): AuditRow => {
    const name = nameOf(p)
    const decision = p.agent_proposal_status === 'CONFIRMED' ? stageDecision(p).label : PROPOSAL_STATUS_VIEW[p.agent_proposal_status].label
    return {
      key: `d-${p.agent_proposal_id}`, at: p.agent_proposal_decided_at!, actor: name ? `${deciderRole(p)} · ${name}` : deciderRole(p),
      action: `${PROPOSAL_KIND_LABEL[p.agent_proposal_kind]} ${decision}`, text: proposalDecisionLabel(p) ?? p.agent_proposal_summary,
    }
  })
  return [...messages, ...decisions].toSorted((a, b) => time(a.at) - time(b.at) || (a.key[0] === b.key[0] ? 0 : a.key[0] === 'm' ? -1 : 1))
}
