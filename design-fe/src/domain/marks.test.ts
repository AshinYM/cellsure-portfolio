import { expect, test } from 'vitest'
import type { Cell, DataRow, GapCell, GapView, Grid, ParseIssue, ReasonView } from '../api/schema'
import { GAP_KIND, REASON_KIND } from './codes'
import { buildMarks, gapEntries } from './marks'

const row = (id: string, account: string) => ({ data_row_id: id, version_sheet_id: 'sheet-1', data_row_account_key: account }) as DataRow
const cell = (id: string, rowId: string, address: string, value: string) => ({ cell_value_id: id, data_row_id: rowId, cell_value_source_cell: address, cell_value_period_start: '2026-04-01', cell_value_normalized_value: value }) as Cell
const gap = (id: string, comparisonId: string, patch: Partial<GapCell>) => ({ gap_cell_id: id, gap_comparison_id: comparisonId, baseline_cell_value_id: null, current_cell_value_id: null, gap_cell_delta_value: '5', gap_cell_exceeds_threshold: true, ...patch }) as GapCell

const grid = { rows: [row('r1', '외주용역비')], cells: [cell('c1', 'r1', 'E1', '120')] } as Grid
const view = (gaps: GapCell[]) => ({
  comparisons: [
    { gap_comparison_id: 'cmp-plan', gap_comparison_comparison_kind: GAP_KIND.PLAN },
    { gap_comparison_id: 'cmp-est', gap_comparison_comparison_kind: GAP_KIND.ESTIMATE },
  ],
  gaps,
}) as GapView

test('임계를 넘지 않은 변동은 갭으로 세지 않는다', () => {
  // Arrange
  const gapView = view([gap('g1', 'cmp-plan', { current_cell_value_id: 'c1', gap_cell_exceeds_threshold: false })])

  // Act
  const entries = gapEntries(grid, gapView, [])

  // Assert
  expect(entries).toEqual([])
})

test('같은 칸에서 한 비교만 임계를 넘으면 그 비교만 갭으로 적는다', () => {
  const gapView = view([
    gap('g-plan', 'cmp-plan', { current_cell_value_id: 'c1', gap_cell_delta_value: '20' }),
    gap('g-est', 'cmp-est', { current_cell_value_id: 'c1', gap_cell_delta_value: '3', gap_cell_exceeds_threshold: false }),
  ])

  const [entry] = gapEntries(grid, gapView, [])

  expect(entry.planDelta).toBe('20')
  expect(entry.estimateDelta).toBeNull()
  expect(entry.gapIds).toEqual(['g-plan'])
})

test('이번 버전에서 없어진 줄의 갭은 기준 셀로 계정과 기간을 적고 삭제로 표시한다', () => {
  const gapView = view([gap('g-removed', 'cmp-plan', { baseline_cell_value_id: 'b1', gap_cell_delta_value: '-100' })])
  const baselineCells = [cell('b1', 'br1', 'E7', '100')]
  const baselineRows = [row('br1', '광고선전비')]

  const [entry] = gapEntries(grid, gapView, [], baselineCells, baselineRows)

  expect(entry).toMatchObject({ removed: true, account: '광고선전비', periodStart: '2026-04-01', planDelta: '-100', planBase: '100', gapIds: ['g-removed'] })
  // 이번 버전 격자에는 없는 칸이라 어느 시트에도 표식을 붙이지 않는다.
  expect(entry.sheetId).toBe('')
})

test('buildMarks는 엑셀 메모 상자에 보일 갭 종류·비교 금액·소명 첫 줄을 함께 만든다', () => {
  const baseline = [cell('b1', 'br1', 'E1', '100')]
  const gapView = view([
    gap('g-plan', 'cmp-plan', { current_cell_value_id: 'c1', baseline_cell_value_id: 'b1', gap_cell_delta_value: '20' }),
    gap('g-est', 'cmp-est', { current_cell_value_id: 'c1', baseline_cell_value_id: 'b1', gap_cell_delta_value: '15' }),
  ])
  const reason: ReasonView = {
    reason: { gap_reason_id: 'r1', document_version_id: 'v1', app_user_id: 'u1', gap_reason_created_at: '2026-09-01T00:00:00Z' },
    revisions: [{
      reason_revision_id: 'rv1', gap_reason_id: 'r1', reason_revision_revision_no: 1, reason_revision_reason_kind: REASON_KIND.ORIGINAL,
      based_on_reason_revision_id: null, reason_revision_content: '신규 파트너 계약 증가\n세부 내역 둘째 줄',
      app_user_id: 'u1', reason_revision_written_at: '2026-09-01T00:00:00Z', reason_revision_submitted_at: null,
      reason_revision_updated_at: '2026-09-01T00:00:00Z', reason_revision_row_version: 1,
    }],
    links: [{ reason_gap_id: 'rg1', reason_revision_id: 'rv1', gap_cell_id: 'g-plan' }],
    account_amounts: [],
  }
  const issues: ParseIssue[] = [{
    parse_issue_id: 'i1', current_parse_run_id: 'p1', version_sheet_id: 'sheet-1', parse_issue_source_range: 'F4',
    parse_issue_issue_type: 'SUSPECTED_TYPO', parse_issue_severity: 'WARNING', parse_issue_detail: { message: '숫자가 아닌 문자 포함' }, baseline_parse_run_id: null,
  }]

  const entries = gapEntries(grid, gapView, [reason], baseline, [row('br1', '외주용역비')])
  const marks = buildMarks('sheet-1', issues, entries, [reason], 'r1')

  expect(marks.get('E1')).toMatchObject({
    planGap: true,
    estimateGap: true,
    reasonLinked: true,
    highlighted: true,
    note: {
      kinds: ['계획 대비 갭', '추정 변경 갭'],
      comparisons: ['계획 100 (+20)', '승인 추정 100 (+15)'],
      reason: '신규 파트너 계약 증가',
    },
  })
  expect(marks.get('F4')).toMatchObject({
    needsReview: true,
    note: {
      kinds: ['확인 필요'],
      comparisons: ['숫자가 아닌 문자 포함'],
    },
  })
})
