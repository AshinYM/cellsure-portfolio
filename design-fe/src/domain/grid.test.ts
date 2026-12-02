import { expect, test } from 'vitest'
import type { Grid } from '../api/schema'
import { createSeed } from '../api/mock/seed'
import { buildGridModel, describeCell, filterGridColumns, foldableMetaColumns, parseAddress, rectangle, step, visibleRange, tabStopOf } from './grid'

function gridOfLatestOrgA(): Grid {
  const db = createSeed()
  const version = db.versions.filter((v) => v.ledger_id === 'led-a').at(-1)!
  const run = db.parseRuns.find((r) => r.document_version_id === version.document_version_id)!
  const own = <T extends { parse_run_id: string }>(items: T[]) => items.filter((item) => item.parse_run_id === run.parse_run_id)
  return { document_version_id: version.document_version_id, parse_run_id: run.parse_run_id, sheets: own(db.sheets), rows: own(db.rows), cells: own(db.cells) }
}

test('셀 주소를 열과 행으로 나눈다', () => {
  expect(parseAddress('E12')).toEqual({ column: 'E', row: 12 })
  expect(parseAddress('12E')).toBeNull()
})

test('원본과 같은 행·열 순서로 격자를 짠다', () => {
  const grid = gridOfLatestOrgA()

  const model = buildGridModel(grid, grid.sheets[0].version_sheet_id)

  expect(model.columns).toEqual(['A', 'B', 'C', 'D', 'E', 'F'])
  expect(model.rows.map((r) => r.rowNo)).toEqual([1, 2, 3, 4, 5])
  expect(model.rows[0].cells.map((c) => c.text)).toEqual(['T-01', '외주용역비', '100', '100', '120', '100'])
})

test('읽지 못한 값은 원본 표현을 보이고, 줄 밖의 글자 칸도 자리에 둔다', () => {
  const grid = gridOfLatestOrgA()

  const model = buildGridModel(grid, grid.sheets[0].version_sheet_id)

  expect(model.byAddress.get('F4')).toMatchObject({ text: '3O', numeric: true })
  expect(model.byAddress.get('B5')).toMatchObject({ text: '메모 글', numeric: false })
  expect(model.byAddress.get('B1')?.autoFilled).toBe(true)
})

test('없는 시트는 빈 격자다', () => {
  expect(buildGridModel(gridOfLatestOrgA(), 'none').rows).toEqual([])
})

test('수천 행에서도 보이는 구간만 그린다', () => {
  expect(visibleRange(0, 280, 28, 5000)).toEqual({ start: 0, end: 18 })
  expect(visibleRange(28000, 280, 28, 5000)).toEqual({ start: 992, end: 1018 })
  expect(visibleRange(999999, 280, 28, 5000).end).toBe(5000)
})

test('드래그한 두 셀 사이의 직사각형을 고른다', () => {
  const grid = gridOfLatestOrgA()
  const model = buildGridModel(grid, grid.sheets[0].version_sheet_id)

  expect(rectangle(model, 'F3', 'E2')).toEqual(['E2', 'F2', 'E3', 'F3'])
  expect(rectangle(model, 'Z9', 'E2')).toEqual([])
  expect(rectangle(model, '??', 'E2')).toEqual([])
})

test('방향키는 한 칸씩 움직이고 끝에서는 멈춘다', () => {
  const grid = gridOfLatestOrgA()
  const model = buildGridModel(grid, grid.sheets[0].version_sheet_id)

  expect(step(model, 'E1', 'ArrowDown')).toBe('E2')
  expect(step(model, 'E1', 'ArrowUp')).toBe('E1')
  expect(step(model, 'F1', 'ArrowRight')).toBe('F1')
  expect(step(model, 'E1', 'ArrowLeft')).toBe('D1')
  expect(step(model, 'E1', 'Enter')).toBe('E1')
  expect(step(model, 'Z1', 'ArrowDown')).toBe('Z1')
})

test('셀의 기간·구분·단위를 읽는다', () => {
  const grid = gridOfLatestOrgA()
  const cell = grid.cells.find((c) => c.cell_value_source_cell === 'E1')!

  expect(describeCell(cell)).toEqual({ period: '2026년 4월', valueType: 'ESTIMATE', unit: '천원' })
})

