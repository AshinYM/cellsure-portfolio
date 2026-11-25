import { api } from '../../api/endpoints'
import type { Cell, DataRow, GapView, Grid, Lineage, ReasonView, Recognition, Version } from '../../api/schema'
import { useAsync, type AsyncState } from '../../app/hooks'
import { REVIEW_ACTION } from '../../domain/codes'
import { isResubmittable, rejectionGuide, REVIEW_STAGE, reviewStage, type ReviewStage } from '../../domain/reviewStage'

export type VersionData = {
  recognition: Recognition
  lineage: Lineage
  grid: Grid
  /** 검토 흐름이 없는 양식(첨부2·3)은 갭이 없다 */
  gapView: GapView | null
  reasons: ReasonView[]
  /** 갭을 잰 기준 버전들의 셀. 고른 갭 셀 옆에 계획 값·승인본 값을 보이는 데 쓴다 */
  baselineCells: Cell[]
  /** 기준 버전들의 줄. 이번 버전에서 없어진 줄의 계정을 적는 데 쓴다 */
  baselineRows: DataRow[]
}

async function loadVersion(versionId: string): Promise<VersionData> {
  const recognition = await api.recognition(versionId)
  const hasReviewFlow = recognition.version.document_version_workflow_status != null
  const [lineage, grid, gapView, reasons] = await Promise.all([
    api.lineage(recognition.version.ledger_id),
    api.grid(recognition.parse_run.parse_run_id),
    hasReviewFlow ? api.gaps(versionId) : Promise.resolve(null),
    hasReviewFlow ? api.reasons(versionId) : Promise.resolve([]),
  ])
  const baselineRunIds = [...new Set(gapView?.comparisons.map((c) => c.baseline_parse_run_id) ?? [])]
  // 기준 값은 보조 정보다. 기준 격자를 받지 못해도 갭·소명 작업은 막지 않고 비교 값만 비운다.
  const baselineGrids = await Promise.all(baselineRunIds.map((id) => api.grid(id).catch(() => null)))
  return { recognition, lineage, grid, gapView, reasons, baselineCells: baselineGrids.flatMap((g) => g?.cells ?? []), baselineRows: baselineGrids.flatMap((g) => g?.rows ?? []) }
}

export function useVersionData(versionId: string): AsyncState<VersionData> {
  return useAsync(() => loadVersion(versionId), [versionId])
}

/** 승인 사건 ID → 그 사건이 승인한 버전. 비교 기준·현재 반영 버전을 "vN"으로 적을 때 쓴다. */
export function versionOfEvent(lineage: Lineage, eventId: string | null | undefined): Version | undefined {
  const event = lineage.review_events.find((e) => e.review_event_id === eventId)
  return lineage.versions.find((v) => v.document_version_id === event?.document_version_id)
}

export function versionLabel(version: Version | undefined): string {
  return version ? `v${version.document_version_version_no}` : '없음'
}

/** 이 버전에 검토 요청이 들어갔는지. */
export function isReviewRequested(lineage: Lineage, versionId: string): boolean {
  return lineage.review_events.some((e) => e.document_version_id === versionId && e.review_event_action === REVIEW_ACTION.SUBMIT)
}

/** 이 버전을 승인한 사건(철회되지 않은 것). */
export function approvalEventOf(lineage: Lineage, versionId: string) {
  const revoked = new Set(lineage.review_events.map((e) => e.revoked_review_event_id))
  return lineage.review_events.filter((e) => e.document_version_id === versionId && e.review_event_action === REVIEW_ACTION.APPROVE && !revoked.has(e.review_event_id)).at(-1)
}

/** 이 버전의 제출 단계(소명 전·검토 큐). 검토 대기가 아니면 null. */
export function stageOf({ recognition, lineage, gapView }: VersionData): ReviewStage | null {
  return reviewStage(recognition.version, lineage.review_events, gapView?.gaps ?? [], (gapView?.comparisons.length ?? 0) > 0)
}

/** 소명을 고쳐 같은 버전으로 검토를 재요청할 수 있는 최신 반려본인지(FN-RS-02·FN-RV-03). */
export function isResubmittableVersion({ recognition, lineage, gapView }: VersionData): boolean {
  return isResubmittable(recognition.version, lineage.versions, gapView?.gaps ?? [])
}

/** 조직 담당자가 소명을 쓰고 고치고 검토를 (재)요청할 수 있는지: 소명 전 또는 최신 반려본. */
export function canWriteReasons(data: VersionData): boolean {
  return stageOf(data) === REVIEW_STAGE.REASON_PENDING || isResubmittableVersion(data)
}

/** 반려본에서 조직이 할 일 안내. 반려가 아니면 null. */
export function rejectionGuideOf({ recognition, lineage, gapView }: VersionData): string | null {
  return rejectionGuide(recognition.version, lineage.versions, gapView?.gaps ?? [])
}
