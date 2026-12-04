import type { AgentMessage, AgentProposal, AgentThread, GapCell, ProposalPayload, Submission } from '../api/types'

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

const MESSAGE_KIND_LABELS: Record<string, string> = {
  REASON_SUBMITTED: '소명 제출',
  REASON_SUBMITTED_DONE: '검토 의견 완료',
  REASON_SUBMITTED_FAILED: '검토 요청 실패',
  REASON_REJECTED: '반려 · 보완 요청',
  REASON_REJECTED_DONE: '보완 초안 완료',
  REASON_REJECTED_FAILED: '보완 요청 실패',
  AGGREGATE_HOLD: '집계 보류 알림',
  AGGREGATE_HOLD_DONE: '집계 보류 확인',
  AGGREGATE_HOLD_FAILED: '집계 보류 실패',
  REVISION_DRAFT_READY: '보완 초안 준비',
  PROPOSAL_CREATED: '확인 제안 생성',
  HANDOFF: '담당자 확인 요청',
  PING: 'Ping 알림',
  REMINDER: '마감 리마인드',
  REJECTED: '반려 알림',
  REVIEW_REQUESTED: '검토 요청',
  GAP_PING: '갭 확인 Ping',
  GAP_REMINDER: '소명 마감 알림',
  AGENT_PROPOSAL: 'Agent 제안',
  SUBMIT: '검토 요청',
  APPROVE: '승인',
  REJECT: '반려',
  REVOKE: '승인 철회',
  MESSAGE: '안내 메시지',
}

/** 영문 agent_message_kind / 알림 / 검토 코드를 한글 라벨로 변환한다 */
export function messageKindLabel(kind: string | null | undefined): string {
  if (!kind) return 'Agent 알림'
  const mapped = MESSAGE_KIND_LABELS[kind]
  if (mapped) return mapped
  if (kind.endsWith('_DONE')) return '처리 완료'
  if (kind.endsWith('_FAILED')) return '처리 실패'
  return 'Agent 알림'
}

export interface ProgressStep {
  step: 1 | 2 | 3 | 4
  label: string
  steps: readonly string[]
  completed?: boolean
}

const VERSION_STEPS = ['소명 초안', '부서 소명 확정', '기획 검토', '최종 판단'] as const
const CYCLE_STEPS = ['집계 확인', '보류·조정', '기획 검토', '최종 마감'] as const

/** 대화방·제출 건의 현재 진행 단계(1~4)를 계산한다 */
export function threadProgressStep(opts: {
  kind: 'version' | 'cycle'
  workflowStatus: string | null
  proposals: readonly AgentProposal[]
  hasSubmitEvent: boolean
  unexplainedCount: number
}): ProgressStep {
  const pending = opts.proposals.filter((p) => p.agent_proposal_status === 'PENDING')
  if (opts.kind === 'cycle') {
    const confirmed = opts.proposals.some((p) => p.agent_proposal_status === 'CONFIRMED' && p.agent_proposal_payload.decision === 'CONFIRM')
    if (confirmed) return { step: 4, label: '4단계 · 집계 마감 확정', steps: CYCLE_STEPS, completed: true }
    if (pending.some((p) => p.agent_proposal_kind === 'AGGREGATE_DECISION')) {
      return { step: 3, label: '3단계 · 집계 판단 대기', steps: CYCLE_STEPS }
    }
    return { step: 2, label: '2단계 · 보류·조정 확인', steps: CYCLE_STEPS }
  }
  if (opts.workflowStatus === 'APPROVED') return { step: 4, label: '4단계 · 최종 승인 완료', steps: VERSION_STEPS, completed: true }
  if (opts.workflowStatus === 'REJECTED') return { step: 2, label: '2단계 · 반려 보완 필요', steps: VERSION_STEPS }
  if (pending.some((p) => p.agent_proposal_kind === 'REVIEW_DECISION')) {
    return { step: 3, label: '3단계 · 경영기획 검토', steps: VERSION_STEPS }
  }
  if (pending.some((p) => p.agent_proposal_kind === 'SUBMIT_REASON')) {
    return { step: 2, label: '2단계 · 내 소명 확정', steps: VERSION_STEPS }
  }
  if (opts.hasSubmitEvent || (opts.workflowStatus === 'PENDING_REVIEW' && opts.unexplainedCount === 0)) {
    return { step: 3, label: '3단계 · 경영기획 검토', steps: VERSION_STEPS }
  }
  return { step: 1, label: '1단계 · 소명 작성 필요', steps: VERSION_STEPS }
}

export interface PlaceholderMatch {
  token: string
  start: number
  end: number
}

/** 초안 안의 [확인 필요] 등 대괄호 빈칸 위치를 찾는다(M-04 커서 점프용) */
export function findPlaceholders(text: string): PlaceholderMatch[] {
  const out: PlaceholderMatch[] = []
  const re = /\[[^\]\n]{1,20}\]/g
  let m: RegExpExecArray | null
  while ((m = re.exec(text)) !== null) {
    out.push({ token: m[0], start: m.index, end: m.index + m[0].length })
  }
  return out
}

