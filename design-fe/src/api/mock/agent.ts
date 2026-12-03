// 목 서버의 Agent 제안(API-AX-02~05)·실행 요청(API-AX-07~09)·회차 마감(API-SY-05·06).
// 계약 출처: cellsure-openapi.yaml 및 BE의 PingPong 계약.
import { CYCLE_STATUS, REVIEW_ACTION, WORKFLOW } from '../../domain/codes'
import type { AgentRun, AgentRunKind, CycleWithClosing } from '../agent'
import type * as S from '../schema'
import { addReviewEvent, type Db } from './db'
import { fail, isPlanning, now, requirePlanning, type Ctx, type Route } from './context'
import { gapsOf } from './engine'
import { hasUnapprovedTargets, openNextCycle, requireCycleWritable, requireLatestClosedForReopen } from './cycleGuards'

const ID = '([^/]+)'
const MESSAGE_MAX = 2000
const REASON_MAX = 500
const CYCLE_CLOSED = '마감된 회차입니다'

const nextKey = (prefix: string, existing: readonly string[]): string => {
  let n = existing.length + 1
  while (existing.includes(`${prefix}-${n}`)) n += 1
  return `${prefix}-${n}`
}

// --- 권한·조회 ---------------------------------------------------------------------------------------

function versionOfProposal(db: Db, proposal: S.AgentProposal): S.Version | undefined {
  return db.versions.find((v) => v.document_version_id === proposal.document_version_id)
}

/** 계약 3.1: 소명 제안은 그 버전 조직의 활성 정·부, 검토·집계 제안은 경영기획이 볼 수 있고 확정할 수 있다. */
export function canDecide(db: Db, me: S.User, proposal: S.AgentProposal): boolean {
  if (proposal.agent_proposal_kind !== 'SUBMIT_REASON') return isPlanning(me)
  const version = versionOfProposal(db, proposal)
  const ledger = version && db.ledgers.find((l) => l.ledger_id === version.ledger_id)
  return !!ledger && db.memberships.some((m) => m.app_user_id === me.app_user_id && m.organization_id === ledger.organization_id && m.organization_member_active)
}

function decidable({ db, me, params }: Ctx): S.AgentProposal {
  const proposal = db.agentProposals.find((p) => p.agent_proposal_id === params[0])
  if (!proposal || !canDecide(db, me, proposal)) return fail(404, 'NOT_FOUND', '제안을 찾을 수 없습니다.')
  return proposal
}

function listProposals({ db, me, query }: Ctx): S.AgentProposal[] {
  const scope = query.get('scope') ?? 'mine'
  if (scope !== 'mine' && scope !== 'team') fail(400, 'INVALID_REQUEST', 'scope는 mine 또는 team이어야 합니다.')
  const status = query.get('status')
  return db.agentProposals
    .filter((p) => (scope === 'mine' ? p.owner_app_user_id === me.app_user_id : canDecide(db, me, p)) && (!status || p.agent_proposal_status === status))
    .toSorted((a, b) => Date.parse(b.agent_proposal_created_at) - Date.parse(a.agent_proposal_created_at))
}

function cycleOfVersion(db: Db, versionId: string | null): CycleWithClosing | undefined {
  const target = db.targets.find((t) => db.versions.some((v) => v.document_version_id === versionId && v.cycle_target_id === t.cycle_target_id))
  return db.cycles.find((c) => c.collection_cycle_id === target?.collection_cycle_id)
}

// --- 회차 마감·재개(API-SY-05·06) ---------------------------------------------------------------------

function auditCycle(db: Db, me: S.User, action: string, cycleId: string): void {
  db.auditEvents = [{ audit_event_id: nextKey('audit', db.auditEvents.map((e) => e.audit_event_id)), app_user_id: me.app_user_id, audit_event_action: action, audit_event_target_type: 'COLLECTION_CYCLE', audit_event_target_key: cycleId, audit_event_redacted_detail: null, audit_event_occurred_at: now() }, ...db.auditEvents]
}

