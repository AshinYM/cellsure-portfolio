import { ApiError, errorMessage } from './client'
import type * as S from './schema'
import { workflowView, type StatusTone } from '../domain/codes'
import { ledgerLabel } from '../domain/format'

export type AgentProposal = S.AgentProposal
export type ProposalKind = AgentProposal['agent_proposal_kind']
export type ProposalStatus = AgentProposal['agent_proposal_status']
/** API-AX-04 요청. final_content가 있으면 본문을 그 값으로 바꿔 실행한다. */
export type ProposalConfirmInput = S.AgentProposalConfirmRequest
export type ProposalDiscardInput = S.AgentProposalDiscardRequest

/** API-AX-02 scope(계약 3.1). mine = 내가 처음 받은 제안, team = 내가 확정할 수 있는 전체. */
export type ProposalScope = 'mine' | 'team'

export type AgentRun = S.AgentRun
export type AgentRunInput = S.AgentRunCreateRequest
export type AgentRunKind = AgentRun['agent_run_kind']
export type AgentRunStatus = AgentRun['agent_run_status']
export type CycleWithClosing = S.Cycle
export type CycleCloseInput = S.CycleCloseRequest

// --- 표시 ------------------------------------------------------------------------------------------

export const PROPOSAL_KIND_LABEL: Record<ProposalKind, string> = {
  SUBMIT_REASON: '소명 제출',
  REVIEW_DECISION: '소명 승인·반려',
  AGGREGATE_DECISION: '집계 확정·보류',
}

export const PROPOSAL_STATUS_VIEW: Record<ProposalStatus, { label: string; tone: StatusTone }> = {
  PENDING: { label: '확인 대기', tone: 'pending' },
  CONFIRMED: { label: '확정', tone: 'approved' },
  DISCARDED: { label: '버림', tone: 'muted' },
  FAILED: { label: '실패', tone: 'rejected' },
}

export const RUN_KIND_LABEL: Record<AgentRunKind, string> = {
  DRAFT_REASON: '소명 초안 작성',
  REVISE_REASON: '소명 고쳐 쓰기',
  REVIEW_REASONS: '소명 검토',
  REVIEW_AGGREGATE: '집계 검토',
  ASK: '질문',
}

export const RUN_STATUS_LABEL: Record<AgentRunStatus, string> = {
  PENDING: '대기 중',
  RUNNING: '작성 중',
  SUCCEEDED: '완료',
  FAILED: '실패',
}

const PLANNING_RUN_KINDS: readonly AgentRunKind[] = ['REVIEW_REASONS', 'REVIEW_AGGREGATE', 'ASK']
const ORG_RUN_KINDS: readonly AgentRunKind[] = ['DRAFT_REASON', 'REVISE_REASON', 'ASK']

/** 계약 3.3: 소명 작성은 그 조직의 정·부, 검토는 경영기획만 요청할 수 있다. 서버가 다시 막지만 화면에서 먼저 고르지 못하게 한다. */
export function runKindsFor(isPlanning: boolean): readonly AgentRunKind[] {
  return isPlanning ? PLANNING_RUN_KINDS : ORG_RUN_KINDS
}

/** 실행 종류가 요구하는 대상. 질문(ASK)은 대상이 없어도 된다. */
export function runTargetOf(kind: AgentRunKind): 'version' | 'cycle' | null {
  if (kind === 'REVIEW_AGGREGATE') return 'cycle'
  return kind === 'ASK' ? null : 'version'
}

export const isRunDone = (status: AgentRunStatus): boolean => status === 'SUCCEEDED' || status === 'FAILED'

/** 계약 3.2: 마감 회차에 쓰려 하면 409, error.details[0].reason = CYCLE_CLOSED. 이유가 없는 응답에도 대비해 문구로도 본다. */
export function isCycleClosed(error: unknown): boolean {
  return error instanceof ApiError && error.status === 409 && (error.reason === 'CYCLE_CLOSED' || error.message.includes('마감된 회차'))
}

// --- 제안 payload 읽기. payload는 자유 형식이라 모양을 믿지 않고 읽는다 ------------------------------------

type Json = Record<string, unknown>
const isRecord = (value: unknown): value is Json => typeof value === 'object' && value !== null && !Array.isArray(value)
const text = (value: unknown): string | null => (typeof value === 'string' && value !== '' ? value : null)

const DECISION_LABEL: Record<string, string> = { APPROVE: '승인', REJECT: '반려', CONFIRM: '집계 확정(회차 마감)', HOLD: '집계 보류' }

/** 검토·집계 제안이 권하는 결정. 모르는 값이면 비운다. */
export function proposalDecisionLabel(proposal: AgentProposal): string | null {
  const decision = text(proposal.agent_proposal_payload.decision)
  return (decision && DECISION_LABEL[decision]) || null
}

/**
 * 확정·버리기가 실패했을 때 사람에게 보일 문구. stale이면 다른 사람이 먼저 처리했거나 행 버전이 어긋난 것이라 화면이 다시 불러온다.
 * 마감 회차(409 CYCLE_CLOSED)는 다시 불러와도 같으므로 stale이 아니다.
 */
