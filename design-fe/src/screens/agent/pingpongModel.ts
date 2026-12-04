// Agent 협업 현황(구 Ping-Pong, WBS 4.5.8·4.5.9)의 순수 규칙. 화면 코드와 떼어 시험한다. 계약: API-AX-13·14(cellsure-openapi.yaml).
import { PROPOSAL_KIND_LABEL, PROPOSAL_STATUS_VIEW, proposalDecisionLabel, type AgentProposal } from '../../api/agent'
import type { StatusTone } from '../../domain/codes'
import type { AgentMessage, AgentThread, AgentThreadDetail } from '../../api/schema'
import { ledgerLabel } from '../../domain/format'

export type ThreadKind = 'version' | 'cycle'
export interface ThreadRef { kind: ThreadKind; id: string }

export const THREAD_KIND_LABEL: Record<AgentThread['thread_kind'], string> = { VERSION: '버전', CYCLE: '회차 집계' }

const MESSAGE_KIND_LABEL: Record<string, string> = {
  REQUEST: '소명 요청',
  PROPOSAL: '소명 초안 전달',
  PROPOSAL_CREATED: '제안 생성',
  SUBMIT: '소명 초안 전달',
  REASON_SUBMITTED: '검토 요청 전달',
  REASON_SUBMITTED_DONE: '검토 의견 완료',
  REASON_SUBMITTED_FAILED: '검토 처리 실패',
  REVIEW: '검토 의견 전달',
  REASON_REJECTED: '반려 보완 요청',
  REASON_REJECTED_DONE: '보완 응답 완료',
  REASON_REJECTED_FAILED: '보완 처리 실패',
  AGGREGATE: '집계 검토 의견',
  AGGREGATE_HOLD: '집계 보류 전달',
  AGGREGATE_HOLD_DONE: '집계 보류 확인',
  HANDOFF: '사람 확인 요청',
  MESSAGE: 'Agent 전달',
}

/** 영문 agent_message_kind를 현업이 바로 읽는 한글 라벨로 바꾼다. */
export function messageKindLabel(kind: string | null | undefined): string {
  if (!kind) return 'Agent 전달'
  return MESSAGE_KIND_LABEL[kind] ?? 'Agent 전달'
}

export type AgentSpeakerRole = 'dept' | 'plan' | 'agent'

/** 발화자 이름으로 부서 Agent / 경영기획 Agent를 구분한다. */
export function agentRoleOf(raw: string | null | undefined): AgentSpeakerRole {
  const name = raw ?? ''
  if (/부서|dept/i.test(name)) return 'dept'
  if (/경영기획|기획|planner/i.test(name)) return 'plan'
  return 'agent'
}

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
  const ledger = (thread.ledger_name ? ledgerLabel(thread.ledger_name) : '') + version
  // 원장 이름이 조직 이름으로 시작하면(ORG-A_2026) 조직 이름을 두 번 쓰지 않는다.
  const org = thread.organization_name && !thread.ledger_name?.startsWith(thread.organization_name) ? thread.organization_name : null
  return [org, ledger].filter(Boolean).join(' · ')
}

/** "CellSure 부서 Agent · ORG-A" → "부서 Agent · ORG-A" */
export function agentName(raw: string | null | undefined): string {
  return raw ? raw.replace(/^CellSure\s+/, '') : 'Agent'
}

export function summarize(text: string, max: number): string {
  return text.length <= max ? text : `${text.slice(0, max - 1)}…`
}

/** 본문 속 `[확인 필요]` / `[...확인 필요...]` 빈칸 토큰을 분리한다. */
export type TextToken = { kind: 'text'; text: string } | { kind: 'blank'; text: string }
const BLANK_TOKEN = /\[[^\]]*확인 필요[^\]]*\]/g