function setCycleStatus(db: Db, cycle: CycleWithClosing, me: S.User, closing: boolean): CycleWithClosing {
  const next: CycleWithClosing = {
    ...cycle, collection_cycle_status: closing ? CYCLE_STATUS.CLOSED : CYCLE_STATUS.OPEN, collection_cycle_closed_at: closing ? now() : null,
    closed_by_app_user_id: closing ? me.app_user_id : null, collection_cycle_updated_at: now(), collection_cycle_row_version: cycle.collection_cycle_row_version + 1,
  }
  db.cycles = db.cycles.map((c) => (c.collection_cycle_id === cycle.collection_cycle_id ? next : c))
  auditCycle(db, me, closing ? 'CYCLE_CLOSED' : 'CYCLE_REOPENED', cycle.collection_cycle_id)
  if (closing) {
    const opened = openNextCycle(db, cycle)
    if (opened) auditCycle(db, me, 'CYCLE_OPENED', opened.collection_cycle_id)
  }
  return next
}

function changeCycle(ctx: Ctx, closing: boolean): CycleWithClosing {
  requirePlanning(ctx)
  const cycle = ctx.db.cycles.find((c) => c.collection_cycle_id === ctx.params[0]) ?? fail(404, 'NOT_FOUND', '회차를 찾을 수 없습니다.')
  const reason = String(ctx.json.reason ?? '').trim()
  if (reason.length < 1 || reason.length > REASON_MAX) fail(400, 'INVALID_REQUEST', `사유는 1자 이상 ${REASON_MAX}자 이하로 적으세요.`)
  if (ctx.json.collection_cycle_row_version !== cycle.collection_cycle_row_version) fail(409, 'CONFLICT', '다른 사람이 먼저 바꿨습니다. 새로 고친 뒤 다시 확인하세요.')
  const isClosed = cycle.collection_cycle_status === CYCLE_STATUS.CLOSED
  if (closing === isClosed) fail(409, 'CONFLICT', closing ? CYCLE_CLOSED : '이미 열려 있는 회차입니다.', undefined, closing ? 'CYCLE_CLOSED' : undefined)
  if (closing) {
    requireCycleWritable(ctx.db, cycle)
    if (hasUnapprovedTargets(ctx.db, cycle.collection_cycle_id)) fail(409, 'CONFLICT', '미제출·미승인 대상이 있어 마감할 수 없습니다.')
  } else {
    requireLatestClosedForReopen(ctx.db, cycle)
  }
  return setCycleStatus(ctx.db, cycle, ctx.me, closing)
}

// --- 제안 확정·버리기(API-AX-04·05) -------------------------------------------------------------------

type Execution = { status: 'CONFIRMED' | 'FAILED'; result: Record<string, unknown> }
const failed = (error: string, message: string): Execution => ({ status: 'FAILED', result: { error, message } })

function executeReview(db: Db, me: S.User, proposal: S.AgentProposal, content: string): Execution {
  const version = versionOfProposal(db, proposal)
  if (!version) return failed('NOT_FOUND', '버전을 찾을 수 없습니다.')
  if (cycleOfVersion(db, version.document_version_id)?.collection_cycle_status === CYCLE_STATUS.CLOSED) return failed('CYCLE_CLOSED', CYCLE_CLOSED)
  if (version.app_user_id === me.app_user_id) return failed('SELF_REVIEW_FORBIDDEN', '올린 사람은 승인·반려할 수 없습니다. 다른 경영기획 담당자가 처리합니다.')
  if (version.document_version_workflow_status !== WORKFLOW.PENDING) return failed('CONFLICT', '검토 대기 상태의 버전만 승인·반려할 수 있습니다.')
  try {
    const cycle = cycleOfVersion(db, version.document_version_id)
    if (cycle) requireCycleWritable(db, cycle)
  } catch (error) { return failed('CONFLICT', (error as Error).message) }
  const approve = proposal.agent_proposal_payload.decision !== 'REJECT'
  addReviewEvent(db, {
    versionId: version.document_version_id, action: approve ? REVIEW_ACTION.APPROVE : REVIEW_ACTION.REJECT, toStatus: approve ? WORKFLOW.APPROVED : WORKFLOW.REJECTED,
    actorId: me.app_user_id, at: now(), comment: approve ? null : content,
  })
  return { status: 'CONFIRMED', result: { document_version_workflow_status: approve ? WORKFLOW.APPROVED : WORKFLOW.REJECTED } }
}

