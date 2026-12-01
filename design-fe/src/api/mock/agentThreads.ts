// 목 서버의 Agent 대화방(API-AX-13·14). A2A 대화 기록(API-AX-12)은 AX 서비스 키 전용이라 화면에서 부르지 않고 시드로만 채운다.
import type * as S from '../schema'
import { canDecide } from './agent'
import { fail, isPlanning, type Ctx, type Route } from './context'
import type { Db } from './db'

const DEPT_AGENT = 'CellSure 부서 Agent · ORG-A'
const PLANNER_AGENT = 'CellSure 경영기획 Agent'

const messagesOf = (db: Db): S.AgentMessage[] => db.agentMessages ?? []

/** 버전 대화방은 경영기획 또는 그 조직의 활성 담당자, 회차 대화방은 경영기획만 본다(API-AX-13). */
function canSee(db: Db, me: S.User, kind: 'version' | 'cycle', id: string): boolean {
  if (isPlanning(me)) return true
  if (kind === 'cycle') return false
  const ledger = db.ledgers.find((l) => l.ledger_id === db.versions.find((v) => v.document_version_id === id)?.ledger_id)
  return !!ledger && db.memberships.some((m) => m.app_user_id === me.app_user_id && m.organization_id === ledger.organization_id && m.organization_member_active)
}

const inThread = (kind: 'version' | 'cycle', id: string) => (item: { document_version_id: string | null; collection_cycle_id: string | null }) =>
  (kind === 'version' ? item.document_version_id : item.collection_cycle_id) === id

function threadOf(db: Db, me: S.User, kind: 'version' | 'cycle', id: string): S.AgentThread {
  const mine = inThread(kind, id)
  const messages = messagesOf(db).filter(mine).toSorted((a, b) => Date.parse(a.agent_message_created_at) - Date.parse(b.agent_message_created_at))
  const last = messages.at(-1)
  const pending = db.agentProposals.filter((p) => mine(p) && p.agent_proposal_status === 'PENDING' && canDecide(db, me, p)).length
  const empty = { document_version_id: null, collection_cycle_id: null, organization_name: null, ledger_name: null, document_version_version_no: null, collection_cycle_planning_year: null, collection_cycle_collection_month: null }
  const base = { last_text: last?.agent_message_text ?? null, last_at: last?.agent_message_created_at ?? null, pending_count: pending }
  if (kind === 'cycle') {
    const cycle = db.cycles.find((c) => c.collection_cycle_id === id)
    return { ...empty, ...base, thread_kind: 'CYCLE', collection_cycle_id: id, collection_cycle_planning_year: cycle?.collection_cycle_planning_year ?? null, collection_cycle_collection_month: cycle?.collection_cycle_collection_month ?? null }
  }
  const version = db.versions.find((v) => v.document_version_id === id)
  const ledger = db.ledgers.find((l) => l.ledger_id === version?.ledger_id)
  const org = db.orgs.find((o) => o.organization_id === ledger?.organization_id)
  return {
    ...empty, ...base, thread_kind: 'VERSION', document_version_id: id, organization_name: org?.organization_name ?? null, ledger_name: ledger?.ledger_name ?? null,
    document_version_version_no: version?.document_version_version_no ?? null,
  }
}

function listThreads({ db, me }: Ctx): S.AgentThread[] {
  const keys = new Map<string, ['version' | 'cycle', string]>()
  for (const item of [...messagesOf(db), ...db.agentProposals]) {
    if (item.document_version_id) keys.set(`version:${item.document_version_id}`, ['version', item.document_version_id])
    else if (item.collection_cycle_id) keys.set(`cycle:${item.collection_cycle_id}`, ['cycle', item.collection_cycle_id])
  }
  return [...keys.values()].filter(([kind, id]) => canSee(db, me, kind, id)).map(([kind, id]) => threadOf(db, me, kind, id))
    .toSorted((a, b) => Number(b.pending_count > 0) - Number(a.pending_count > 0) || Date.parse(b.last_at ?? '') - Date.parse(a.last_at ?? '') || 0)
}

function threadDetail({ db, me, params }: Ctx): S.AgentThreadDetail {
  const [kind, id] = params
  if ((kind !== 'version' && kind !== 'cycle') || !/^[^/]+$/.test(id) || !canSee(db, me, kind, id)) return fail(404, 'NOT_FOUND', '대화방을 찾을 수 없습니다.')
  const mine = inThread(kind, id)
  const messages = messagesOf(db).filter(mine).toSorted((a, b) => Date.parse(a.agent_message_created_at) - Date.parse(b.agent_message_created_at))
  return { thread: threadOf(db, me, kind, id), messages, proposals: db.agentProposals.filter((p) => mine(p) && canDecide(db, me, p)) }
}

export const agentThreadRoutes: Route[] = [
  ['GET', /^\/agent-threads$/, listThreads],
  ['GET', /^\/agent-threads\/([^/]+)\/([^/]+)$/, threadDetail],
]

/** 시연 흐름: ORG-A v3 소명 초안 제안 → 경영기획 검토 제안, 회차 집계 제안. 시드 제안(prop-seed-1~3)에 이어 붙는다. */
export function seedAgentMessages(db: Db, versionId: string, cycleId: string, at: (day: string, time: string) => string): void {
  const base = { collection_cycle_id: null, agent_message_a2a_task_id: null }
  db.agentMessages = [
    { ...base, agent_message_id: 'msg-seed-1', document_version_id: versionId, agent_proposal_id: null, agent_message_from_agent: PLANNER_AGENT, agent_message_to_agent: DEPT_AGENT, agent_message_kind: 'REQUEST', agent_message_text: 'ORG-A v3의 갭 두 건에 소명이 필요합니다. 초안을 만들어 주세요.', agent_message_created_at: at('09', '08:50') },
    { ...base, agent_message_id: 'msg-seed-2', document_version_id: versionId, agent_proposal_id: 'prop-seed-1', agent_message_from_agent: DEPT_AGENT, agent_message_to_agent: PLANNER_AGENT, agent_message_kind: 'PROPOSAL', agent_message_text: '지급수수료·광고선전비 갭 소명 초안을 만들었습니다. 담당자 확인을 기다립니다.', agent_message_created_at: at('09', '09:00') },
    { ...base, agent_message_id: 'msg-seed-3', document_version_id: versionId, agent_proposal_id: 'prop-seed-2', agent_message_from_agent: PLANNER_AGENT, agent_message_to_agent: DEPT_AGENT, agent_message_kind: 'REVIEW', agent_message_text: '금액·방향이 맞고 원인과 지속성이 구체적이라 승인을 제안합니다.', agent_message_created_at: at('09', '09:30') },
    { ...base, agent_message_id: 'msg-seed-4', document_version_id: null, collection_cycle_id: cycleId, agent_proposal_id: 'prop-seed-3', agent_message_from_agent: PLANNER_AGENT, agent_message_to_agent: DEPT_AGENT, agent_message_kind: 'AGGREGATE', agent_message_text: '검토 대기 소명이 없어 집계 확정을 제안합니다. 확정하면 회차가 마감됩니다.', agent_message_created_at: at('09', '10:00'), agent_message_a2a_task_id: null },
  ]
}
