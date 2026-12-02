import { expect, test } from 'vitest'
import type { Cell, DataRow, Grid } from '../api/schema'
import { summarizeSheet } from './versionSummary'

const row = (id: string, sheet: string): DataRow => ({
  data_row_id: id, parse_run_id: 'p', version_sheet_id: sheet, organization_id: null, data_row_source_row: 1, data_row_business_key: null,
  data_row_account_key: null, data_row_account_path: null, data_row_row_role: 'DETAIL', data_row_dimensions: {}, data_row_calculation_basis: null,
})
let seq = 0
const cell = (rowId: string, month: string, type: string, value: string | null, over: Partial<Cell> = {}): Cell => ({
  cell_value_id: String(++seq), parse_run_id: 'p', data_row_id: rowId, cell_value_source_cell: `B${seq}`, cell_value_period_start: `2026-${month}-01`,
  cell_value_period_end: null, cell_value_period_kind: 'MONTH', cell_value_value_type: type, cell_value_value_kind: 'AMOUNT', cell_value_unit_code: 'KRW_THOUSAND',
  cell_value_normalized_value: value, ...over,
} as Cell)

function grid(): Grid {
  return {
    sheets: [], rows: [row('r1', 's-rev'), row('r2', 's-rev'), row('r9', 's-opex')],
    cells: [
      cell('r1', '01', 'PLAN', '100'), cell('r1', '02', 'PLAN', '100'), cell('r1', '03', 'PLAN', '100'),
      cell('r1', '01', 'ACTUAL', '90'), cell('r1', '02', 'ACTUAL', '110.5'), cell('r1', '03', 'ESTIMATE', '120'),
      cell('r2', '01', 'ACTUAL', '10'), cell('r2', '02', 'ACTUAL', null),
      // 금액이 아니거나 연간 칸·다른 단위는 더하지 않는다(BE 연결 합산과 같은 기준).
      cell('r2', '01', 'ACTUAL', '999', { cell_value_value_kind: 'RATE' }),
      cell('r2', '01', 'ACTUAL', '999', { cell_value_period_kind: 'YEAR' }),
      cell('r9', '01', 'ACTUAL', '50'),
      // 전년도('25년) 실적 칸도 월별 금액이지만 원장 계획 연도(2026)가 아니어서 더하지 않는다.
      cell('r1', '01', 'ACTUAL', '5000', { cell_value_period_start: '2025-01-01' }),
    ],
  } as unknown as Grid
}

test('시트 하나의 연간 계획·누적 실적·기준월 실적·실적+추정 전망을 낸다', () => {
  expect(summarizeSheet(grid(), 's-rev', 2026)).toEqual({
    plan: '300', actual: '210.5', estimate: '120', outlook: '330.5',
    actualThrough: '2026-02-01', latestActual: '110.5', outlookVsPlan: '30.5',
  })
})

test('다른 시트 값은 섞지 않고, 칸이 없으면 null이다', () => {
  expect(summarizeSheet(grid(), 's-opex', 2026)).toEqual({ plan: null, actual: '50', estimate: null, outlook: '50', actualThrough: '2026-01-01', latestActual: '50', outlookVsPlan: null })
  expect(summarizeSheet(grid(), 'none', 2026)).toEqual({ plan: null, actual: null, estimate: null, outlook: null, actualThrough: null, latestActual: null, outlookVsPlan: null })
})