function executeAggregate(db: Db, me: S.User, proposal: S.AgentProposal): Execution {
  if (proposal.agent_proposal_payload.decision !== 'CONFIRM') return { status: 'CONFIRMED', result: { recorded_only: true } }
  const cycle = db.cycles.find((c) => c.collection_cycle_id === proposal.collection_cycle_id)
  if (!cycle) return failed('NOT_FOUND', '회차를 찾을 수 없습니다.')
  if (cycle.collection_cycle_status === CYCLE_STATUS.CLOSED) return failed('CONFLICT', CYCLE_CLOSED)
  try { requireCycleWritable(db, cycle) } catch (error) { return failed('CONFLICT', (error as Error).message) }
  if (hasUnapprovedTargets(db, cycle.collection_cycle_id)) return failed('CONFLICT', '확정을 막는 제출 대상이 있습니다. 현재 제출 상태를 확인해 주세요.')
  setCycleStatus(db, cycle, me, true)
  return { status: 'CONFIRMED', result: { collection_cycle_id: cycle.collection_cycle_id, collection_cycle_status: CYCLE_STATUS.CLOSED } }
}

function execute(db: Db, me: S.User, proposal: S.AgentProposal, content: string): Execution {
  if (proposal.agent_proposal_kind === 'AGGREGATE_DECISION') return executeAggregate(db, me, proposal)
  if (proposal.agent_proposal_kind === 'REVIEW_DECISION') return executeReview(db, me, proposal, content)
  const version = versionOfProposal(db, proposal)
  if (!version) return failed('NOT_FOUND', '버전을 찾을 수 없습니다.')
  if (cycleOfVersion(db, version.document_version_id)?.collection_cycle_status === CYCLE_STATUS.CLOSED) return failed('CYCLE_CLOSED', CYCLE_CLOSED)
  return { status: 'CONFIRMED', result: { document_version_workflow_status: version.document_version_workflow_status } }
}

/** 처리할 수 있는 제안인지: 이미 처리됐거나 행 버전이 어긋나면 409. */
function requirePending(ctx: Ctx): S.AgentProposal {
  const proposal = decidable(ctx)
  if (proposal.agent_proposal_status !== 'PENDING') fail(409, 'CONFLICT', '이미 처리된 제안입니다.')
  const rowVersion = ctx.json.agent_proposal_row_version
  if (rowVersion != null && rowVersion !== proposal.agent_proposal_row_version) fail(409, 'CONFLICT', '다른 사람이 먼저 처리했거나 내용이 바뀌었습니다. 새로 고친 뒤 다시 확인하세요.')
  return proposal
}

function settle(db: Db, me: S.User, proposal: S.AgentProposal, patch: Partial<S.AgentProposal>): S.AgentProposal {
  const next: S.AgentProposal = { ...proposal, ...patch, agent_proposal_decided_at: now(), decided_by_app_user_id: me.app_user_id, agent_proposal_row_version: proposal.agent_proposal_row_version + 1 }
  db.agentProposals = db.agentProposals.map((p) => (p.agent_proposal_id === proposal.agent_proposal_id ? next : p))
  return next
}

function confirm(ctx: Ctx): S.AgentProposal {
  const proposal = requirePending(ctx)
  const edited = ctx.json.final_content
  if (edited != null && String(edited).trim() === '') fail(400, 'INVALID_REQUEST', '고친 본문이 비어 있습니다.')
  const payload = edited == null ? null : { ...proposal.agent_proposal_payload, content: String(edited) }
  const content = String((payload ?? proposal.agent_proposal_payload).content ?? '')
  const { status, result } = execute(ctx.db, ctx.me, proposal, content)
  return settle(ctx.db, ctx.me, proposal, { agent_proposal_status: status, agent_proposal_result: result, agent_proposal_final_payload: payload })
}

function discard(ctx: Ctx): S.AgentProposal {
  return settle(ctx.db, ctx.me, requirePending(ctx), { agent_proposal_status: 'DISCARDED' })
}

