import { ApiError } from '../api/client'
import type { GapCell, ReasonView, ReviewEvent, Version } from '../api/schema'
import { REVIEW_ACTION, WORKFLOW } from './codes'

/** 검토 대기 버전의 제출 단계(기획서 M3-13·14, CELL-164). 버전 상태 코드는 늘리지 않고 판단만 한다. BE ReviewStages와 같은 규칙. */
export const REVIEW_STAGE = { REASON_PENDING: 'REASON_PENDING', IN_QUEUE: 'IN_QUEUE', GAPS_NOT_READY: 'GAPS_NOT_READY' } as const
export type ReviewStage = (typeof REVIEW_STAGE)[keyof typeof REVIEW_STAGE]

/** 화면에 적는 제출 상태 이름(기획서 M3-14). */
export const REASON_PENDING_LABEL = '소명 전'
export const QUEUE_LABEL = '검토 큐'

export const exceedingGaps = (gaps: readonly GapCell[]): GapCell[] => gaps.filter((g) => g.gap_cell_exceeds_threshold)

/** CELL-177. 같은 제출 대상에 더 새 버전이 생기면 반려본은 읽기 전용이다. */
export function isResubmittable(version: Version, versions: readonly Version[], gaps: readonly GapCell[]): boolean {
  return version.document_version_workflow_status === WORKFLOW.REJECTED
    && version.cycle_target_id != null
    && !versions.some((other) => other.cycle_target_id === version.cycle_target_id
      && other.document_version_version_no > version.document_version_version_no)
    && gaps.some((gap) => gap.gap_cell_exceeds_threshold)
}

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
