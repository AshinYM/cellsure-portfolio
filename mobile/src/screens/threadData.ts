import type { Client } from '../api/client'
import { api } from '../api/endpoints'
import type {
  AgentMessage, AgentProposal, AgentThread, Cycle, GapCell, NotificationItem, ReasonView, ReviewEvent,
} from '../api/types'
import { threadTitle } from '../domain/thread'

export interface ThreadData {
  thread: AgentThread | null
  title: string
  versionNo: number | null
  workflowStatus: string | null
  versionRowVersion: number | null
  uploaderId: string | null
  parseRunId: string | null
  messages: AgentMessage[]
  proposals: AgentProposal[]
  gaps: GapCell[]
  reasons: ReasonView[]
  events: ReviewEvent[]
  notifications: NotificationItem[]
}

const fulfilledOr = <T, F>(result: PromiseSettledResult<T>, fallback: F): T | F =>
  result.status === 'fulfilled' ? result.value : fallback

async function loadCycleThreadData(client: Client, id: string): Promise<ThreadData> {
  const d = await api.thread(client, 'cycle', id)
  return {
    thread: d.thread,
    title: threadTitle(d.thread),
    versionNo: null,
    workflowStatus: null,
    versionRowVersion: null,
    uploaderId: null,
    parseRunId: null,
    messages: d.messages,
    proposals: d.proposals,
    gaps: [],
    reasons: [],
    events: [],
    notifications: [],
  }
}

/** 열린 회차(없으면 마지막 회차)의 제출 건에서 이 버전의 제목과 알림을 찾는다 */
async function loadSubmissionContext(client: Client, versionId: string, cycles: Cycle[] | null) {
  const none = { subTitle: null as string | null, notifications: [] as NotificationItem[] }
  if (!cycles) return none
  const activeCycle = cycles.find((c) => c.collection_cycle_status === 'OPEN') ?? cycles.at(-1)
  if (!activeCycle) return none
  const subs = await api.submissions(client, activeCycle.collection_cycle_id).catch(() => [])
  const match = subs.find((s) => s.versions.some((v) => v.document_version_id === versionId))
  if (!match) return none
  const ver = match.versions.find((v) => v.document_version_id === versionId)
  const org = match.ledger.organization_name || match.ledger.ledger_name.replace(/\s+첨부.*$/, '')
  const baseName = match.ledger.ledger_name.startsWith(org) ? match.ledger.ledger_name : `${org} · ${match.ledger.ledger_name}`
  return {
    subTitle: `${baseName}${ver ? ` v${ver.document_version_version_no}` : ''}`,
    notifications: match.notifications.filter((n) => n.document_version_id === versionId),
  }
}

async function loadVersionThreadData(client: Client, id: string): Promise<ThreadData> {
  const [threadRes, gapsRes, reasonsRes, historyRes, recRes, cyclesRes] = await Promise.allSettled([
    api.thread(client, 'version', id),
    api.gaps(client, id),
    api.reasons(client, id),
    api.reviewHistory(client, id),
    api.recognition(client, id),
    api.cycles(client),
  ])

  const threadDetail = fulfilledOr(threadRes, null)
  const gapsView = fulfilledOr(gapsRes, null)
  const recognition = fulfilledOr(recRes, null)

  if (!threadDetail && !gapsView) {
    throw threadRes.status === 'rejected' ? threadRes.reason : new Error('대화방을 불러오지 못했습니다.')
  }

  const { subTitle, notifications } = await loadSubmissionContext(client, id, fulfilledOr(cyclesRes, null))
  const ver = gapsView?.version ?? recognition?.version

  return {
    thread: threadDetail?.thread ?? null,
    title: threadDetail ? threadTitle(threadDetail.thread) : (subTitle ?? `버전 v${ver?.document_version_version_no ?? id}`),
    versionNo: threadDetail?.thread.document_version_version_no ?? ver?.document_version_version_no ?? null,
    workflowStatus: ver?.document_version_workflow_status ?? null,
    versionRowVersion: ver?.document_version_row_version ?? null,
    uploaderId: ver?.app_user_id ?? null,
    parseRunId: gapsView?.comparisons[0]?.current_parse_run_id ?? recognition?.parse_run.parse_run_id ?? null,
    messages: threadDetail?.messages ?? [],
    proposals: threadDetail?.proposals ?? [],
    gaps: gapsView?.gaps ?? [],
    reasons: fulfilledOr(reasonsRes, []),
    events: fulfilledOr(historyRes, { events: [] as ReviewEvent[] }).events,
    notifications,
  }
}

export function loadThreadData(client: Client, kind: 'version' | 'cycle', id: string): Promise<ThreadData> {
  return kind === 'cycle' ? loadCycleThreadData(client, id) : loadVersionThreadData(client, id)
}