// --- 실행 요청(API-AX-07~09) ---------------------------------------------------------------------------

const KIND_ROLE: Record<AgentRunKind, 'org' | 'planning' | null> = { DRAFT_REASON: 'org', REVISE_REASON: 'org', REVIEW_REASONS: 'planning', REVIEW_AGGREGATE: 'planning', ASK: null }
const KIND_TARGET: Record<AgentRunKind, 'version' | 'cycle' | null> = { DRAFT_REASON: 'version', REVISE_REASON: 'version', REVIEW_REASONS: 'version', REVIEW_AGGREGATE: 'cycle', ASK: null }

function parseRunInput(json: Record<string, unknown>): { kind: AgentRunKind; message: string; versionId: string | null; cycleId: string | null; parentId: string | null } {
  const kind = json.agent_run_kind
  if (typeof kind !== 'string' || !(kind in KIND_ROLE)) return fail(400, 'INVALID_REQUEST', '요청 종류가 올바르지 않습니다.')
  const message = String(json.message ?? '')
  if (message.trim().length < 1 || message.length > MESSAGE_MAX) fail(400, 'INVALID_REQUEST', `메시지는 1자 이상 ${MESSAGE_MAX}자 이하로 적으세요.`)
  const id = (value: unknown) => (typeof value === 'string' && value !== '' ? value : null)
  return { kind: kind as AgentRunKind, message, versionId: id(json.document_version_id), cycleId: id(json.collection_cycle_id), parentId: id(json.parent_agent_run_id) }
}

function createRun(ctx: Ctx): AgentRun {
  const { db, me } = ctx
  const input = parseRunInput(ctx.json)
  const needs = KIND_ROLE[input.kind]
  if ((needs === 'planning' && !isPlanning(me)) || (needs === 'org' && isPlanning(me))) fail(403, 'FORBIDDEN', needs === 'org' ? '소명 작성은 담당 조직의 정·부만 요청할 수 있습니다.' : '검토 요청은 경영기획만 할 수 있습니다.')
  const target = KIND_TARGET[input.kind]
  if (target === 'version' && !input.versionId) fail(400, 'INVALID_REQUEST', '대상 버전을 고르세요.')
  if (target === 'cycle' && !input.cycleId) fail(400, 'INVALID_REQUEST', '대상 회차를 고르세요.')
  const version = input.versionId ? db.versions.find((v) => v.document_version_id === input.versionId) : undefined
  const ledger = version && db.ledgers.find((l) => l.ledger_id === version.ledger_id)
  const visible = !!ledger && (isPlanning(me) || db.memberships.some((m) => m.app_user_id === me.app_user_id && m.organization_id === ledger.organization_id && m.organization_member_active))
  if (input.versionId && !visible) fail(404, 'NOT_FOUND', '버전을 찾을 수 없습니다.')
  const cycle = input.cycleId ? db.cycles.find((c) => c.collection_cycle_id === input.cycleId) ?? fail(404, 'NOT_FOUND', '회차를 찾을 수 없습니다.') : cycleOfVersion(db, input.versionId)
  if (input.parentId && !db.agentRuns.some((r) => r.agent_run_id === input.parentId && r.requester_app_user_id === me.app_user_id)) fail(404, 'NOT_FOUND', '이어 묻을 대화를 찾을 수 없습니다.')
  if (target && cycle?.collection_cycle_status === CYCLE_STATUS.CLOSED) fail(409, 'CONFLICT', CYCLE_CLOSED, undefined, 'CYCLE_CLOSED')
  const run: AgentRun = {
    agent_run_id: nextKey('agent-run', db.agentRuns.map((r) => r.agent_run_id)), agent_run_kind: input.kind, agent_run_status: 'PENDING', requester_app_user_id: me.app_user_id,
    document_version_id: input.versionId, collection_cycle_id: input.cycleId, parent_agent_run_id: input.parentId, agent_run_message: input.message,
    agent_run_reply_text: null, agent_proposal_ids: [], agent_run_error_code: null, agent_run_error_message: null, agent_run_attempt_count: 0,
    agent_run_created_at: now(), agent_run_finished_at: null, agent_run_row_version: 1,
  }
  db.agentRuns = [...db.agentRuns, run]
  return run
}

