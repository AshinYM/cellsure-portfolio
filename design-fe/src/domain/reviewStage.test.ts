import { expect, test } from 'vitest'
import { ApiError } from '../api/client'
import type { GapCell, ReasonView, ReviewEvent, Version } from '../api/schema'
import { isResubmittable, latestOriginalRevisionIds, NOT_LATEST_TEXT, rejectionGuide, RESUBMIT_TEXT, UPLOAD_ONLY_TEXT, missingReasonGapIds, REVIEW_STAGE, reviewStage, unexplainedGapIds } from './reviewStage'

const version = (over: Partial<Version> = {}): Version => ({
  document_version_id: 'v1', ledger_id: 'l1', file_asset_id: 'f1', cycle_target_id: 't1', document_version_version_no: 1,
  comparison_baseline_review_event_id: null, document_version_upload_comment: '', document_version_actual_through_month: 9,
  document_version_workflow_status: 'PENDING_REVIEW', app_user_id: 'u1', document_version_created_at: '2026-10-01T00:00:00Z',
  previous_document_version_id: null, superseded_by_document_version_id: null, plan_baseline_review_event_id: null,
  document_version_updated_at: '2026-10-01T00:00:00Z', document_version_row_version: 1, ...over,
})
const gap = (id: string, exceeds: boolean): GapCell => ({
  gap_cell_id: id, gap_comparison_id: 'c1', baseline_cell_value_id: 'b', current_cell_value_id: `cell-${id}`, gap_cell_match_key: id,
  gap_cell_change_kind: 'CHANGED', gap_cell_delta_value: '1', gap_cell_delta_rate: '0.1', gap_cell_exceeds_threshold: exceeds,
})
const submit = (versionId: string): ReviewEvent => ({
  review_event_id: 'e1', document_version_id: versionId, parse_run_id: null, review_event_action: 'SUBMIT', review_event_from_status: 'PENDING_REVIEW',
  review_event_to_status: 'PENDING_REVIEW', previous_approval_review_event_id: null, revoked_review_event_id: null, review_event_review_comment: null,
  app_user_id: 'u1', review_event_acted_at: '2026-10-02T00:00:00Z',
})
const reason = (gapIds: string[]): ReasonView => ({
  reason: { gap_reason_id: 'r1', document_version_id: 'v1', app_user_id: 'u1', gap_reason_created_at: '' },
  revisions: [], links: gapIds.map((id) => ({ reason_gap_id: `rg-${id}`, reason_revision_id: 'rr1', gap_cell_id: id })), account_amounts: [],
})

test('회차가 있는 검토 대기 버전이 요청 전이고 기준 초과 갭이 있으면 소명 전이다', () => {
  expect(reviewStage(version(), [], [gap('g1', true), gap('g2', false)])).toBe(REVIEW_STAGE.REASON_PENDING)
})

test('검토 요청을 했으면 기준 초과 갭이 남아도 검토 큐다', () => {
  expect(reviewStage(version(), [submit('v1')], [gap('g1', true)])).toBe(REVIEW_STAGE.IN_QUEUE)
})

test('다른 버전의 검토 요청은 이 버전을 큐에 넣지 않는다', () => {
  expect(reviewStage(version(), [submit('v0')], [gap('g1', true)])).toBe(REVIEW_STAGE.REASON_PENDING)
})

test('기준 초과 갭이 0건이면 요청 없이 검토 큐다', () => {
  expect(reviewStage(version(), [], [gap('g1', false)])).toBe(REVIEW_STAGE.IN_QUEUE)
})

test('회차 없는 연초 기준선은 요청 없이 검토 큐다', () => {
  expect(reviewStage(version({ cycle_target_id: null }), [], [gap('g1', true)])).toBe(REVIEW_STAGE.IN_QUEUE)
})

test('검토 대기가 아니거나 버전이 없으면 단계가 없다', () => {
  expect(reviewStage(version({ document_version_workflow_status: 'APPROVED' }), [], [gap('g1', true)])).toBeNull()
  expect(reviewStage(undefined, [], [])).toBeNull()
})

test('소명이 붙지 않은 기준 초과 갭만 고른다', () => {
  expect(unexplainedGapIds([gap('g1', true), gap('g2', true), gap('g3', false)], [reason(['g1', 'g3'])])).toEqual(['g2'])
})

