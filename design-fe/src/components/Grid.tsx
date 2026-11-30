import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent, type MouseEvent } from 'react'
import type { Sheet } from '../api/schema'
import { spokenAmount } from '../domain/format'
import { parseAddress, rectangle, step, tabStopOf, visibleRange, type CellMarks, type GridCellView, type GridModel } from '../domain/grid'

const ROW_HEIGHT = 28
const ROW_NUMBER_WIDTH = 44
const FALLBACK_VIEWPORT = 560
const NO_MARKS: CellMarks = {}

/** 가상 스크롤이나 셀 표식 변경이 열 너비를 바꾸지 않도록 시트 전체에서 한 번 계산한다. */
function columnWidths(model: GridModel) {
  const original = model.columns.map((column) => {
    const width = model.columnWidths?.[column]
    return typeof width === 'number' && Number.isFinite(width) && width > 0 ? width : undefined
  })
  const widths = original.map((width) => width ?? 92)
  if (original.every((width) => width !== undefined)) return [ROW_NUMBER_WIDTH, ...widths]
  for (const { cells } of model.rows) {
    cells.forEach(({ text, numeric }, index) => {
      if (original[index] !== undefined) return
      const textWidth = [...text.slice(0, 40)].reduce((width, char) => width + (/[^\x00-\x7F]/.test(char) ? 13 : 7), 0)
      widths[index] = Math.min(288, Math.max(widths[index], textWidth + (numeric ? 92 : 18)))
    })
  }
  return [ROW_NUMBER_WIDTH, ...widths]
}

export type GridTabs = {
  sheets: Sheet[]
  activeId: string
  onChange: (sheetId: string) => void
}

/** 지금 보고 있는 셀(셀 해석 바에 뜨는 셀) */
export type GridCursor = {
  active: string | null
  onActive: (address: string) => void
}

/** 여러 셀 선택 모드(갭 확인·소명 작성). 조건에 맞는 셀만 고를 수 있다 */
export type GridMultiSelect = {
  selected: ReadonlySet<string>
  onChange: (next: Set<string>) => void
  isSelectable?: (address: string) => boolean
}

export type GridProps = {
  label: string
  tabs: GridTabs
  model: GridModel
  marks?: ReadonlyMap<string, CellMarks>
  cursor: GridCursor
  multiSelect?: GridMultiSelect
  /** 목록에서 고른 셀로 스크롤한다. 같은 셀을 다시 고를 수 있게 nonce를 함께 받는다 */
  reveal?: { address: string; nonce: number } | null
}

function markWords(marks: CellMarks): string {
  return [marks.planGap && '계획 대비 갭', marks.estimateGap && '추정 변경 갭', marks.needsReview && '확인 필요', marks.reasonLinked && '소명 연결', marks.highlighted && '고른 소명의 셀']
    .filter(Boolean)
    .join(', ')
}

function cellClass(cell: GridCellView, marks: CellMarks, isCursor: boolean): string | undefined {
  const names = [
    cell.numeric && 'num', cell.autoFilled && 'auto', marks.planGap && 'plan', marks.estimateGap && 'est', marks.needsReview && 'check',
    marks.reasonLinked && 'linked', marks.memo && 'memo', marks.highlighted && 'hl', isCursor && 'cursor',
  ].filter(Boolean)
  return names.length > 0 ? names.join(' ') : undefined
}

/** 여러 셀 선택: 클릭은 한 칸, Ctrl(⌘) 클릭은 더하기·빼기, 끌기는 직사각형. 행·월 머리글 일괄 선택은 두지 않는다(P M3-4). */
function useMultiSelect(model: GridModel, multiSelect: GridMultiSelect | undefined) {
  const dragAnchor = useRef<string | null>(null)
  const enabled = multiSelect !== undefined
  const canSelect = (address: string) => enabled && (multiSelect.isSelectable?.(address) ?? true)

  useEffect(() => {
    const stop = () => (dragAnchor.current = null)
    window.addEventListener('mouseup', stop)
    return () => window.removeEventListener('mouseup', stop)
  }, [])

  const toggle = (address: string) => {
    if (!enabled || !canSelect(address)) return
    const next = new Set(multiSelect.selected)
    if (next.has(address)) next.delete(address)
    else next.add(address)
    multiSelect.onChange(next)
  }
  const press = (event: MouseEvent, address: string) => {
    if (!enabled || !canSelect(address)) return
    if (event.ctrlKey || event.metaKey) return toggle(address)
    dragAnchor.current = address
    multiSelect.onChange(new Set([address]))
  }
  const dragOver = (address: string) => {
    if (enabled && dragAnchor.current) multiSelect.onChange(new Set(rectangle(model, dragAnchor.current, address).filter(canSelect)))
  }
  const clear = () => enabled && multiSelect.onChange(new Set())
  return { enabled, toggle, press, dragOver, clear, isSelected: (address: string) => enabled && multiSelect.selected.has(address) }
}