function ownRun({ db, me, params }: Ctx): AgentRun {
  return db.agentRuns.find((r) => r.agent_run_id === params[0] && r.requester_app_user_id === me.app_user_id) ?? fail(404, 'NOT_FOUND', '실행 요청을 찾을 수 없습니다.')
}

const REPLY: Record<AgentRunKind, string> = {
  DRAFT_REASON: '소명 초안을 만들었습니다. 제안을 열어 본문을 고친 뒤 확정하세요.',
  REVISE_REASON: '요청한 방향으로 소명을 고쳐 썼습니다. 제안을 열어 확인하세요.',
  REVIEW_REASONS: '소명을 검토했습니다. 검토 제안의 근거를 확인한 뒤 확정하세요.',
  REVIEW_AGGREGATE: '집계를 검토했습니다. 확정하면 회차가 마감됩니다.',
  ASK: '질문에 답했습니다. 숫자는 DB 조회 결과만 인용합니다(목 서버의 합성 답변).',
}
const PROPOSAL_KIND = { DRAFT_REASON: 'SUBMIT_REASON', REVISE_REASON: 'SUBMIT_REASON', REVIEW_REASONS: 'REVIEW_DECISION', REVIEW_AGGREGATE: 'AGGREGATE_DECISION' } as const

function proposalFromRun(db: Db, run: AgentRun): S.AgentProposal | null {
  const kind = run.agent_run_kind === 'ASK' ? null : PROPOSAL_KIND[run.agent_run_kind]
  if (!kind) return null
  const version = db.versions.find((v) => v.document_version_id === run.document_version_id)
  const payload: Record<string, unknown> =
    kind === 'SUBMIT_REASON' ? { document_version_id: run.document_version_id, content: '(목) 요청하신 내용을 반영한 소명 초안입니다.', gap_cell_ids: version ? gapsOf(db, version).gaps.slice(0, 2).map((g) => g.gap_cell_id) : [] }
    : kind === 'REVIEW_DECISION' ? { document_version_id: run.document_version_id, decision: 'APPROVE', content: '(목) 소명이 금액과 방향에 맞아 승인을 제안합니다.', criteria: { amount_match: { met: true, evidence: ['(목) 갭 금액과 소명 금액 일치'] }, all_gaps_linked: false } }
    : run.collection_cycle_id && hasUnapprovedTargets(db, run.collection_cycle_id)
      ? { collection_cycle_id: run.collection_cycle_id, decision: 'HOLD', content: '(목) 확정을 막는 제출이 있어 보류를 제안합니다.' }
      : { collection_cycle_id: run.collection_cycle_id, decision: 'CONFIRM', content: '(목) 승인 대기 제출이 없어 집계 확정을 제안합니다.' }
  return {
    agent_proposal_id: nextKey('prop', db.agentProposals.map((p) => p.agent_proposal_id)), agent_proposal_kind: kind, agent_proposal_status: 'PENDING', owner_app_user_id: run.requester_app_user_id,
    agent_proposal_proposed_by: 'ax/agent', agent_proposal_summary: `${REPLY[run.agent_run_kind].split('.')[0]}(요청 ${run.agent_run_id})`, document_version_id: run.document_version_id, collection_cycle_id: run.collection_cycle_id,
    agent_proposal_payload: payload, agent_proposal_final_payload: null, agent_proposal_result: null, agent_proposal_created_at: now(), agent_proposal_decided_at: null, decided_by_app_user_id: null, agent_proposal_row_version: 1,
  }
}

/** 회차에서 출처로 인용할 소명: 제출 대상의 최신 버전에 달린 첫 소명(경영기획 회차 소명 목록과 같은 기준). */
export function citedReason(db: Db, cycleId: string): S.Reason | undefined {
  const latest = new Set(db.targets.filter((t) => t.collection_cycle_id === cycleId)
    .map((t) => db.versions.filter((v) => v.cycle_target_id === t.cycle_target_id).at(-1)?.document_version_id))
  return db.reasons.find((r) => latest.has(r.document_version_id))
}