export function splitBlankTokens(text: string): TextToken[] {
  const tokens: TextToken[] = []
  let last = 0
  for (const match of text.matchAll(BLANK_TOKEN)) {
    if (match.index > last) tokens.push({ kind: 'text', text: text.slice(last, match.index) })
    tokens.push({ kind: 'blank', text: match[0] })
    last = match.index + match[0].length
  }
  if (last < text.length) tokens.push({ kind: 'text', text: text.slice(last) })
  return tokens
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

// --- 사람이 읽는 협업 타임라인 (R3 흐름: 제안 → 확정 → 반려 → 응답) -----------------------------------

export type TimelineEntry =
  | { kind: 'message'; key: string; at: string; message: AgentMessage }
  | { kind: 'milestone'; key: string; at: string; tone: StatusTone; text: string }

function milestoneText(proposal: AgentProposal, actor: string): { tone: StatusTone; text: string } {
  const decision = proposal.agent_proposal_payload.decision
  if (proposal.agent_proposal_status === 'DISCARDED') return { tone: 'muted', text: `${actor}이 ${PROPOSAL_KIND_LABEL[proposal.agent_proposal_kind]} 제안을 버림` }
  if (proposal.agent_proposal_status === 'FAILED') return { tone: 'rejected', text: `${actor}의 ${PROPOSAL_KIND_LABEL[proposal.agent_proposal_kind]} 확정이 실행되지 못함` }
  if (proposal.agent_proposal_kind === 'SUBMIT_REASON') return { tone: 'approved', text: `${actor}이 소명 제출을 확정해 검토 요청함` }
  if (proposal.agent_proposal_kind === 'REVIEW_DECISION') {
    return decision === 'REJECT'
      ? { tone: 'rejected', text: `${actor}이 반려를 확정함 (부서 보완 단계로 전달)` }
      : { tone: 'approved', text: `${actor}이 승인을 확정함` }
  }
  return decision === 'HOLD'
    ? { tone: 'pending', text: `${actor}이 집계 보류를 확정함` }
    : { tone: 'approved', text: `${actor}이 집계 확정(회차 마감)을 확정함` }
}

/** 제안 등록, Agent 메시지, 사람의 결정을 실제 기록 시각 순으로 합친다. */
export function timelineEntries(detail: AgentThreadDetail, nameOf: (proposal: AgentProposal) => string): TimelineEntry[] {
  const messages: TimelineEntry[] = detail.messages.map((message) => ({
    kind: 'message', key: `m-${message.agent_message_id}`, at: message.agent_message_created_at, message,
  }))
  const announced = new Set(detail.messages
    .filter((message) => message.agent_message_kind === 'PROPOSAL' || message.agent_message_kind === 'PROPOSAL_CREATED')
    .map((message) => message.agent_proposal_id))
  const proposals = detail.proposals
    .filter((proposal) => !announced.has(proposal.agent_proposal_id))
    .map((proposal): TimelineEntry => ({
      kind: 'milestone', key: `p-${proposal.agent_proposal_id}`, at: proposal.agent_proposal_created_at,
      tone: 'muted', text: `${PROPOSAL_KIND_LABEL[proposal.agent_proposal_kind]} 제안 등록 · ${proposal.agent_proposal_summary}`,
    }))
  const milestones: TimelineEntry[] = detail.proposals.filter((p) => p.agent_proposal_decided_at).map((proposal) => {
    const name = nameOf(proposal)
    const actor = name ? `${deciderRole(proposal)} · ${name}` : deciderRole(proposal)
    return { kind: 'milestone', key: `d-${proposal.agent_proposal_id}`, at: proposal.agent_proposal_decided_at!, ...milestoneText(proposal, actor) }
  })
  return [...messages, ...proposals, ...milestones].toSorted((a, b) => time(a.at) - time(b.at) || (a.kind === b.kind ? 0 : a.kind === 'message' ? -1 : 1))
}

// --- 감사 기록 ---------------------------------------------------------------------------------------

export interface AuditRow { key: string; at: string; actor: string; action: string; text: string }

/** 메시지와 확정·버림·실패 이벤트를 시간순으로. 같은 시각이면 메시지가 먼저. nameOf는 확정한 사람의 이름(모르면 비움). */
export function auditRows(detail: AgentThreadDetail, nameOf: (proposal: AgentProposal) => string): AuditRow[] {
  const messages = detail.messages.map((m): AuditRow => ({
    key: `m-${m.agent_message_id}`, at: m.agent_message_created_at, actor: agentName(m.agent_message_from_agent),
    action: `${messageKindLabel(m.agent_message_kind)} · ${agentName(m.agent_message_to_agent)}에게`, text: m.agent_message_text,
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
