import { ApiError } from '../api/client'
import type { GapCell, Lineage, ReasonView, ReviewEvent, Version } from '../api/schema'
import { REASON_KIND, REVIEW_ACTION, WORKFLOW } from './codes'

/** 검토 대기 버전의 제출 단계(기획서 M3-13·14, CELL-164). 버전 상태 코드는 늘리지 않고 판단만 한다. BE ReviewStages와 같은 규칙. */
export const REVIEW_STAGE = { REASON_PENDING: 'REASON_PENDING', IN_QUEUE: 'IN_QUEUE', GAPS_NOT_READY: 'GAPS_NOT_READY' } as const
export type ReviewStage = (typeof REVIEW_STAGE)[keyof typeof REVIEW_STAGE]

/** 화면에 적는 제출 상태 이름(기획서 M3-14). */
export const REASON_PENDING_LABEL = '소명 전'
export const QUEUE_LABEL = '검토 큐'

export const exceedingGaps = (gaps: readonly GapCell[]): GapCell[] => gaps.filter((g) => g.gap_cell_exceeds_threshold)

/**
 * 소명 전: 회차가 있는 버전이 검토 요청 전이고 기준 초과 갭이 1건 이상.
 * 검토 큐: 검토 요청을 했거나, 기준 초과 갭이 0건이거나, 회차 없는 연초 기준선.
 * 갭 계산 전: 회차가 있고 요청 전인데 갭 비교가 아직 없다. 0건으로 보지 않는다(BE와 같음).
 * 검토 대기가 아니면 null.
 * shortcut: 제출 현황(Submission)에는 비교 목록이 없어 gapsReady를 넘기지 못하고 계산 전을 0건과 같이 본다. API가 비교 여부를 내려 주면 그때 넘긴다.
 */
export function reviewStage(version: Version | undefined, events: readonly ReviewEvent[], gaps: readonly GapCell[], gapsReady = true): ReviewStage | null {
  if (version?.document_version_workflow_status !== WORKFLOW.PENDING) return null
  const requested = events.some((e) => e.document_version_id === version.document_version_id && e.review_event_action === REVIEW_ACTION.SUBMIT)
  if (version.cycle_target_id == null || requested) return REVIEW_STAGE.IN_QUEUE
  if (!gapsReady) return REVIEW_STAGE.GAPS_NOT_READY
  return exceedingGaps(gaps).length === 0 ? REVIEW_STAGE.IN_QUEUE : REVIEW_STAGE.REASON_PENDING
}

/** API-RV-04의 철회 제한. 마감 여부는 철회를 막지 않는다. */
export function revocationBlock(version: Version, approvalId: string, { ledger, versions }: Pick<Lineage, 'ledger' | 'versions'>, actorId: string): string | null {
  if (version.app_user_id === actorId) return '본인이 올린 파일의 승인은 철회할 수 없습니다.'
  if (version.cycle_target_id == null || approvalId === ledger.plan_review_event_id) return '계획 기준선의 승인은 철회할 수 없습니다.'
  if (approvalId !== ledger.current_review_event_id) return '현재 반영 중인 월별 승인만 철회할 수 있습니다.'
  if (versions.some((candidate) => candidate.ledger_id === ledger.ledger_id && candidate.document_version_workflow_status === WORKFLOW.PENDING)) {
    return '같은 원장에 검토 대기 버전이 있어 승인을 철회할 수 없습니다.'
  }
  return null
}

/**
 * 소명을 고쳐 같은 버전으로 검토를 다시 요청할 수 있는 최신 반려본(기획서 M3-13·14, FN-RS-02·FN-RV-03, BE ReviewStages.isResubmittable).
 * 반려 + 회차 있음 + 같은 제출 대상에 더 새 버전 없음 + 기준 초과 갭 1건 이상. 그 밖의 반려본은 엑셀을 고쳐 새 버전으로만 낸다.
 */
export function isResubmittable(version: Version | undefined, versions: readonly Version[], gaps: readonly GapCell[]): boolean {
  if (version?.document_version_workflow_status !== WORKFLOW.REJECTED || version.cycle_target_id == null) return false
  return !hasNewerVersion(version, versions) && exceedingGaps(gaps).length > 0
}

const hasNewerVersion = (version: Version, versions: readonly Version[]) =>
  versions.some((v) => v.cycle_target_id === version.cycle_target_id && v.document_version_version_no > version.document_version_version_no)

/** 반려 안내 두 갈래(소명 보완 재요청 / 엑셀 수정 새 버전). 화면마다 같은 말을 쓴다. */
export const RESUBMIT_TEXT = '소명을 보완해 검토를 재요청하세요. 엑셀을 고쳐야 하면 새 버전을 올리세요.'
export const UPLOAD_ONLY_TEXT = '소명할 기준 초과 갭이 없어 소명으로 보완할 수 없습니다. 엑셀을 고쳐 새 버전으로 올려야 합니다.'
export const NOT_LATEST_TEXT = '같은 제출 대상에 더 새 버전이 있어 기록으로만 남습니다. 엑셀을 고쳐 새 버전으로 올려야 합니다.'

/** 반려본에서 조직이 할 일. 반려가 아니면 null. */
export function rejectionGuide(version: Version | undefined, versions: readonly Version[], gaps: readonly GapCell[]): string | null {
  if (version?.document_version_workflow_status !== WORKFLOW.REJECTED) return null
  if (isResubmittable(version, versions, gaps)) return RESUBMIT_TEXT
  return version.cycle_target_id != null && hasNewerVersion(version, versions) ? NOT_LATEST_TEXT : UPLOAD_ONLY_TEXT
}

/** 검토 요청에 싣는 개정: 소명마다 최신 원문 개정 하나. 정리본과 낡은 원문은 서버가 거부한다(API-RS-04). */
export function latestOriginalRevisionIds(reasons: readonly ReasonView[]): string[] {
  return reasons.flatMap((view) => {
    const latest = view.revisions.filter((r) => r.reason_revision_reason_kind === REASON_KIND.ORIGINAL).at(-1)
    return latest ? [latest.reason_revision_id] : []
  })
}

/** 소명이 하나도 붙지 않은 기준 초과 갭 ID. 검토 요청 전에 남은 건수를 보이는 데 쓴다. */
export function unexplainedGapIds(gaps: readonly GapCell[], reasons: readonly ReasonView[]): string[] {
  const linked = new Set(reasons.flatMap((r) => r.links.map((l) => l.gap_cell_id)))
  return exceedingGaps(gaps).map((g) => g.gap_cell_id).filter((id) => !linked.has(id))
}

/** 갭 계산 전 안내. 버전 화면 두 패널이 같이 쓴다. */
export const GAPS_NOT_READY_TEXT = '갭 계산이 끝나지 않았습니다. 잠시 뒤 새로 고치세요. 계산이 끝나기 전에는 소명 작성과 승인·반려를 할 수 없습니다.'

/** 검토 요청이 409 REASON_INCOMPLETE로 거부됐을 때 error.details의 누락 갭 ID(OpenAPI MissingReasonDetail). 다른 오류면 빈 목록. */
export function missingReasonGapIds(error: unknown): string[] {
  if (!(error instanceof ApiError) || error.code !== 'REASON_INCOMPLETE') return []
  return error.details.flatMap((detail) => {
    const id = (detail as { gap_cell_id?: unknown } | null)?.gap_cell_id
    return id == null ? [] : [String(id)]
  })
}