/**
 * 질문에 "출처"가 있으면 분석 QnA(ai-data/analysis qna/service.py, #715)의 출처 형식으로 답한다(각주·파일명 표시 시험용).
 * 원장 수치 [DATA-nn] 줄, 길이 상한 생략 줄 `[DATA] 외 M건`, 소명 인용 [REF-nn] 줄(끝에 근거 ID) 순이다. 승인본은 라벨이 없다.
 */
export function askWithSources(db: Db, cycleId: string): string {
  const reason = citedReason(db, cycleId)
  const docId = (account: string) => (reason ? ` · 근거 ID reason-${reason.gap_reason_id}-${account}` : '')
  return [
    '지급수수료는 12억원입니다 [REF-01]. 광고선전비 집행은 당겨졌습니다 [REF-02].',
    '',
    '출처',
    '[DATA-01] ORG-A · 2026-04 · 지급수수료(5100)',
    '[DATA-02] [미승인] ORG-A · 2026-04 · 광고선전비(5200)',
    '[DATA] 외 3건',
    `[REF-01] ORG-A · 2026-04 · 지급수수료(5100) — "수수료율이 올랐습니다."${docId('지급수수료')}`,
    `[REF-02] ORG-A · 2026-04 · 광고선전비(5200) — "집행 시점이 당겨졌습니다."${docId('광고선전비')}`,
  ].join('\n')
}

/** 회차 없이 물으면 AX처럼 열린 회차 중 가장 늦은 회차로 답한다. */
const latestOpenCycleId = (db: Db): string => [...db.cycles].filter((c) => c.collection_cycle_status === CYCLE_STATUS.OPEN)
  .sort((a, b) => a.collection_cycle_collection_month.localeCompare(b.collection_cycle_collection_month)).at(-1)?.collection_cycle_id ?? ''

const replyFor = (db: Db, run: AgentRun): string => (run.agent_run_kind === 'ASK' && run.agent_run_message?.includes('출처')
  ? askWithSources(db, run.collection_cycle_id ?? latestOpenCycleId(db))
  : REPLY[run.agent_run_kind])

/** 조회할 때마다 한 단계씩 진행한다: 대기 → 작성 중 → 끝. 메시지에 "실패"가 있으면 실패로 끝난다(오류 화면 시험용). */
function advance(db: Db, run: AgentRun): AgentRun {
  if (run.agent_run_status === 'SUCCEEDED' || run.agent_run_status === 'FAILED') return run
  let next: AgentRun
  if (run.agent_run_status === 'PENDING') {
    next = { ...run, agent_run_status: 'RUNNING', agent_run_attempt_count: run.agent_run_attempt_count + 1 }
  } else if (run.agent_run_message?.includes('실패')) {
    next = { ...run, agent_run_status: 'FAILED', agent_run_error_code: 'AGENT_UNAVAILABLE', agent_run_error_message: 'Agent가 응답하지 못했습니다. 잠시 뒤 다시 요청하세요.', agent_run_finished_at: now() }
  } else {
    const proposal = proposalFromRun(db, run)
    if (proposal) db.agentProposals = [...db.agentProposals, proposal]
    next = { ...run, agent_run_status: 'SUCCEEDED', agent_run_reply_text: replyFor(db, run), agent_proposal_ids: proposal ? [proposal.agent_proposal_id] : [], agent_run_finished_at: now() }
  }
  next = { ...next, agent_run_row_version: run.agent_run_row_version + 1 }
  db.agentRuns = db.agentRuns.map((r) => (r.agent_run_id === run.agent_run_id ? next : r))
  return next
}