function GridHead({ model }: { model: GridModel }) {
  return (
    <thead>
      <tr aria-rowindex={1}>
        <th className="corner" style={{ top: 0 }} aria-hidden="true" />
        {model.columns.map((column) => <th key={column} scope="col" style={{ top: 0 }}>{column}</th>)}
      </tr>
      {model.headerRows.map((headerRow, index) => (
        <tr key={index} aria-rowindex={index + 2}>
          <th className="corner" style={{ top: (index + 1) * ROW_HEIGHT }} aria-hidden="true" />
          {headerRow.map((header, position) => <th key={position} colSpan={header.span ?? 1} style={{ top: (index + 1) * ROW_HEIGHT }}>{header.label}</th>)}
        </tr>
      ))}
    </thead>
  )
}

function Spacer({ rows, columns }: { rows: number; columns: number }) {
  if (rows <= 0) return null
  return <tr aria-hidden="true"><td colSpan={columns} style={{ height: rows * ROW_HEIGHT, padding: 0, border: 0 }} /></tr>
}

type CellState = { isSelected: boolean; isCursor: boolean; isTabStop: boolean }

type CellHandlers = {
  onMouseDown: (event: MouseEvent, address: string) => void
  onMouseEnter: (address: string) => void
  onFocus: (address: string) => void
  onKeyDown: (event: KeyboardEvent, address: string) => void
}

type CellProps = { cell: GridCellView; marks: CellMarks; state: CellState; handlers: CellHandlers }

function GridCell({ cell, marks, state: { isSelected, isCursor, isTabStop }, handlers: { onMouseDown, onMouseEnter, onFocus, onKeyDown } }: CellProps) {
  const words = markWords(marks)
  return (
    <td
      role="gridcell"
      data-address={cell.address}
      className={cellClass(cell, marks, isCursor)}
      aria-selected={isSelected}
      aria-label={`${cell.address} ${cell.text ? spokenAmount(cell.text) : '빈 칸'}${words ? ', ' + words : ''}`}
      tabIndex={isTabStop ? 0 : -1}
      onMouseDown={(event) => onMouseDown(event, cell.address)}
      onMouseEnter={() => onMouseEnter(cell.address)}
      onFocus={() => onFocus(cell.address)}
      onKeyDown={(event) => onKeyDown(event, cell.address)}
    >
      <span className="grid-cell-content">
        {words && (
          <span className="marks" aria-hidden="true">
            {marks.planGap && <span className="mark">계</span>}
            {marks.estimateGap && <span className="mark">추</span>}
            {marks.needsReview && <span className="mark">!</span>}
            {marks.reasonLinked && <span className="mark neutral">소</span>}
            {marks.highlighted && <span className="mark on">◆</span>}
          </span>
        )}
        <span className="grid-cell-value" title={cell.text || undefined}>{cell.text}</span>
      </span>
    </td>
  )
}

/** 이미 보이는 셀은 움직이지 않고, 바깥 셀은 가급적 보이는 범위의 가운데에 놓는다. */
function revealOffset(start: number, size: number, offset: number, visibleSize: number): number {
  if (visibleSize <= 0 || (start >= offset && start + Math.min(size, visibleSize) <= offset + visibleSize)) return offset
  return Math.max(0, start - Math.max(0, (visibleSize - size) / 2))
}

