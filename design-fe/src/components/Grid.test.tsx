import { fireEvent, render, screen, within } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import type { CellMarks, GridCellView, GridModel } from '../domain/grid'
import { Grid, Legend, type GridProps } from './Grid'

/** 엑셀 100% 기본 행 높이와 열 폭(px) */
const ROW = 20
const COL = 64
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
    scrollWidth: { value: 44 + columns.length * COL },
    scrollHeight: { value: (70 + 2) * ROW },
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

  expect(viewport.scrollLeft).toBe(columns.indexOf('AT') * COL - (420 - 44 - COL) / 2)
  expect(viewport.scrollTop).toBe(64 * ROW - (260 - 2 * ROW - ROW) / 2)
  expect(screen.getByRole('gridcell', { name: /^AT65 / })).toBeTruthy()
})

test('이미 보이는 셀로 이동 요청을 받아도 현재 스크롤을 유지한다', () => {
  const { viewport, reveal } = setupGrid()
  viewport.scrollTop = ROW
  viewport.scrollLeft = COL
  fireEvent.scroll(viewport)

  reveal('C4')

  expect(viewport.scrollLeft).toBe(COL)
  expect(viewport.scrollTop).toBe(ROW)
})

function widthOf(column: string) {
  return Number(screen.getByRole('separator', { name: `${column} 열 너비` }).getAttribute('aria-valuenow'))
}

test('열 머리 경계를 끌면 그 열만 엑셀처럼 넓어지고 좁아진다', () => {
  // Arrange
  setupGrid()
  const handle = screen.getByRole('separator', { name: 'B 열 너비' })

  // Act
  fireEvent.mouseDown(handle, { clientX: 100, button: 0 })
  fireEvent.mouseMove(window, { clientX: 160 })
  fireEvent.mouseUp(window, { clientX: 160 })

  // Assert
  expect(widthOf('B')).toBe(COL + 60)
  expect(widthOf('C')).toBe(COL)
})

test('열 너비는 최소 너비 아래로 줄지 않는다', () => {
  setupGrid()
  const handle = screen.getByRole('separator', { name: 'B 열 너비' })

  fireEvent.mouseDown(handle, { clientX: 300, button: 0 })
  fireEvent.mouseMove(window, { clientX: 0 })
  fireEvent.mouseUp(window, { clientX: 0 })

  expect(widthOf('B')).toBe(24)
})

test('열 경계에서 방향키로 너비를 조절한다(Shift는 크게)', () => {
  setupGrid()
  const handle = screen.getByRole('separator', { name: 'B 열 너비' })

  fireEvent.keyDown(handle, { key: 'ArrowRight' })
  fireEvent.keyDown(handle, { key: 'ArrowRight', shiftKey: true })
  fireEvent.keyDown(handle, { key: 'ArrowLeft' })

  expect(widthOf('B')).toBe(COL + 8 + 32 - 8)
})

test('열 경계를 두 번 누르면 그 열의 가장 긴 내용에 맞춘다', () => {
  // Arrange: B1에 잘릴 만큼 긴 글을 둔다
  const model = makeGrid()
  const long = { ...model.rows[0].cells[1], text: '음성기본료 — 가입 회선 수 월 26,672회선 × 회선당 월 11,000원' }
  const rows = [{ ...model.rows[0], cells: model.rows[0].cells.map((cell, index) => (index === 1 ? long : cell)) }, ...model.rows.slice(1)]
  render(<Grid label="맞춤 격자" model={{ ...model, rows, columnWidths: { B: 92 } }} tabs={{ sheets: [], activeId: '', onChange: vi.fn() }} cursor={{ active: null, onActive: vi.fn() }} />)

  // Act
  fireEvent.doubleClick(screen.getByRole('separator', { name: 'B 열 너비' }))

  // Assert
  expect(widthOf('B')).toBeGreaterThan(300)
})

test('표식이 붙은 숫자 칸도 원본 열 폭을 그대로 유지한다(widenForMarks 제거)', () => {
  // Arrange: 원본 열 폭 93px인 B열의 B1에 갭 표식과 금액
  const model = makeGrid()
  const amount = { ...model.rows[0].cells[1], text: '433,231', numeric: true }
  const rows = [{ ...model.rows[0], cells: model.rows[0].cells.map((cell, index) => (index === 1 ? amount : cell)) }, ...model.rows.slice(1)]
  const marks = new Map<string, CellMarks>([['B1', { planGap: true, estimateGap: true, reasonLinked: true }]])

  // Act
  render(<Grid label="표식 격자" model={{ ...model, rows, columnWidths: { B: 93, C: 93 } }} marks={marks} tabs={{ sheets: [], activeId: '', onChange: vi.fn() }} cursor={{ active: null, onActive: vi.fn() }} />)

  // Assert: 글자 표식이 사라졌으므로 원본 열 폭 그대로 유지한다
  expect(widthOf('B')).toBe(93)
  expect(widthOf('C')).toBe(93)
})

