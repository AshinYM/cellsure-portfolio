import { fireEvent, render, screen } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import type { GridCellView, GridModel } from '../domain/grid'
import { Grid, type GridProps } from './Grid'

const letters = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'
const columns = [...letters, ...Array.from(letters, (letter) => `A${letter}`), 'BA', 'BB', 'BC', 'BD', 'BE']

function makeGrid(): GridModel {
  const byAddress = new Map<string, GridCellView>()
  const rows = Array.from({ length: 70 }, (_, index) => {
    const rowNo = index + 1
    const cells = columns.map((column) => {
      const cell = { address: `${column}${rowNo}`, text: '', numeric: false, autoFilled: false }
      byAddress.set(cell.address, cell)
      return cell
    })
    return { rowNo, cells }
  })
  return { columns, rows, byAddress, headerRows: [[{ label: '월별 금액', span: columns.length }]] }
}

function setupGrid() {
  const props: GridProps = {
    label: '검증 격자', model: makeGrid(), tabs: { sheets: [], activeId: '', onChange: vi.fn() }, cursor: { active: null, onActive: vi.fn() },
  }
  const view = render(<Grid {...props} />)
  const viewport = screen.getByRole('tabpanel', { name: '검증 격자' })
  Object.defineProperties(viewport, {
    clientWidth: { value: 420 },
    clientHeight: { value: 260 },
    scrollWidth: { value: 44 + columns.length * 92 },
    scrollHeight: { value: (70 + 2) * 28 },
  })
  return {
    viewport,
    reveal: (address: string) => view.rerender(<Grid {...props} reveal={{ address, nonce: 1 }} />),
  }
}

test('갭 목록에서 오른쪽 아래 셀을 선택하면 고정 행 번호와 머리글을 피해 두 축을 스크롤한다', () => {
  const { viewport, reveal } = setupGrid()
  expect(screen.queryByRole('gridcell', { name: /^AT65 / })).toBeNull()

  reveal('AT65')

  expect(viewport.scrollLeft).toBe(columns.indexOf('AT') * 92 - (420 - 44 - 92) / 2)
  expect(viewport.scrollTop).toBe(64 * 28 - (260 - 56 - 28) / 2)
  expect(screen.getByRole('gridcell', { name: /^AT65 / })).toBeTruthy()
})

test('이미 보이는 셀로 이동 요청을 받아도 현재 스크롤을 유지한다', () => {
  const { viewport, reveal } = setupGrid()
  viewport.scrollTop = 28
  viewport.scrollLeft = 92
  fireEvent.scroll(viewport)

  reveal('C4')

  expect(viewport.scrollLeft).toBe(92)
  expect(viewport.scrollTop).toBe(28)
})
