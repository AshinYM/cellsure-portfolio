import { expect, test } from 'vitest'
import type { Cell, DataRow, GapCell, GapView, Grid } from '../api/schema'
import { GAP_KIND } from './codes'
import { gapEntries } from './marks'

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
