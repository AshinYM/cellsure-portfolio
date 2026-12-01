import { fireEvent, render, screen, within } from '@testing-library/react'
import { useState } from 'react'
import { afterEach, expect, test, vi } from 'vitest'
import type { GridModel, GridRowView } from '../domain/grid'
import { Grid } from './Grid'

// 3행 × 3열. A는 조직명, B·C는 금액(천원).
function model(): GridModel {
  const rows: GridRowView[] = [1, 2, 3].map((rowNo) => ({
    rowNo,
    cells: ['A', 'B', 'C'].map((column) => {
      const address = `${column}${rowNo}`
      if (column === 'A') return { address, text: `조직${rowNo}`, numeric: false, autoFilled: false }
      const value = String(rowNo * (column === 'B' ? 10 : 100))
      return { address, text: value, numeric: true, autoFilled: false, value }
    }),
  }))
  return { columns: ['A', 'B', 'C'], headerRows: [], rows, byAddress: new Map(rows.flatMap((r) => r.cells.map((c) => [c.address, c]))) }
}

function Sheet({ start = 'B1' }: { start?: string }) {
  const [active, setActive] = useState<string | null>(start)
  return (
    <Grid
      label="시험 시트" model={model()} cursor={{ active, onActive: setActive }}
      tabs={{ sheets: [], activeId: '', onChange: () => {} }}
      formula={<span>고른 칸 {active}</span>}
    />
  )
}

const cell = (address: string) => screen.getByRole('gridcell', { name: new RegExp(`^${address} `) })
const nameBox = () => screen.getByRole('textbox', { name: '이름 상자' }) as HTMLInputElement
const status = () => screen.getByRole('status', { name: '상태 표시줄' })

afterEach(() => vi.restoreAllMocks())

test('이름 상자와 수식 입력줄 자리에 고른 칸을 보인다', () => {
  render(<Sheet />)
  expect(nameBox().value).toBe('B1')
  expect(within(screen.getByRole('group', { name: '셀 해석' })).getByText('고른 칸 B1')).toBeTruthy()
})

test('Shift+방향키로 범위를 넓히면 이름 상자에 범위가, 상태 표시줄에 합계가 나온다', () => {
  render(<Sheet />)
  fireEvent.keyDown(cell('B1'), { key: 'ArrowDown', shiftKey: true })
  fireEvent.keyDown(cell('B2'), { key: 'ArrowRight', shiftKey: true })

  expect(nameBox().value).toBe('B1:C2')
  expect(cell('C1').getAttribute('aria-selected')).toBe('true')
  expect(within(status()).getByText(/합계 330/)).toBeTruthy()
  expect(within(status()).getByText(/개수 4/)).toBeTruthy()
})

test('Shift 없이 옮기면 범위가 풀린다', () => {
  render(<Sheet />)
  fireEvent.keyDown(cell('B1'), { key: 'ArrowDown', shiftKey: true })
  fireEvent.keyDown(cell('B2'), { key: 'ArrowDown' })
  expect(nameBox().value).toBe('B3')
  expect(within(status()).getByText('준비')).toBeTruthy()
})

test('Shift+클릭과 끌기로 범위를 고른다', () => {
  render(<Sheet start="A1" />)
  fireEvent.mouseDown(cell('C3'), { shiftKey: true })
  expect(nameBox().value).toBe('A1:C3')

  fireEvent.mouseDown(cell('B2'))
  fireEvent.mouseEnter(cell('C2'))
  fireEvent.mouseUp(window)
  expect(nameBox().value).toBe('B2:C2')
})

test('고른 칸의 열 문자와 행 번호를 강조한다', () => {
  render(<Sheet />)
  fireEvent.keyDown(cell('B1'), { key: 'ArrowDown', shiftKey: true })
  expect(screen.getByRole('columnheader', { name: 'B' }).classList.contains('active')).toBe(true)
  expect(screen.getByRole('columnheader', { name: 'C' }).classList.contains('active')).toBe(false)
  expect(screen.getByRole('rowheader', { name: '2' }).classList.contains('active')).toBe(true)
})

test('Ctrl+End·Ctrl+Home·Home으로 시트 끝과 행 처음으로 간다', () => {
  render(<Sheet />)
  fireEvent.keyDown(cell('B1'), { key: 'End', ctrlKey: true })
  expect(nameBox().value).toBe('C3')
  fireEvent.keyDown(cell('C3'), { key: 'Home' })
  expect(nameBox().value).toBe('A3')
  fireEvent.keyDown(cell('A3'), { key: 'Home', metaKey: true })
  expect(nameBox().value).toBe('A1')
})

test('Ctrl+A는 시트 전체를 고른다', () => {
  render(<Sheet />)
  fireEvent.keyDown(cell('B1'), { key: 'a', ctrlKey: true })
  expect(nameBox().value).toBe('A1:C3')
})

test('Ctrl+C는 고른 범위를 엑셀에 붙일 수 있는 글자로 복사한다', async () => {
  const writeText = vi.fn().mockResolvedValue(undefined)
  Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true })
  render(<Sheet start="A1" />)
  fireEvent.keyDown(cell('A1'), { key: 'ArrowRight', shiftKey: true })
  fireEvent.keyDown(cell('B1'), { key: 'c', metaKey: true })

  expect(writeText).toHaveBeenCalledWith('조직1\t10')
  expect(await within(status()).findByText('2칸을 복사했습니다')).toBeTruthy()
})

test('이름 상자에 주소를 치고 Enter를 누르면 그 칸으로 간다', () => {
  render(<Sheet />)
  fireEvent.change(nameBox(), { target: { value: 'c2' } })
  fireEvent.keyDown(nameBox(), { key: 'Enter' })
  expect(nameBox().value).toBe('C2')
  expect(screen.getByText('고른 칸 C2')).toBeTruthy()
})

test('이름 상자에 없는 주소를 치면 알리고 원래 칸을 지킨다', () => {
  render(<Sheet />)
  fireEvent.change(nameBox(), { target: { value: 'Z99' } })
  fireEvent.keyDown(nameBox(), { key: 'Enter' })
  expect(nameBox().getAttribute('aria-invalid')).toBe('true')
  expect(screen.getByText('고른 칸 B1')).toBeTruthy()
  fireEvent.keyDown(nameBox(), { key: 'Escape' })
  expect(nameBox().value).toBe('B1')
})

test('앞쪽 글자 열은 틀 고정으로 가로 스크롤에도 남는다', () => {
  render(<Sheet />)
  const label = screen.getByRole('gridcell', { name: /^A1 / })
  expect(label.classList.contains('frozen')).toBe(true)
  expect(label.style.left).toBe('44px')
  expect(screen.getByRole('columnheader', { name: 'A' }).classList.contains('frozen')).toBe(true)
  expect(cell('B1').classList.contains('frozen')).toBe(false)
})