export interface ParsedGapCell {
  id: string
  sheet: string
  accountKey: string
  periodLabel: string
  deltaNumber: number | null
  deltaText: string
  rateText: string
  changeKind: string
}

/** BE GapCell의 match_key와 증감 값을 화면용으로 정리한다 */
export function parseGapCell(cell: GapCell): ParsedGapCell {
  const parts = cell.gap_cell_match_key.split('|')
  const sheet = parts[0] ?? ''
  const accountKey = parts[2] || parts[3] || '계정'
  const datePart = parts.find((p) => /^\d{4}-\d{2}/.test(p)) ?? ''
  const periodLabel = datePart ? datePart.slice(0, 7) : ''
  const deltaNum = cell.gap_cell_delta_value != null && cell.gap_cell_delta_value !== '' ? Number(cell.gap_cell_delta_value) : null
  const validDelta = deltaNum != null && Number.isFinite(deltaNum) ? deltaNum : null
  const deltaText = validDelta == null
    ? '—'
    : `${validDelta > 0 ? '+' : ''}${Math.round(validDelta).toLocaleString('ko-KR')}천원`
  const rateNum = cell.gap_cell_delta_rate != null && cell.gap_cell_delta_rate !== '' ? Number(cell.gap_cell_delta_rate) : null
  const rateText = rateNum != null && Number.isFinite(rateNum)
    ? `${rateNum > 0 ? '+' : ''}${(rateNum * 100).toFixed(1)}%`
    : ''
  return { id: cell.gap_cell_id, sheet, accountKey, periodLabel, deltaNumber: validDelta, deltaText, rateText, changeKind: cell.gap_cell_change_kind }
}

/** 기준 초과 갭 목록의 핵심 차이 금액 범위(천원)를 한 줄로 요약한다 */
export function gapDeltaSummary(cells: readonly GapCell[]): string | null {
  const nums = cells
    .map((c) => (c.gap_cell_delta_value != null && c.gap_cell_delta_value !== '' ? Number(c.gap_cell_delta_value) : NaN))
    .filter((n) => Number.isFinite(n))
  if (nums.length === 0) return null
  const fmt = (n: number) => `${n > 0 ? '+' : ''}${Math.round(n).toLocaleString('ko-KR')}천원`
  if (nums.length === 1) return `차이 ${fmt(nums[0])}`
  const min = Math.min(...nums)
  const max = Math.max(...nums)
  if (min === max) return `차이 ${fmt(max)}`
  return `차이 ${fmt(min)} ~ ${fmt(max)}`
}

export type InboxFilter = 'all' | 'pending' | 'reason' | 'review' | 'ping'
export type InboxTag = { label: string; tone: 'warn' | 'ok' | 'neutral' }

export interface InboxItem {
  key: string
  kind: 'version' | 'cycle'
  path: string
  title: string
  badge: string
  lastText: string
  lastAt: string | null
  pendingCount: number
  categories: Set<Exclude<InboxFilter, 'all'>>
  tags: InboxTag[]
}

function daysLeftTag(dueAt: string | null | undefined, now: Date): InboxTag | null {
  if (!dueAt) return null
  const due = Date.parse(dueAt)
  if (!Number.isFinite(due)) return null
  const diffDays = Math.ceil((due - now.getTime()) / 86_400_000)
  if (diffDays < 0) return { label: '마감 지남', tone: 'warn' }
  if (diffDays <= 7) return { label: `마감 D-${diffDays}`, tone: 'warn' }
  return null
}