/** 고정 머리글과 행 번호를 제외한 영역에 셀이 보이도록 스크롤한다. */
function useViewport(model: GridModel, widths: readonly number[]) {
  const scroller = useRef<HTMLDivElement>(null)
  const [scrollTop, setScrollTop] = useState(0)
  const [height, setHeight] = useState(FALLBACK_VIEWPORT)

  useLayoutEffect(() => {
    const element = scroller.current
    if (!element || typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(() => setHeight(element.clientHeight || FALLBACK_VIEWPORT))
    observer.observe(element)
    return () => observer.disconnect()
  }, [])

  const scrollToCell = (address: string) => {
    const element = scroller.current
    const position = parseAddress(address)
    if (!element || !position || !model.byAddress.has(address)) return
    const rowIndex = model.rows.findIndex(({ rowNo }) => rowNo === position.row)
    const columnIndex = model.columns.indexOf(position.column)
    if (rowIndex < 0 || columnIndex < 0) return

    const visibleHeight = (element.clientHeight || FALLBACK_VIEWPORT) - (model.headerRows.length + 1) * ROW_HEIGHT
    const nextTop = revealOffset(rowIndex * ROW_HEIGHT, ROW_HEIGHT, element.scrollTop, visibleHeight)
    if (nextTop !== element.scrollTop) {
      element.scrollTop = nextTop
      setScrollTop(element.scrollTop)
    }

    // 첫 번째 너비는 가로 스크롤에도 남는 행 번호다.
    const left = widths.slice(1, columnIndex + 1).reduce((sum, width) => sum + width, 0)
    const visibleWidth = element.clientWidth - widths[0]
    const nextLeft = revealOffset(left, widths[columnIndex + 1], element.scrollLeft, visibleWidth)
    if (nextLeft !== element.scrollLeft) element.scrollLeft = nextLeft
  }
  return { scroller, scrollTop, setScrollTop, range: visibleRange(scrollTop, height, ROW_HEIGHT, model.rows.length), scrollToCell }
}

type NavigationInput = {
  model: GridModel
  cursor: GridCursor
  multi: ReturnType<typeof useMultiSelect>
  viewport: ReturnType<typeof useViewport>
}

/** 마우스·키보드로 칸을 옮기고 고른다. 방향키로 옮긴 셀은 가상 스크롤로 새로 그려진 뒤에 포커스를 준다. */
function useCellNavigation({ model, cursor, multi, viewport }: NavigationInput) {
  const { active, onActive } = cursor
  const { scroller, scrollTop, scrollToCell } = viewport
  const wantsFocus = useRef(false)

  useEffect(() => {
    if (!wantsFocus.current || !active) return
    wantsFocus.current = false
    scroller.current?.querySelector<HTMLElement>(`[data-address="${active}"]`)?.focus({ preventScroll: true })
  }, [active, scrollTop, scroller])

  const onMouseDown = (event: MouseEvent, address: string) => {
    onActive(address)
    multi.press(event, address)
  }
  const onKeyDown = (event: KeyboardEvent, address: string) => {
    if (event.key.startsWith('Arrow')) {
      event.preventDefault()
      const next = step(model, address, event.key)
      wantsFocus.current = next !== address // 끝 칸에서는 옮길 곳이 없어 포커스를 다시 줄 일도 없다.
      scrollToCell(next)
      onActive(next)
    } else if ((event.key === ' ' || event.key === 'Enter') && multi.enabled) {
      event.preventDefault()
      multi.toggle(address)
    } else if (event.key === 'Escape') {
      multi.clear()
    }
  }
  return { onMouseDown, onKeyDown }
}

function SheetTabs({ tabs, panelId }: { tabs: GridTabs; panelId: string }) {
  const { sheets, activeId, onChange } = tabs
  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const move = event.key === 'ArrowRight' ? 1 : event.key === 'ArrowLeft' ? -1 : 0
    const next = sheets[sheets.findIndex((s) => s.version_sheet_id === activeId) + move]
    if (move === 0 || !next) return
    event.preventDefault()
    onChange(next.version_sheet_id)
    event.currentTarget.querySelector<HTMLElement>(`[data-sheet="${next.version_sheet_id}"]`)?.focus()
  }
  return (
    <div className="sheet-tabs" role="tablist" aria-label="시트" onKeyDown={onKeyDown}>
      {sheets.map((sheet) => (
        <button key={sheet.version_sheet_id} type="button" role="tab" data-sheet={sheet.version_sheet_id} aria-controls={panelId} aria-selected={sheet.version_sheet_id === activeId} tabIndex={sheet.version_sheet_id === activeId ? 0 : -1} onClick={() => onChange(sheet.version_sheet_id)}>
          {sheet.version_sheet_sheet_name}
        </button>
      ))}
    </div>
  )
}