test('REASON_INCOMPLETE 오류에서 누락 갭 ID를 문자열로 꺼낸다', () => {
  const error = new ApiError('REASON_INCOMPLETE', '기준 초과 갭 2건의 소명이 누락되었습니다.', 409, [{ gap_cell_id: 7 }, { gap_cell_id: '8' }])
  expect(missingReasonGapIds(error)).toEqual(['7', '8'])
  expect(missingReasonGapIds(new ApiError('CONFLICT', '충돌', 409))).toEqual([])
  expect(missingReasonGapIds(new Error('x'))).toEqual([])
})

test('회차가 있는 버전이 요청 전인데 갭 비교가 아직 없으면 0건이 아니라 갭 계산 전이다', () => {
  expect(reviewStage(version(), [], [], false)).toBe(REVIEW_STAGE.GAPS_NOT_READY)
  expect(reviewStage(version(), [submit('v1')], [], false)).toBe(REVIEW_STAGE.IN_QUEUE)
  expect(reviewStage(version({ cycle_target_id: null }), [], [], false)).toBe(REVIEW_STAGE.IN_QUEUE)
})

const rejected = (over: Partial<Version> = {}) => version({ document_version_workflow_status: 'REJECTED', ...over })

test('기준 초과 갭이 있는 제출 대상의 최신 반려본은 소명을 고쳐 다시 요청할 수 있다', () => {
  expect(isResubmittable(rejected(), [rejected()], [gap('g1', true)])).toBe(true)
})

test('같은 제출 대상에 더 새 버전이 있는 반려본은 다시 요청할 수 없다', () => {
  const newer = version({ document_version_id: 'v2', document_version_version_no: 2 })
  const otherTarget = version({ document_version_id: 'v3', document_version_version_no: 3, cycle_target_id: 't2' })
  expect(isResubmittable(rejected(), [rejected(), newer], [gap('g1', true)])).toBe(false)
  expect(isResubmittable(rejected(), [rejected(), otherTarget], [gap('g1', true)])).toBe(true)
})

test('소명할 갭이 없는 반려본(기준 초과 갭 0건, 회차 없는 연초 기준선)과 반려가 아닌 버전은 다시 요청할 수 없다', () => {
  expect(isResubmittable(rejected(), [rejected()], [gap('g1', false)])).toBe(false)
  expect(isResubmittable(rejected({ cycle_target_id: null }), [rejected({ cycle_target_id: null })], [gap('g1', true)])).toBe(false)
  expect(isResubmittable(version(), [version()], [gap('g1', true)])).toBe(false)
  expect(isResubmittable(version({ document_version_workflow_status: 'SUPERSEDED' }), [], [gap('g1', true)])).toBe(false)
  expect(isResubmittable(undefined, [], [gap('g1', true)])).toBe(false)
})

test('검토 요청에는 소명마다 최신 원문 개정만 싣고 정리본은 싣지 않는다', () => {
  const revision = (id: string, no: number, kind: string) => ({
    reason_revision_id: id, gap_reason_id: 'r1', reason_revision_revision_no: no, reason_revision_reason_kind: kind, based_on_reason_revision_id: null,
    reason_revision_content: id, app_user_id: 'u1', reason_revision_written_at: '', reason_revision_submitted_at: null, reason_revision_updated_at: '', reason_revision_row_version: 1,
  })
  const edited = { ...reason(['g1']), revisions: [revision('rr1', 1, 'ORIGINAL'), revision('rr2', 2, 'PLANNING'), revision('rr3', 3, 'ORIGINAL')] }
  const planningOnly = { ...reason([]), revisions: [revision('rr9', 1, 'PLANNING')] }
  expect(latestOriginalRevisionIds([edited, planningOnly])).toEqual(['rr3'])
})

test('반려 안내는 재요청 가능, 더 새 버전 있음, 소명할 갭 없음으로 나뉜다', () => {
  const newer = version({ document_version_id: 'v2', document_version_version_no: 2 })
  expect(rejectionGuide(rejected(), [rejected()], [gap('g1', true)])).toBe(RESUBMIT_TEXT)
  expect(rejectionGuide(rejected(), [rejected(), newer], [gap('g1', true)])).toBe(NOT_LATEST_TEXT)
  expect(rejectionGuide(rejected(), [rejected()], [])).toBe(UPLOAD_ONLY_TEXT)
  expect(rejectionGuide(rejected({ cycle_target_id: null }), [], [gap('g1', true)])).toBe(UPLOAD_ONLY_TEXT)
  expect(rejectionGuide(version(), [], [])).toBeNull()
})