test('격자 칸은 글자 표식(계·추·!·소·◆) 없이 채우기·테두리 클래스와 접근성 라벨로 상태를 구분한다', () => {
  // Arrange: B1=미소명 갭(빨강), C1=소명 연결(초록)+고른 소명(테두리), D1=확인 필요(노랑)
  const model = makeGrid()
  const row0 = {
    ...model.rows[0],
    cells: model.rows[0].cells.map((cell, index) => {
      if (index === 1) return { ...cell, text: '120', numeric: true }
      if (index === 2) return { ...cell, text: '260', numeric: true }
      if (index === 3) return { ...cell, text: '3O', numeric: false }
      return cell
    }),
  }
  const marks = new Map<string, CellMarks>([
    ['B1', { planGap: true }],
    ['C1', { planGap: true, estimateGap: true, reasonLinked: true, highlighted: true }],
    ['D1', { needsReview: true }],
  ])

  // Act
  render(<Grid label="색 규칙 격자" model={{ ...model, rows: [row0, ...model.rows.slice(1)] }} marks={marks} tabs={{ sheets: [], activeId: '', onChange: vi.fn() }} cursor={{ active: null, onActive: vi.fn() }} />)

  // Assert: 글자 표식 없음 + 색/테두리 전환 클래스 + 화면낭독기 문구 유지
  const redCell = screen.getByRole('gridcell', { name: /^B1 / })
  expect(redCell.textContent).toBe('120')
  expect(redCell.classList.contains('plan')).toBe(true)
  expect(redCell.classList.contains('linked')).toBe(false)
  expect(redCell.getAttribute('aria-label')).toContain('계획 대비 갭')

  const greenCell = screen.getByRole('gridcell', { name: /^C1 / })
  expect(greenCell.textContent).toBe('260')
  expect(greenCell.classList.contains('plan')).toBe(true)
  expect(greenCell.classList.contains('est')).toBe(true)
  expect(greenCell.classList.contains('linked')).toBe(true)
  expect(greenCell.classList.contains('hl')).toBe(true)
  expect(greenCell.getAttribute('aria-label')).toContain('계획 대비 갭, 추정 변경 갭, 소명 연결, 고른 소명의 셀')

  const yellowCell = screen.getByRole('gridcell', { name: /^D1 / })
  expect(yellowCell.textContent).toBe('3O')
  expect(yellowCell.classList.contains('check')).toBe(true)
  expect(yellowCell.getAttribute('aria-label')).toContain('확인 필요')
})

test('표식 있는 칸에 마우스를 올리거나 키보드로 머물면 엑셀 메모 상자에 갭 종류·비교 금액·소명 첫 줄을 보인다', () => {
  const model = makeGrid()
  const row0 = {
    ...model.rows[0],
    cells: model.rows[0].cells.map((cell, index) => (index === 1 ? { ...cell, text: '120', numeric: true } : cell)),
  }
  const marks = new Map<string, CellMarks>([
    ['B1', {
      planGap: true,
      estimateGap: true,
      reasonLinked: true,
      note: {
        kinds: ['계획 대비 갭', '추정 변경 갭'],
        comparisons: ['계획 100 (+20)', '승인 추정 110 (+10)'],
        reason: '신규 파트너 계약 증가',
      },
    }],
  ])

  render(<Grid label="메모 격자" model={{ ...model, rows: [row0, ...model.rows.slice(1)] }} marks={marks} tabs={{ sheets: [], activeId: '', onChange: vi.fn() }} cursor={{ active: null, onActive: vi.fn() }} />)

  // 표식 없는 칸은 메모 상자가 뜨지 않는다
  fireEvent.mouseEnter(screen.getByRole('gridcell', { name: /^C1 / }))
  expect(screen.queryByRole('tooltip')).toBeNull()

  // 마우스 올림 → 메모 상자 표시
  const gapCell = screen.getByRole('gridcell', { name: /^B1 / })
  fireEvent.mouseEnter(gapCell)
  const tip = screen.getByRole('tooltip')
  expect(tip.textContent).toContain('계획 대비 갭')
  expect(tip.textContent).toContain('추정 변경 갭')
  expect(tip.textContent).toContain('계획 100 (+20)')
  expect(tip.textContent).toContain('승인 추정 110 (+10)')
  expect(tip.textContent).toContain('신규 파트너 계약 증가')

  // 마우스 떠남 → 닫힘
  fireEvent.mouseLeave(gapCell)
  expect(screen.queryByRole('tooltip')).toBeNull()

  // 키보드 포커스 → 메모 상자 표시, Escape로 닫힘
  fireEvent.focus(gapCell)
  expect(screen.getByRole('tooltip').textContent).toContain('신규 파트너 계약 증가')
  fireEvent.keyDown(gapCell, { key: 'Escape' })
  expect(screen.queryByRole('tooltip')).toBeNull()
})

