import { inboxKindLabel } from '../api/inbox'
import type { Cycle, Submission } from '../api/schema'
import type { OrgMember } from '../app/session'
import { CYCLE_STATUS, REVIEW_ACTION, WORKFLOW, workflowView } from './codes'
import { formatDateTime } from './format'
import { exceedingGaps, REVIEW_STAGE, reviewStage, unexplainedGapIds, type ReviewStage } from './reviewStage'

export type Row = {
  submission: Submission
  organization: string
  /** 책임 정·부. 경영기획에게만 보인다 */
  members: OrgMember[]
  latest: Submission['versions'][number] | undefined
  status: string
  requested: boolean
  /** 검토 대기일 때 소명 전인지 검토 큐인지. 검토 대기가 아니면 null */
  stage: ReviewStage | null
  comparisonUnavailable: boolean
  /** 그 가운데 소명이 붙지 않은 칸 수 */
  unexplainedCells: number
  gapCells: number
  linkedCells: number
  currentNo: number | undefined
  rejection: string | null
  lastNotice: string
}

export function toRow(submission: Submission, organization: string, members: OrgMember[], gapsReady: boolean | null = submission.gaps.length > 0, currentVersionNo?: number): Row {
  const latest = submission.versions.at(-1)
  const latestEvents = submission.review_events.filter((e) => e.document_version_id === latest?.document_version_id)
  // 갭 칸은 기준 초과 갭만 센다(BE는 기준 아래 변동도 내려준다). 없어진 줄의 갭은 현재 셀이 없어 기준 셀로 센다(버전 화면 목록과 같은 단위).
  const cellOfGap = new Map(exceedingGaps(submission.gaps).map((g) => [g.gap_cell_id, g.current_cell_value_id ?? g.baseline_cell_value_id]))
  const linked = new Set(submission.reasons.flatMap((r) => r.links.flatMap((l) => (cellOfGap.has(l.gap_cell_id) ? [cellOfGap.get(l.gap_cell_id)] : []))))
  const currentEvent = submission.review_events.find((e) => e.review_event_id === submission.ledger.current_review_event_id)
  const notice = [...submission.notifications].sort((a, b) => a.notification_scheduled_at.localeCompare(b.notification_scheduled_at)).at(-1)
  return {
    submission, organization, members, latest,
    status: workflowView(latest?.document_version_workflow_status, latest != null).label,
    requested: latestEvents.some((e) => e.review_event_action === REVIEW_ACTION.SUBMIT),
    stage: reviewStage(latest, submission.review_events, submission.gaps, gapsReady === true),
    comparisonUnavailable: gapsReady === null,
    unexplainedCells: new Set(unexplainedGapIds(submission.gaps, submission.reasons).map((id) => cellOfGap.get(id))).size,
    gapCells: new Set(cellOfGap.values()).size,
    linkedCells: linked.size,
    currentNo: currentVersionNo ?? submission.versions.find((v) => v.document_version_id === currentEvent?.document_version_id)?.document_version_version_no,
    rejection: latest?.document_version_workflow_status === WORKFLOW.REJECTED ? (latestEvents.filter((e) => e.review_event_action === REVIEW_ACTION.REJECT).at(-1)?.review_event_review_comment ?? null) : null,
    lastNotice: notice ? `${inboxKindLabel(notice.notification_kind)} ${notice.notification_status === 'FAILED' ? '발송 실패' : formatDateTime(notice.notification_sent_at ?? notice.notification_scheduled_at)}` : '—',
  }
}

export const isReasonPending = (row: Row) => row.stage === REVIEW_STAGE.REASON_PENDING
export const isInQueue = (row: Row) => row.stage === REVIEW_STAGE.IN_QUEUE
export const isComparing = (row: Row) => row.stage === REVIEW_STAGE.GAPS_NOT_READY

/** 지금 이 사람이 처리할 줄인지. 경영기획은 검토 큐의 제출, 조직 담당자는 소명 전이거나 반려됐거나 아직 내지 않은 제출이다(기획서 M3-13·14). */
export function needsMe(row: Row, isPlanning: boolean): boolean {
  if (isPlanning) return isInQueue(row)
  return isReasonPending(row) || row.rejection != null || !row.latest
}

export function submissionUploadPath({ ledger, target }: Submission): string {
  const query = new URLSearchParams({ ledger: ledger.ledger_id })
  if (ledger.plan_review_event_id != null) {
    query.set('cycle', target.collection_cycle_id)
    query.set('target', target.cycle_target_id)
  }
  return `/upload?${query}`
}

export function canCloseCycle(cycle: Cycle, cycles: Cycle[], rows: Row[]) {
  return cycle.collection_cycle_status === CYCLE_STATUS.OPEN
    && rows.length > 0
    && rows.every(({ latest }) => latest?.document_version_workflow_status === WORKFLOW.APPROVED)
    && !cycles.some((item) => item.collection_cycle_planning_year === cycle.collection_cycle_planning_year
      && item.collection_cycle_collection_month < cycle.collection_cycle_collection_month
      && item.collection_cycle_status !== CYCLE_STATUS.CLOSED)
}
