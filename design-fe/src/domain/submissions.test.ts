import { expect, test } from 'vitest'
import type { GapCell, ReasonView, Submission } from '../api/schema'
import { toRow } from './submissions'

const gap = (id: string, cell: string | null, exceeds: boolean, base = `base-${id}`): GapCell => ({
  gap_cell_id: id, gap_comparison_id: 'c1', baseline_cell_value_id: base, current_cell_value_id: cell, gap_cell_match_key: id,
  gap_cell_change_kind: cell ? 'CHANGED' : 'REMOVED', gap_cell_delta_value: '1', gap_cell_delta_rate: '0.1', gap_cell_exceeds_threshold: exceeds,
})
const reason = (gapIds: string[]): ReasonView => ({
  reason: { gap_reason_id: 'r1', document_version_id: 'v1', app_user_id: 'u1', gap_reason_created_at: '' },
  revisions: [], links: gapIds.map((id) => ({ reason_gap_id: `rg-${id}`, reason_revision_id: 'rr1', gap_cell_id: id })), account_amounts: [],
})
const submission = (gaps: GapCell[], reasons: ReasonView[]): Submission => ({
  target: { cycle_target_id: 't1' } as Submission['target'],
  ledger: { ledger_id: 'l1', current_review_event_id: null } as Submission['ledger'],
  versions: [], review_events: [], reasons, gaps, notifications: [],
})

test('소명 연결 칸 수는 기준 초과 갭만 세고, 기준 아래 변동은 분모에 넣지 않는다', () => {
  // 실제 BE는 기준 아래 변동도 gaps로 내려준다. 같은 칸의 두 비교는 한 칸이다.
  const gaps = [gap('g1', 'cell-1', true), gap('g2', 'cell-1', true), gap('g3', 'cell-2', true), gap('g4', 'cell-3', false), gap('g5', 'cell-4', false)]
  const row = toRow(submission(gaps, [reason(['g1', 'g4'])]), '조직', [])

  expect(row.gapCells).toBe(2)
  expect(row.linkedCells).toBe(1)
})

test('없어진 줄의 기준 초과 갭은 기준 셀로 세어 칸 수에 넣는다', () => {
  const gaps = [gap('g1', null, true, 'base-9'), gap('g2', 'cell-1', true)]
  const row = toRow(submission(gaps, [reason(['g1'])]), '조직', [])

  expect(row.gapCells).toBe(2)
  expect(row.linkedCells).toBe(1)
})