test('범례는 글자 표식(계·추·!·소) 없이 엑셀 채우기 색과 테두리로 설명한다', () => {
  render(<Legend items={['plan', 'estimate', 'linked', 'check']} />)
  const legend = screen.getByRole('list', { name: '격자 표식' })
  const text = legend.textContent ?? ''

  expect(text).toContain('계획 대비')
  expect(text).toContain('추정 변경')
  expect(text).toContain('소명 연결')
  expect(text).toContain('확인 필요')
  expect(text).not.toContain('빗금')
  expect(text).not.toContain('점 무늬')
  expect(text).not.toContain('점선')
  expect(within(legend).queryByText('계')).toBeNull()
  expect(within(legend).queryByText('추')).toBeNull()
  expect(within(legend).queryByText('!')).toBeNull()
  expect(within(legend).queryByText('소')).toBeNull()
})

test('collapsibleMeta가 켜지면 보조 메타 열을 기본 접고 버튼으로 펼치거나 접힌 셀 이동 시 자동으로 펼친다', () => {
  const cols = ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H']
  const byAddress = new Map<string, GridCellView>()
  const cells = cols.map((column) => {
    const isNum = column === 'H'
    const cell: GridCellView = {
      address: `${column}5`,
      text: isNum ? '3,418,200' : `${column}값`,
      numeric: isNum,
      autoFilled: false,
      value: isNum ? '3418200' : undefined,
    }
    byAddress.set(cell.address, cell)
    return cell
  })
  const model: GridModel = {
    columns: cols,
    columnWidths: { A: 109, B: 109, C: 186, D: 186, E: 95, F: 308, G: 26, H: 93 },
    headerRows: [cols.map((c) => ({ label: `${c}제목`, span: 1 }))],
    rows: [{ rowNo: 5, cells }],
    byAddress,
  }
  const props: GridProps = {
    label: '메타 접기 격자',
    model,
    collapsibleMeta: true,
    tabs: { sheets: [], activeId: 's1', onChange: vi.fn() },
    cursor: { active: null, onActive: vi.fn() },
  }

  const view = render(<Grid {...props} />)
  // 기본은 C~G 접힘: H 열이 바로 보이고 F 열은 숨겨짐
  expect(screen.getByRole('columnheader', { name: 'H' })).toBeTruthy()
  expect(screen.queryByRole('columnheader', { name: 'F' })).toBeNull()

  // 버튼으로 펼치기
  fireEvent.click(screen.getByRole('button', { name: /메타 열 펼치기/ }))
  expect(screen.getByRole('columnheader', { name: 'F' })).toBeTruthy()

  // 다시 접기
  fireEvent.click(screen.getByRole('button', { name: /메타 열 접기/ }))
  expect(screen.queryByRole('columnheader', { name: 'F' })).toBeNull()

  // 접힌 F5로 이동(reveal) 요청이 오면 자동으로 펼쳐 F 열이 나타난다
  view.rerender(<Grid {...props} reveal={{ address: 'F5', nonce: 1 }} />)
  expect(screen.getByRole('columnheader', { name: 'F' })).toBeTruthy()

  fireEvent.click(screen.getByRole('button', { name: /메타 열 접기/ }))
  expect(screen.queryByRole('columnheader', { name: 'F' })).toBeNull()

  // 같은 주소로 다시 이동하는 새 요청에는 응답한다.
  view.rerender(<Grid {...props} reveal={{ address: 'F5', nonce: 2 }} />)
  expect(screen.getByRole('columnheader', { name: 'F' })).toBeTruthy()

  // 이름 상자로 접힌 셀을 지정하면, 펼쳐진 열의 위치에 맞춰 스크롤한다.
  fireEvent.click(screen.getByRole('button', { name: /메타 열 접기/ }))
  const viewport = screen.getByRole('tabpanel', { name: props.label })
  Object.defineProperty(viewport, 'clientWidth', { value: 420 })
  viewport.scrollLeft = 0
  const nameBox = screen.getByRole('textbox', { name: '이름 상자' })
  fireEvent.change(nameBox, { target: { value: 'F5' } })
  fireEvent.keyDown(nameBox, { key: 'Enter' })
  expect(screen.getByRole('columnheader', { name: 'F' })).toBeTruthy()
  expect(props.cursor.onActive).toHaveBeenCalledWith('F5')
  expect(viewport.scrollLeft).toBeGreaterThan(0)
})