export function decisionMessage(error: unknown): { text: string; stale: boolean } {
  if (isCycleClosed(error)) return { text: '마감된 회차입니다. 회차를 다시 열기 전에는 쓸 수 없습니다.', stale: false }
  if (error instanceof ApiError && error.status === 409) return { text: '다른 사람이 먼저 처리했거나 내용이 바뀌었습니다. 다시 불러온 내용을 확인한 뒤 처리하세요.', stale: true }
  return { text: errorMessage(error), stale: false }
}

/** 에이전트가 처음 낸 본문(원안). */
export function proposalOriginal(proposal: AgentProposal): string {
  return text(proposal.agent_proposal_payload.content) ?? ''
}

/** 지금 유효한 본문: 사람이 고쳐 확정했으면 확정본, 아니면 원안. */
export function proposalContent(proposal: AgentProposal): string {
  return text(proposal.agent_proposal_final_payload?.content) ?? proposalOriginal(proposal)
}

export interface BasisLine { label: string; text: string }

const BASIS_ITEM_LABEL: Record<string, string> = { cause: '원인', persistence: '지속성', plan_impact: '계획 영향' }
const CRITERION_LABEL: Record<string, string> = {
  amount_match: '금액·방향 일치',
  cause_specific: '구체적인 원인',
  persistence_stated: '지속성 명시',
  plan_impact_stated: '계획 영향 명시',
  all_gaps_linked: '갭 모두 연결',
}

function submitBasis(payload: Json): BasisLine[] {
  const gapCount = Array.isArray(payload.gap_cell_ids) ? payload.gap_cell_ids.length : 0
  const items = (Array.isArray(payload.basis) ? payload.basis : []).filter(isRecord).flatMap((item) => {
    const quote = text(item.quote)
    if (!quote) return []
    const kind = text(item.item) ?? '근거'
    const account = text(item.account)
    return [{ label: (BASIS_ITEM_LABEL[kind] ?? kind) + (account ? ` · ${account}` : ''), text: quote }]
  })
  return gapCount > 0 ? [{ label: '소명 대상 갭', text: `${gapCount}건` }, ...items] : items
}

function reviewBasis(payload: Json): BasisLine[] {
  if (!isRecord(payload.criteria)) return []
  return Object.entries(payload.criteria).flatMap(([key, value]): BasisLine[] => {
    const label = CRITERION_LABEL[key] ?? key
    if (typeof value === 'boolean') return [{ label, text: value ? '충족' : '미충족' }]
    if (!isRecord(value)) return []
    const evidence = (Array.isArray(value.evidence) ? value.evidence : []).filter((e): e is string => typeof e === 'string')
    return [{ label, text: value.met === true ? ['충족', ...evidence].join(' · ') : '미충족' }]
  })
}

function aggregateBasis(payload: Json): BasisLine[] {
  return (Array.isArray(payload.blockers) ? payload.blockers : []).filter(isRecord).map((blocker) => {
    const raw = text(blocker.ledger_name)
    const name = raw && ledgerLabel(raw)
    const state = text(blocker.state)
    return { label: '확정을 막는 대상', text: name ? (state ? `${name} (${state})` : name) : '—' }
  })
}

/** 제안 상세의 "근거". 사람이 본문을 확정하기 전에 에이전트가 무엇을 근거로 삼았는지 본다. */
export function proposalBasis(proposal: AgentProposal): BasisLine[] {
  const payload = proposal.agent_proposal_payload
  if (proposal.agent_proposal_kind === 'SUBMIT_REASON') return submitBasis(payload)
  return proposal.agent_proposal_kind === 'REVIEW_DECISION' ? reviewBasis(payload) : aggregateBasis(payload)
}

/**
 * 확정 뒤 결과 문구. 실패면 서버가 남긴 이유(result.message)를 그대로 보인다.
 * 성공 결과의 키(collection_cycle_status·recorded_only·document_version_workflow_status)는 계약 3.2와 API-AX-04 설명 기준의 추정이다(BE 확인 필요).
 */
export function proposalResultLines(proposal: AgentProposal): string[] {
  const result = proposal.agent_proposal_result
  if (proposal.agent_proposal_status === 'FAILED') return [text(result?.message) ?? '실패 이유를 받지 못했습니다.']
  if (proposal.agent_proposal_status !== 'CONFIRMED' || !result) return []
  const lines: string[] = []
  if (result.collection_cycle_status === 'CLOSED') lines.push('회차가 마감되었습니다. 이 회차에는 더 쓸 수 없습니다.')
  else if (result.recorded_only === true) lines.push('결정만 기록했습니다. 회차 상태는 바뀌지 않았습니다.')
  const versionStatus = text(result.document_version_workflow_status)
  if (versionStatus) lines.push(`버전 상태: ${workflowView(versionStatus).label}`)
  return lines
}