/** AgentThread 목록과 회차 Submission(Ping·반려·소명·승인) 목록을 하나의 모바일 목록으로 합친다 */
export function buildInboxItems(opts: {
  threads: readonly AgentThread[]
  submissions: readonly Submission[]
  role: string
  dueAt?: string | null
  now?: Date
}): InboxItem[] {
  const now = opts.now ?? new Date()
  const isPlanner = opts.role === 'PLANNER'
  const byPath = new Map<string, InboxItem>()
  const dueTag = daysLeftTag(opts.dueAt, now)

  for (const t of opts.threads) {
    const path = threadPath(t)
    const cats = new Set<Exclude<InboxFilter, 'all'>>()
    if (t.pending_count > 0) cats.add('pending')
    if (t.thread_kind === 'CYCLE' || /반려|승인|집계|검토/.test(t.last_text ?? '')) cats.add('review')
    if (/소명|빈칸/.test(t.last_text ?? '')) cats.add('reason')
    if (/ping/i.test(t.last_text ?? '')) cats.add('ping')
    const tags: InboxTag[] = []
    if (hasPlaceholder(t.last_text ?? '')) tags.push({ label: '빈칸 확인', tone: 'warn' })
    if (t.pending_count > 0 && dueTag) tags.push(dueTag)
    byPath.set(path, {
      key: path,
      kind: t.thread_kind === 'CYCLE' ? 'cycle' : 'version',
      path,
      title: threadTitle(t),
      badge: threadBadge(t),
      lastText: t.last_text ?? '대화 없음',
      lastAt: t.last_at,
      pendingCount: t.pending_count,
      categories: cats,
      tags,
    })
  }

  for (const s of opts.submissions) {
    const latest = [...s.versions].sort((a, b) => a.document_version_version_no - b.document_version_version_no).at(-1)
    if (!latest) continue
    const vid = latest.document_version_id
    const path = `/threads/version/${vid}`
    const existing = byPath.get(path)
    const orgName = s.ledger.organization_name || s.ledger.ledger_name.replace(/\s+첨부.*$/, '')
    const exceeded = s.gaps.filter((g) => g.gap_cell_exceeds_threshold)
    const linkedIds = new Set(s.reasons.flatMap((r) => r.links.map((l) => l.gap_cell_id)))
    const unexplained = exceeded.filter((g) => !linkedIds.has(g.gap_cell_id)).length
    const verNotifs = s.notifications.filter((n) => n.document_version_id === vid)
    const hasPing = verNotifs.some((n) => n.notification_kind === 'PING' || n.notification_kind === 'REMINDER')
    const verEvents = s.review_events.filter((e) => e.document_version_id === vid)
    const latestReject = [...verEvents].filter((e) => e.review_event_action === 'REJECT').at(-1)
    const hasSubmit = verEvents.some((e) => e.review_event_action === 'SUBMIT')
    const status = latest.document_version_workflow_status

    const cats = new Set<Exclude<InboxFilter, 'all'>>(existing?.categories)
    const tags: InboxTag[] = [...(existing?.tags ?? [])]
    const pushTag = (tag: InboxTag) => { if (!tags.some((x) => x.label === tag.label)) tags.push(tag) }

    if (hasPing) cats.add('ping')
    if (status === 'REJECTED') {
      cats.add('reason')
      pushTag({ label: '반려 재요청', tone: 'warn' })
    }
    if (hasPing && status !== 'APPROVED') pushTag({ label: 'Ping', tone: 'warn' })
    if (status === 'PENDING_REVIEW' && unexplained > 0) cats.add('reason')
    if (status === 'PENDING_REVIEW' && (hasSubmit || unexplained === 0)) {
      cats.add('review')
      pushTag({ label: '검토 대기', tone: 'ok' })
    }
    if (status === 'APPROVED') pushTag({ label: '승인 완료', tone: 'ok' })
    if (exceeded.length > 0 && status !== 'APPROVED') {
      pushTag({ label: unexplained > 0 ? `미소명 ${unexplained}칸` : `갭 ${exceeded.length}칸`, tone: unexplained > 0 ? 'warn' : 'ok' })
    }
    if (dueTag && status !== 'APPROVED') pushTag(dueTag)

    let actionNeeded = 0
    if (isPlanner && status === 'PENDING_REVIEW' && (hasSubmit || unexplained === 0)) actionNeeded = 1
    if (!isPlanner && (status === 'REJECTED' || (status === 'PENDING_REVIEW' && unexplained > 0))) actionNeeded = 1
    const pendingCount = Math.max(existing?.pendingCount ?? 0, actionNeeded)
    if (pendingCount > 0) cats.add('pending')

    let summaryText = existing?.lastText ?? ''
    if (!summaryText) {
      if (status === 'REJECTED' && latestReject?.review_event_review_comment) {
        summaryText = `반려 · ${latestReject.review_event_review_comment}`
      } else if (status === 'APPROVED') {
        summaryText = '경영기획 최종 승인 완료'
      } else if (status === 'PENDING_REVIEW' && (hasSubmit || unexplained === 0)) {
        summaryText = '소명 제출 완료 · 경영기획 검토 대기'
      } else if (hasPing) {
        summaryText = `Ping 수신 · 미소명 갭 ${unexplained}칸 확인 필요`
      } else {
        summaryText = `기준 초과 갭 ${exceeded.length}칸`
      }
    }

    const latestAt = existing?.lastAt ?? latestReject?.review_event_acted_at ?? verNotifs.at(-1)?.notification_scheduled_at ?? latest.document_version_updated_at

    const defaultTitle = s.ledger.ledger_name.startsWith(orgName)
      ? `${s.ledger.ledger_name} v${latest.document_version_version_no}`
      : `${orgName} · ${s.ledger.ledger_name} v${latest.document_version_version_no}`

    byPath.set(path, {
      key: path,
      kind: 'version',
      path,
      title: existing?.title ?? defaultTitle,
      badge: existing?.badge ?? orgName.slice(0, 2),
      lastText: summaryText,
      lastAt: latestAt,
      pendingCount,
      categories: cats,
      tags: tags.slice(0, 3),
    })
  }

  return [...byPath.values()].sort((a, b) => {
    if ((a.pendingCount > 0) !== (b.pendingCount > 0)) return a.pendingCount > 0 ? -1 : 1
    return (Date.parse(b.lastAt ?? '') || 0) - (Date.parse(a.lastAt ?? '') || 0)
  })
}

export function filterInboxItems(items: readonly InboxItem[], filter: InboxFilter): InboxItem[] {
  if (filter === 'all') return [...items]
  return items.filter((item) => item.categories.has(filter))
}
