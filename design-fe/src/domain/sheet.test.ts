import { expect, test } from 'vitest'
import type { GridModel, GridRowView } from './grid'
import { columnName, frozenColumnCount, jumpTarget, rangeLabel, resolveNameBox, selectionStats, tableToGridModel, toTsv } from './sheet'

// 3행 × 3열(A·B·C). A는 글자, B·C는 숫자. C3은 빈 칸.
function model(): GridModel {
  const rows: GridRowView[] = [1, 2, 3].map((rowNo) => ({
    rowNo,
    cells: ['A', 'B', 'C'].map((column) => {
      const address = `${column}${rowNo}`
      if (column === 'A') return { address, text: `조직${rowNo}`, numeric: false, autoFilled: false }
      if (address === 'C3') return { address, text: '', numeric: false, autoFilled: false }
      const value = column === 'B' ? String(rowNo * 10) : '(5)'
      return { address, text: value, numeric: true, autoFilled: false, value: column === 'B' ? String(rowNo * 10) : '-5.5' }
    }),
  }))
  return { columns: ['A', 'B', 'C'], headerRows: [], rows, byAddress: new Map(rows.flatMap((r) => r.cells.map((c) => [c.address, c]))) }
}

test('Ctrl+방향키와 Home·End는 시트 끝으로 옮긴다', () => {
  const m = model()
  expect(jumpTarget(m, 'B2', 'ArrowDown', { ctrl: true })).toBe('B3')
  expect(jumpTarget(m, 'B2', 'ArrowRight', { ctrl: true })).toBe('C2')
  expect(jumpTarget(m, 'B2', 'Home', { ctrl: false })).toBe('A2')
  expect(jumpTarget(m, 'B2', 'End', { ctrl: false })).toBe('C2')
  expect(jumpTarget(m, 'C3', 'Home', { ctrl: true })).toBe('A1')
  expect(jumpTarget(m, 'A1', 'End', { ctrl: true })).toBe('C3')
})

test('PageDown·PageUp은 한 화면만큼 옮기고 끝에서 멈춘다', () => {
  const m = model()
  expect(jumpTarget(m, 'B1', 'PageDown', { ctrl: false, pageRows: 2 })).toBe('B3')
  expect(jumpTarget(m, 'B3', 'PageUp', { ctrl: false, pageRows: 10 })).toBe('B1')
})

test('모르는 키는 제자리, 일반 방향키는 한 칸이다', () => {
  const m = model()
  expect(jumpTarget(m, 'B2', 'x', { ctrl: false })).toBe('B2')
  expect(jumpTarget(m, 'B2', 'ArrowUp', { ctrl: false })).toBe('B1')
})

test('범위 이름은 왼쪽 위:오른쪽 아래, 한 칸이면 주소 하나다', () => {
  expect(rangeLabel('C3', 'A1')).toBe('A1:C3')
  expect(rangeLabel('B2', 'B2')).toBe('B2')
})

test('선택 통계는 숫자 칸만 더하고 글자 칸은 개수에만 센다', () => {
  const stats = selectionStats(model(), ['A1', 'B1', 'B2', 'C1', 'C3'])
  expect(stats).toEqual({ count: 4, numericCount: 3, sum: '24.5', average: '8.1666' })
})

test('숫자 칸이 없으면 합계·평균이 없다', () => {
  expect(selectionStats(model(), ['A1', 'A2'])).toEqual({ count: 2, numericCount: 0, sum: null, average: null })
})

test('복사는 고른 직사각형을 행은 줄바꿈, 열은 탭으로 잇는다', () => {
  expect(toTsv(model(), ['A1', 'B1', 'A2', 'B2'])).toBe('조직1\t10\n조직2\t20')
  expect(toTsv(model(), [])).toBe('')
})

test('이름 상자는 소문자·공백을 받아 있는 주소로 옮긴다', () => {
  const m = model()
  expect(resolveNameBox(m, ' b2 ')).toBe('B2')
  expect(resolveNameBox(m, 'Z9')).toBeNull()
  expect(resolveNameBox(m, '합계')).toBeNull()
})

test('열 이름은 엑셀처럼 A…Z 다음 AA로 넘어간다', () => {
  expect([0, 25, 26, 27, 51, 52].map(columnName)).toEqual(['A', 'Z', 'AA', 'AB', 'AZ', 'BA'])
})

test('표를 시트로 바꾸면 첫 열은 행 이름, 나머지는 숫자 원값을 함께 싣는다', () => {
  const sheet = tableToGridModel(['조직', '1월', '비고'], [
    { cells: [{ text: 'ORG-A' }, { text: '(25)', value: '-25' }, { text: '이번 회차 승인' }] },
    { cells: [{ text: '합계' }, { text: '1,200', value: '1200' }, { text: '' }] },
    { cells: [{ text: 'ORG-D' }, { text: '—', numeric: true }, { text: '승인본 없음' }] },
  ])
  expect(sheet.columns).toEqual(['A', 'B', 'C'])
  expect(sheet.headerRows).toEqual([[{ label: '조직' }, { label: '1월' }, { label: '비고' }]])
  expect(sheet.rows.map((row) => row.rowNo)).toEqual([1, 2, 3])
  // 값이 없는 금액 칸(—)도 숫자 칸이다(오른쪽 정렬, 틀 고정 판단). 합계에는 들어가지 않는다.
  expect(sheet.byAddress.get('B3')).toMatchObject({ text: '—', numeric: true, value: undefined })
  expect(sheet.byAddress.get('A1')).toMatchObject({ text: 'ORG-A', rowLabel: true, numeric: false })
  expect(sheet.byAddress.get('B1')).toMatchObject({ text: '(25)', value: '-25', numeric: true })
  expect(sheet.byAddress.get('C2')).toMatchObject({ text: '', numeric: false })
  expect(selectionStats(sheet, ['B1', 'B2', 'B3']).sum).toBe('1175')
})

test('틀 고정은 앞쪽 글자 열을 너비 한도 안에서만 고정한다', () => {
  const m = model() // A는 글자 열, B부터 숫자
  expect(frozenColumnCount(m, [44, 120, 92, 92], 360)).toBe(1)
  expect(frozenColumnCount(m, [44, 400, 92, 92], 360)).toBe(0)
  const allText = { ...m, rows: m.rows.map((row) => ({ ...row, cells: row.cells.map((cell) => ({ ...cell, numeric: false })) })) }
  // 숫자 열이 없으면 기준으로 붙잡을 열도 없어 고정하지 않는다.
  expect(frozenColumnCount(allText, [44, 100, 100, 100], 360)).toBe(0)
  const lastNumeric = { ...allText, rows: allText.rows.map((row) => ({ ...row, cells: row.cells.map((cell) => ({ ...cell, numeric: cell.address.startsWith('C') })) })) }
  expect(frozenColumnCount(lastNumeric, [44, 100, 100, 100], 360)).toBe(2)
  expect(frozenColumnCount(lastNumeric, [44, 100, 100, 100], 150)).toBe(1)
})
