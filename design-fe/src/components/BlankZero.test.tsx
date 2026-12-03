import { render, screen } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import type { Grid as GridData } from '../api/schema'
import { createSeed } from '../api/mock/seed'
import { buildGridModel } from '../domain/grid'
import { CellBar } from './CellBar'
import { Grid, Legend } from './Grid'

/** C1은 엑셀 빈칸을 0으로 계산한 칸(원본 없음), D1은 원래 0을 적은 칸이다(FR-M1-08, DR-05). */
function gridWithZeros(): GridData {
  const db = createSeed()
  const version = db.versions.filter((v) => v.ledger_id === 'led-a').at(-1)!
  const run = db.parseRuns.find((r) => r.document_version_id === version.document_version_id)!
  const own = <T extends { parse_run_id: string }>(items: T[]) => items.filter((item) => item.parse_run_id === run.parse_run_id)
  const cells = own(db.cells).map((cell) => {
    if (cell.cell_value_source_cell === 'C1') return { ...cell, cell_value_raw_value: null, cell_value_normalized_value: '0' }
    if (cell.cell_value_source_cell === 'D1') return { ...cell, cell_value_raw_value: '0', cell_value_normalized_value: '0' }
    return cell
  })
  return { document_version_id: version.document_version_id, parse_run_id: run.parse_run_id, sheets: own(db.sheets), rows: own(db.rows), cells }
}

function model() {
  const grid = gridWithZeros()
  return buildGridModel(grid, grid.sheets[0].version_sheet_id)
}

test('빈칸에서 바뀐 0만 표시해 두고 원래 0은 그대로 둔다', () => {
  const built = model()

  expect(built.byAddress.get('C1')).toMatchObject({ text: '0', blankZero: true })
  expect(built.byAddress.get('D1')).toMatchObject({ text: '0', blankZero: false })
})

test('격자는 빈칸에서 바뀐 0을 회색으로 칠하고 낭독기에 변환 사실을 읽어 준다', () => {
  render(<Grid label="빈칸 격자" model={model()} tabs={{ sheets: [], activeId: '', onChange: vi.fn() }} cursor={{ active: null, onActive: vi.fn() }} />)

  const blank = screen.getByRole('gridcell', { name: /^C1 / })
  const zero = screen.getByRole('gridcell', { name: /^D1 / })
  expect(blank.className).toContain('blank-zero')
  expect(blank.getAttribute('aria-label')).toContain('빈칸을 0으로 계산')
  expect(zero.className).not.toContain('blank-zero')
  expect(zero.getAttribute('aria-label')).not.toContain('빈칸')
})

test('fx 줄은 빈칸을 0으로 계산했다고 알리고, 원래 0은 원본 값을 보인다', () => {
  const built = model()

  const { unmount } = render(<CellBar cell={built.byAddress.get('C1')} organization="조직A" sheetName="OpEx" />)
  expect(screen.getByText('원본 빈칸 → 0으로 계산 · OpEx C1')).toBeTruthy()
  unmount()

  render(<CellBar cell={built.byAddress.get('D1')} organization="조직A" sheetName="OpEx" />)
  expect(screen.getByText('원본 “0” · OpEx D1')).toBeTruthy()
})

test('범례에 빈칸을 0으로 계산한 칸 표식이 있다', () => {
  render(<Legend items={[]} />)

  expect(screen.getByText('빈칸을 0으로 계산')).toBeTruthy()
})