type RowsProps = {
  model: GridModel
  range: { start: number; end: number }
  headRows: number
  marks?: ReadonlyMap<string, CellMarks>
  active: string | null
  tabStop: string | null
  multi: ReturnType<typeof useMultiSelect>
  handlers: CellHandlers
}

function GridRows({ model, range, headRows, marks, active, tabStop, multi, handlers }: RowsProps) {
  return model.rows.slice(range.start, range.end).map((row, offset) => (
    <tr key={row.rowNo} aria-rowindex={headRows + range.start + offset + 1}>
      <th scope="row">{row.rowNo}</th>
      {row.cells.map((cell) => (
        <GridCell
          key={cell.address} cell={cell} marks={marks?.get(cell.address) ?? NO_MARKS} handlers={handlers}
          state={{ isSelected: multi.enabled ? multi.isSelected(cell.address) : cell.address === active, isCursor: multi.enabled && cell.address === active, isTabStop: cell.address === tabStop }}
        />
      ))}
    </tr>
  ))
}

/** CP-01 엑셀형 격자. 읽기 전용이며 값 편집·붙여넣기·행 추가가 없다(GR-1). */
export function Grid({ label, tabs, model, marks, cursor, multiSelect, reveal }: GridProps) {
  const multi = useMultiSelect(model, multiSelect)
  const columns = useMemo(() => columnWidths(model), [model])
  const viewport = useViewport(model, columns)
  const { scroller, setScrollTop, range, scrollToCell } = viewport
  const navigation = useCellNavigation({ model, cursor, multi, viewport })
  const tableWidth = columns.reduce((width, column) => width + column, 0)

  // 목록에서 셀을 고를 때(nonce)만 스크롤한다. 저장 뒤 다시 불러와 모델이 바뀌어도 보던 자리를 지킨다.
  useEffect(() => {
    if (reveal) scrollToCell(reveal.address)
  }, [reveal?.address, reveal?.nonce]) // eslint-disable-line react-hooks/exhaustive-deps

  const handlers: CellHandlers = { ...navigation, onMouseEnter: multi.dragOver, onFocus: (address) => address !== cursor.active && cursor.onActive(address) }
  const panelId = useId()
  const columnCount = model.columns.length + 1
  // 낭독기가 읽는 행 번호는 머리글(열 이름 한 줄 + 양식 머리글)을 포함해 1부터 센다.
  const headRows = model.headerRows.length + 1
  return (
    <div className="grid">
      <div className="grid-scroll" id={panelId} role="tabpanel" aria-label={label} ref={scroller} onScroll={(event) => setScrollTop(event.currentTarget.scrollTop)}>
        <table role="grid" aria-label={label} aria-readonly="true" aria-multiselectable={multi.enabled || undefined} aria-rowcount={headRows + model.rows.length} style={{ width: tableWidth }}>
          <colgroup>{columns.map((width, index) => <col key={index} style={{ width }} />)}</colgroup>
          <GridHead model={model} />
          <tbody>
            <Spacer rows={range.start} columns={columnCount} />
            <GridRows model={model} range={range} headRows={headRows} marks={marks} active={cursor.active} tabStop={tabStopOf(model, range, cursor.active)} multi={multi} handlers={handlers} />
            <Spacer rows={model.rows.length - range.end} columns={columnCount} />
          </tbody>
        </table>
      </div>
      <SheetTabs tabs={tabs} panelId={panelId} />
    </div>
  )
}

export type LegendItem = 'plan' | 'estimate' | 'check' | 'linked'
const LEGEND: Record<LegendItem, { mark: string; text: string; neutral?: boolean }> = {
  plan: { mark: '계', text: '계획 대비 갭(빗금)' },
  estimate: { mark: '추', text: '추정 변경 갭(점)' },
  check: { mark: '!', text: '확인 필요(점선, 소명 대상 아님)' },
  linked: { mark: '소', text: '소명 연결', neutral: true },
}

export function Legend({ items }: { items: LegendItem[] }) {
  return (
    <ul className="legend" aria-label="격자 표식">
      {items.map((item) => (
        <li key={item}><span className={LEGEND[item].neutral ? 'mark neutral' : 'mark'}>{LEGEND[item].mark}</span>{LEGEND[item].text}</li>
      ))}
      <li>회색 칸은 코드표로 자동 채운 칸</li>
    </ul>
  )
}
