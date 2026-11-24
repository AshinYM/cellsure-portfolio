import type { Submission } from '../api/schema'
import type { OrgMember } from '../app/session'
import { label, REVIEW_ACTION, WORKFLOW, workflowView } from './codes'
import { formatDateTime } from './format'

export type Row = {
  submission: Submission
  organization: string
  /** 책임 정·부. 경영기획에게만 보인다 */
  members: OrgMember[]
  latest: Submission['versions'][number] | undefined
  status: string
  requested: boolean
  gapCells: number
  linkedCells: number
  currentNo: number | undefined
  rejection: string | null
  lastNotice: string
}

export function toRow(submission: Submission, organization: string, members: OrgMember[]): Row {
  const latest = submission.versions.at(-1)
  const latestEvents = submission.review_events.filter((e) => e.document_version_id === latest?.document_version_id)
  const cellOfGap = new Map(submission.gaps.map((g) => [g.gap_cell_id, g.current_cell_value_id]))
  const linked = new Set(submission.reasons.flatMap((r) => r.links.map((l) => cellOfGap.get(l.gap_cell_id))))
  const currentEvent = submission.review_events.find((e) => e.review_event_id === submission.ledger.current_review_event_id)
  const notice = [...submission.notifications].sort((a, b) => a.notification_scheduled_at.localeCompare(b.notification_scheduled_at)).at(-1)
  return {
    submission, organization, members, latest,
    status: workflowView(latest?.document_version_workflow_status, latest != null).label,
    requested: latestEvents.some((e) => e.review_event_action === REVIEW_ACTION.SUBMIT),
    gapCells: new Set(cellOfGap.values()).size,
    linkedCells: linked.size,
    currentNo: submission.versions.find((v) => v.document_version_id === currentEvent?.document_version_id)?.document_version_version_no,
    rejection: latest?.document_version_workflow_status === WORKFLOW.REJECTED ? (latestEvents.filter((e) => e.review_event_action === REVIEW_ACTION.REJECT).at(-1)?.review_event_review_comment ?? null) : null,
    lastNotice: notice ? `${label(notice.notification_kind)} ${notice.notification_status === 'FAILED' ? '발송 실패' : formatDateTime(notice.notification_sent_at ?? notice.notification_scheduled_at)}` : '—',
  }
}

export const isPending = (row: Row) => row.latest?.document_version_workflow_status === WORKFLOW.PENDING

/** 지금 이 사람이 처리할 줄인지. 경영기획은 검토 요청이 들어온 제출, 조직 담당자는 소명을 써야 하거나 반려된 제출이다. */
export function needsMe(row: Row, isPlanning: boolean): boolean {
  if (isPlanning) return isPending(row) && row.requested
  return (isPending(row) && !row.requested) || row.rejection != null || !row.latest
}

export function submissionUploadPath({ ledger, target }: Submission): string {
  const query = new URLSearchParams({ ledger: ledger.ledger_id })
  if (ledger.plan_review_event_id != null) {
    query.set('cycle', target.collection_cycle_id)
    query.set('target', target.cycle_target_id)
  }
  return `/upload?${query}`
}