test('탭으로 들어올 셀은 화면에 그려진 행 안에서 고른다', () => {
  const rows = Array.from({ length: 40 }, (_, index) => ({ rowNo: index + 1, cells: [{ address: `A${index + 1}` }] }))
  const model = { rows } as unknown as Parameters<typeof tabStopOf>[0]

  expect(tabStopOf(model, { start: 0, end: 10 }, null)).toBe('A1')
  expect(tabStopOf(model, { start: 0, end: 10 }, 'A5')).toBe('A5')
  // 고른 셀이 스크롤로 그려지지 않게 되면 보이는 첫 행으로 옮긴다.
  expect(tabStopOf(model, { start: 20, end: 30 }, 'A5')).toBe('A21')
  expect(tabStopOf({ rows: [] } as unknown as Parameters<typeof tabStopOf>[0], { start: 0, end: 0 }, null)).toBeNull()
})

test('layout.labels의 순수 숫자 문자열은 천 단위 쉼표를 붙인 숫자 칸으로 만들고 코드 열은 글자로 둔다', () => {
  const grid: Grid = {
    document_version_id: 'v1',
    parse_run_id: 'p1',
    sheets: [{
      version_sheet_id: 's1',
      parse_run_id: 'p1',
      version_sheet_sheet_name: '매출',
      version_sheet_sheet_order: 0,
      version_sheet_sheet_role: 'DATA',
      version_sheet_layout_snapshot: {
        columns: ['A', 'B', 'C', 'D', 'E'],
        header_rows: [[
          { label: '조직명', span: 1 },
          { label: '예산Code', span: 1 },
          { label: '계정코드', span: 1 },
          { label: "'25년 연간", span: 1 },
          { label: '1월', span: 1 },
        ]],
        labels: {
          A5: '사업부8',
          B5: '67740',
          C5: '12000',
          D5: '3418200',
          E5: '-12500.5',
        },
      },
    }],
    rows: [],
    cells: [],
  }

  const model = buildGridModel(grid, 's1')

  expect(model.byAddress.get('A5')).toMatchObject({ text: '사업부8', numeric: false })
  expect(model.byAddress.get('B5')).toMatchObject({ text: '67740', numeric: false })
  expect(model.byAddress.get('C5')).toMatchObject({ text: '12000', numeric: false })
  expect(model.byAddress.get('D5')).toMatchObject({ text: '3,418,200', numeric: true, value: '3418200' })
  expect(model.byAddress.get('E5')).toMatchObject({ text: '(12,500.5)', numeric: true, value: '-12500.5' })
})

test('앞쪽 보조 메타 열을 찾아 접으면 핵심 식별 열과 금액 열만 남고 머리글 span이 맞는다', () => {
  const grid: Grid = {
    document_version_id: 'v1',
    parse_run_id: 'p1',
    sheets: [{
      version_sheet_id: 's1',
      parse_run_id: 'p1',
      version_sheet_sheet_name: '매출',
      version_sheet_sheet_order: 0,
      version_sheet_sheet_role: 'DATA',
      version_sheet_layout_snapshot: {
        columns: ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H'],
        column_widths: { A: 109, B: 109, C: 186, D: 186, E: 95, F: 308, G: 26, H: 93 },
        header_rows: [[
          { label: '메타', span: 7 },
          { label: "'25년 연간", span: 1 },
        ]],
        labels: { A5: '사업부8', B5: '음성기본료', C5: '1200 기본료', D5: '소분류', E5: '담당자', F5: '긴 산출근거', H5: '3418200' },
      } as Grid['sheets'][number]['version_sheet_layout_snapshot'],
    }],
    rows: [],
    cells: [],
  }

  const model = buildGridModel(grid, 's1')
  const foldable = foldableMetaColumns(model)
  expect(foldable).toEqual(['C', 'D', 'E', 'F', 'G'])

  const folded = filterGridColumns(model, new Set(foldable))
  expect(folded.columns).toEqual(['A', 'B', 'H'])
  expect(folded.headerRows[0]).toEqual([{ label: '메타', span: 2 }, { label: "'25년 연간", span: 1 }])
  expect(folded.byAddress.get('H5')?.text).toBe('3,418,200')
  expect(folded.byAddress.has('F5')).toBe(false)
})