export const agentRoutes: Route[] = [
  ['GET', /^\/agent-proposals$/, listProposals],
  ['GET', new RegExp(`^/agent-proposals/${ID}$`), decidable],
  ['POST', new RegExp(`^/agent-proposals/${ID}/confirm$`), confirm],
  ['POST', new RegExp(`^/agent-proposals/${ID}/discard$`), discard],
  ['POST', /^\/agent-runs$/, createRun, 201],
  ['GET', /^\/agent-runs$/, ({ db, me, query }) => db.agentRuns.filter((r) => r.requester_app_user_id === me.app_user_id && (!query.get('status') || r.agent_run_status === query.get('status'))).toReversed()],
  ['GET', new RegExp(`^/agent-runs/${ID}$`), (ctx) => advance(ctx.db, ownRun(ctx))],
  ['POST', new RegExp(`^/cycles/${ID}/close$`), (ctx) => changeCycle(ctx, true)],
  ['POST', new RegExp(`^/cycles/${ID}/reopen$`), (ctx) => changeCycle(ctx, false)],
]

// --- 시드 ----------------------------------------------------------------------------------------------

/** 시연 흐름: ORG-A 소명 초안(정·부 확정), 경영기획의 검토·집계 제안. 버전은 ORG-A v3(검토 대기)이다. */
export function seedAgentProposals(db: Db, versionId: string, cycleId: string, at: (day: string, time: string) => string): void {
  const version = db.versions.find((v) => v.document_version_id === versionId)!
  const gapIds = gapsOf(db, version).gaps.slice(0, 2).map((g) => g.gap_cell_id)
  const base = { agent_proposal_status: 'PENDING', agent_proposal_final_payload: null, agent_proposal_result: null, agent_proposal_decided_at: null, decided_by_app_user_id: null, agent_proposal_row_version: 1 } as const
  db.agentProposals = [
    {
      ...base, agent_proposal_id: 'prop-seed-1', agent_proposal_kind: 'SUBMIT_REASON', owner_app_user_id: 'u-a1', agent_proposal_proposed_by: 'ax/agent', agent_proposal_summary: 'ORG-A 지급수수료·광고선전비 갭 소명 초안',
      document_version_id: versionId, collection_cycle_id: null, agent_proposal_created_at: at('09', '09:00'),
      agent_proposal_payload: {
        document_version_id: versionId, gap_cell_ids: gapIds,
        content: '지급수수료는 수수료율 변경으로 5월 추정이 60천원 늘었습니다. 변경은 하반기에도 이어져 연간 계획에 반영이 필요합니다. 광고선전비는 일회성 캠페인으로 5월에만 증가했습니다.',
        basis: [
          { item: 'cause', quote: '수수료율 변경(예시)', account: '지급수수료' },
          { item: 'persistence', quote: '하반기에도 이어짐', account: '지급수수료' },
          { item: 'plan_impact', quote: '연간 계획 반영 필요', account: '지급수수료' },
        ],
      },
    },
    {
      ...base, agent_proposal_id: 'prop-seed-2', agent_proposal_kind: 'REVIEW_DECISION', owner_app_user_id: 'u-p1', agent_proposal_proposed_by: 'ax/agent', agent_proposal_summary: 'ORG-A v3 소명 검토: 승인 제안',
      document_version_id: versionId, collection_cycle_id: null, agent_proposal_created_at: at('09', '09:30'),
      agent_proposal_payload: {
        document_version_id: versionId, decision: 'APPROVE', content: '갭 금액과 소명의 방향이 맞고 원인과 지속성이 구체적으로 적혀 승인을 제안합니다.',
        criteria: { amount_match: { met: true, evidence: ['지급수수료 +60천원, 소명도 증가로 기술'] }, cause_specific: { met: true, evidence: ['수수료율 변경'] }, persistence_stated: { met: true, evidence: [] }, all_gaps_linked: false },
      },
    },
    {
      ...base, agent_proposal_id: 'prop-seed-3', agent_proposal_kind: 'AGGREGATE_DECISION', owner_app_user_id: 'u-p1', agent_proposal_proposed_by: 'ax/agent', agent_proposal_summary: '11월 회차 집계 확정 제안',
      document_version_id: null, collection_cycle_id: cycleId, agent_proposal_created_at: at('09', '10:00'),
      agent_proposal_payload: { collection_cycle_id: cycleId, decision: 'CONFIRM', content: '검토 대기 중인 소명이 없고 모든 조직의 제출이 반영되어 집계 확정을 제안합니다. 확정하면 회차가 마감됩니다.' },
    },
  ]
}
