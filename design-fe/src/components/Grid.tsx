import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent, type MouseEvent, type ReactNode } from 'react'
import type { Sheet } from '../api/schema'
import { formatAmount, spokenAmount } from '../domain/format'
import { filterGridColumns, foldableMetaColumns, parseAddress, rectangle, tabStopOf, visibleRange, type CellMarks, type CellNote, type GridCellView, type GridModel } from '../domain/grid'
import { frozenColumnCount, jumpTarget, resolveNameBox, selectionStats, toTsv } from '../domain/sheet'
import { useSheetRange, type SheetRange } from './useSheetRange'

/** 엑셀 100% 화면의 기본 행 높이(15pt)와 열 폭(8.43자). CSS의 .grid --row와 같아야 한다 */
const ROW_HEIGHT = 20
const DEFAULT_COLUMN_WIDTH = 64
const ROW_NUMBER_WIDTH = 44
const FALLBACK_VIEWPORT = 560
const NO_MARKS: CellMarks = {}
/** 틀 고정으로 붙잡아 둘 앞쪽 글자 열의 최대 너비(px)와, 격자 너비 대비 최대 비율 */
const FROZEN_MAX_WIDTH = 360
const FROZEN_MAX_RATIO = 0.4
/** 장문 메타 열(중분류·소분류·거래내역 등)의 기본 표시 폭 상한(px). 경계 끌기·두 번 누르기로 언제든 넓힌다 */
const META_COLUMN_MAX_WIDTH = 140
/** 열 너비 조절 한도와 방향키 한 번에 바뀌는 양(px). 엑셀처럼 잘린 칸은 사용자가 넓혀서 본다 */
const COLUMN_MIN_WIDTH = 24
const COLUMN_MAX_WIDTH = 800
const RESIZE_STEP = 8
const RESIZE_STEP_LARGE = 32
const NO_RESIZE: ReadonlyMap<number, number> = new Map()

const clampWidth = (width: number) => Math.round(Math.min(COLUMN_MAX_WIDTH, Math.max(COLUMN_MIN_WIDTH, width)))

/** 11pt 엑셀 글꼴 기준으로 글자 수로 어림한 글자 폭(px) */
const textWidthOf = (text: string) => [...text].reduce((width, char) => width + (/[^\x00-\x7F]/.test(char) ? 15 : 8), 0)

/** 글자 수로 어림한 칸 너비. 표식(계·추)이 붙는 숫자 칸은 그 자리를 더 둔다 */
function estimateWidth(text: string, numeric: boolean) {
  return textWidthOf(text) + (numeric ? 92 : 18)
}

/** 열 경계를 두 번 눌렀을 때: 그 열에서 가장 긴 내용에 맞춘다 */
function fitWidth(model: GridModel, index: number) {
  return model.rows.reduce((width, { cells }) => {
    const cell = cells[index]
    return cell?.text ? Math.max(width, estimateWidth(cell.text, cell.numeric)) : width
  }, COLUMN_MIN_WIDTH)
}

/** 틀 고정 열의 왼쪽 위치(행 번호 열 바로 뒤부터). 고정하지 않는 열은 undefined */
type Frozen = { count: number; left: (columnIndex: number) => number | undefined }

/** 좁은 화면에서는 고정 열이 스크롤할 자리를 다 먹지 않게 격자 너비의 비율로도 막는다. 너비를 모르면(측정 전) 고정 한도만 쓴다. */
function frozenOf(model: GridModel, widths: readonly number[], viewportWidth: number): Frozen {
  const limit = viewportWidth > 0 ? Math.min(FROZEN_MAX_WIDTH, viewportWidth * FROZEN_MAX_RATIO) : FROZEN_MAX_WIDTH
  const count = frozenColumnCount(model, widths, limit)
  const lefts = widths.slice(0, count + 1).map((_, index) => widths.slice(0, index + 1).reduce((sum, width) => sum + width, 0))
  return { count, left: (columnIndex) => (columnIndex < count ? lefts[columnIndex] : undefined) }
}

/** 가상 스크롤이나 셀 표식 변경이 열 너비를 바꾸지 않도록 시트 전체에서 한 번 계산한다. */
function columnWidths(model: GridModel, capMeta = false) {
  const firstNumeric = capMeta
    ? model.columns.findIndex((_, index) => model.rows.some((row) => row.cells[index]?.numeric))
    : -1
  const original = model.columns.map((column, index) => {
    const width = model.columnWidths?.[column]
    if (typeof width !== 'number' || !Number.isFinite(width) || width <= 0) return undefined
    return firstNumeric > 0 && index < firstNumeric ? Math.min(META_COLUMN_MAX_WIDTH, width) : width
  })
  const widths = original.map((width) => width ?? DEFAULT_COLUMN_WIDTH)
  if (original.every((width) => width !== undefined)) return [ROW_NUMBER_WIDTH, ...widths]
  for (const { cells } of model.rows) {
    cells.forEach(({ text, numeric }, index) => {
      if (original[index] !== undefined) return
      const limit = firstNumeric > 0 && index < firstNumeric ? META_COLUMN_MAX_WIDTH : 288
      widths[index] = Math.min(limit, Math.max(widths[index], estimateWidth(text.slice(0, 40), numeric)))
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
  /** 수식 입력줄 자리(fx 옆)에 보일 고른 칸의 해석. 이름 상자는 격자가 그린다 */
  formula?: ReactNode
  /** 앞쪽 보조 메타 열이 많을 때 기본 접고 '메타 열 펼치기/접기' 토글을 제공한다 */
  collapsibleMeta?: boolean
  /** 선택 전 상태 표시줄에 기본 문구('준비')를 보일지. 기본은 참이다 */
  showIdleStatus?: boolean
  /** 끌기·Shift로 범위를 고르고 상태 표시줄에 평균·개수·합계를 보일지. 기본은 참. 버전 화면은 끈다(QA #36) */
  rangeSelect?: boolean
}

export const BLANK_ZERO_WORDS = '빈칸을 0으로 계산'

function markWords(marks: CellMarks): string {
  return [marks.planGap && '계획 대비 갭', marks.estimateGap && '추정 변경 갭', marks.needsReview && '확인 필요', marks.reasonLinked && '소명 연결', marks.highlighted && '고른 소명의 셀']
    .filter(Boolean)
    .join(', ')
}

function cellClass(cell: GridCellView, marks: CellMarks, isCursor: boolean, inRange = false): string | undefined {
  const names = [
    cell.numeric && 'num', cell.blankZero && 'blank-zero', cell.autoFilled && 'auto', marks.planGap && 'plan', marks.estimateGap && 'est', marks.needsReview && 'check',
    marks.reasonLinked && 'linked', marks.memo && 'memo', marks.highlighted && 'hl', isCursor && 'cursor', inRange && 'in-range',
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
  return { enabled, toggle, press, dragOver, clear, isSelected: (address: string) => enabled && multiSelect.selected.has(address), selectedCells: () => (enabled ? multiSelect.selected : new Set<string>()) }
}

type ColumnResizerProps = { column: string; width: number; focusable: boolean; onResize: (width: number) => void; onFit: () => void }

/** 열 머리 오른쪽 경계. 끌기·방향키(Shift는 크게)로 너비를 바꾸고, 두 번 누르면 내용에 맞춘다 */
function ColumnResizer({ column, width, focusable, onResize, onFit }: ColumnResizerProps) {
  const start = (event: MouseEvent<HTMLSpanElement>) => {
    if (event.button !== 0) return
    event.preventDefault()
    event.stopPropagation()
    const startX = event.clientX
    const move = (moved: globalThis.MouseEvent) => onResize(width + moved.clientX - startX)
    const end = (ended: globalThis.MouseEvent) => {
      move(ended)
      window.removeEventListener('mousemove', move)
      window.removeEventListener('mouseup', end)
    }
    window.addEventListener('mousemove', move)
    window.addEventListener('mouseup', end)
  }
  const key = (event: KeyboardEvent<HTMLSpanElement>) => {
    const step = event.shiftKey ? RESIZE_STEP_LARGE : RESIZE_STEP
    if (event.key === 'ArrowRight') onResize(width + step)
    else if (event.key === 'ArrowLeft') onResize(width - step)
    else return
    event.preventDefault()
    event.stopPropagation()
  }
  return (
    <span
      role="separator" aria-orientation="vertical" aria-label={`${column} 열 너비`} aria-valuenow={width} aria-valuemin={COLUMN_MIN_WIDTH} aria-valuemax={COLUMN_MAX_WIDTH}
      tabIndex={focusable ? 0 : -1} className="col-resize" title="끌어서 열 너비 조절 · 두 번 눌러 내용에 맞춤"
      onMouseDown={start} onKeyDown={key} onDoubleClick={onFit}
    />
  )
}

type GridHeadProps = { model: GridModel; activeColumns: ReadonlySet<string>; frozen: Frozen; widths: readonly number[]; onResize: (index: number, width: number) => void; onFit: (index: number) => void }

function GridHead({ model, activeColumns, frozen, widths, onResize, onFit }: GridHeadProps) {
  const headClass = (column: string, index: number) => [activeColumns.has(column) && 'active', index < frozen.count && 'frozen', index === frozen.count - 1 && 'frozen-edge'].filter(Boolean).join(' ') || undefined
  return (
    <thead>
      <tr aria-rowindex={1}>
        <th className="corner" style={{ top: 0 }} aria-hidden="true" />
        {model.columns.map((column, index) => (
          <th key={column} scope="col" aria-label={column} className={headClass(column, index)} style={{ top: 0, left: frozen.left(index) }}>
            {column}
            {/* 지금 고른 열의 경계만 Tab으로 들어간다(열마다 Tab이 멈추지 않게) */}
            <ColumnResizer column={column} width={widths[index + 1]} focusable={activeColumns.has(column)} onResize={(width) => onResize(index, width)} onFit={() => onFit(index)} />
          </th>
        ))}
      </tr>
      {model.headerRows.map((headerRow, index) => (
        <tr key={index} aria-rowindex={index + 2}>
          <th className="corner" style={{ top: (index + 1) * ROW_HEIGHT }} aria-hidden="true" />
          {headerRow.map((header, position) => {
            // 머리글 칸이 시작하는 열 번호. 한 칸짜리가 고정 열 안에 있으면 함께 고정한다.
            const start = headerRow.slice(0, position).reduce((sum, h) => sum + (h.span ?? 1), 0)
            const left = (header.span ?? 1) === 1 ? frozen.left(start) : undefined
            return <th key={position} colSpan={header.span ?? 1} className={left != null ? 'frozen' : undefined} style={{ top: (index + 1) * ROW_HEIGHT, left }}>{header.label}</th>
          })}
        </tr>
      ))}
    </thead>
  )
}

function Spacer({ rows, columns }: { rows: number; columns: number }) {
  if (rows <= 0) return null
  return <tr aria-hidden="true"><td colSpan={columns} style={{ height: rows * ROW_HEIGHT, padding: 0, border: 0 }} /></tr>
}

const MEMO_MAX_WIDTH = 280
const MEMO_EST_HEIGHT = 120
const MEMO_GAP = 8

function noteOf(marks: CellMarks): CellNote | null {
  if (marks.note && (marks.note.kinds.length > 0 || marks.note.comparisons.length > 0 || marks.note.reason)) return marks.note
  const kinds = [marks.planGap && '계획 대비 갭', marks.estimateGap && '추정 변경 갭', marks.needsReview && '확인 필요', marks.reasonLinked && '소명 연결']
    .filter((value): value is string => Boolean(value))
  return kinds.length > 0 ? { kinds, comparisons: [] } : null
}

function memoPosition(rect: DOMRect): { left: number; top: number } {
  const vw = window.innerWidth || 1280
  const vh = window.innerHeight || 800
  const maxWidth = Math.min(MEMO_MAX_WIDTH, vw - MEMO_GAP * 2)
  const rightSpace = vw - rect.right - MEMO_GAP
  const preferredLeft = rightSpace >= maxWidth ? rect.right + MEMO_GAP : rect.left - maxWidth - MEMO_GAP
  const left = Math.max(MEMO_GAP, Math.min(preferredLeft, vw - maxWidth - MEMO_GAP))
  const preferredTop = rect.top - 4
  const top = preferredTop + MEMO_EST_HEIGHT <= vh - MEMO_GAP
    ? Math.max(MEMO_GAP, preferredTop)
    : Math.max(MEMO_GAP, rect.bottom - MEMO_EST_HEIGHT)
  return { left: Math.round(left), top: Math.round(top) }
}

/** 엑셀 메모 상자: 노란 바탕(#FFFFE1)과 회색 테두리로 갭 종류·비교 금액·소명 첫 줄을 보인다. */
function CellMemo({ id, note, pos }: { id: string; note: CellNote; pos: { left: number; top: number } }) {
  return (
    <div id={id} role="tooltip" className="grid-memo" style={{ left: pos.left, top: pos.top }}>
      {note.kinds.length > 0 && <p className="grid-memo-title">{note.kinds.join(' · ')}</p>}
      {note.comparisons.map((line, index) => <p key={index} className="grid-memo-line">{line}</p>)}
      {note.reason && <p className="grid-memo-reason">소명: {note.reason}</p>}
    </div>
  )
}

type CellState = { isSelected: boolean; isCursor: boolean; isTabStop: boolean; inRange: boolean; describedBy?: string }

type CellHandlers = {
  onMouseDown: (event: MouseEvent, address: string) => void
  onMouseEnter: (address: string, target: HTMLElement) => void
  onMouseLeave: () => void
  onFocus: (address: string, target: HTMLElement) => void
  onBlur: () => void
  onKeyDown: (event: KeyboardEvent, address: string) => void
}

type CellProps = { cell: GridCellView; marks: CellMarks; state: CellState; handlers: CellHandlers; frozenLeft?: number; isFrozenEdge?: boolean }

function GridCell({ cell, marks, state: { isSelected, isCursor, isTabStop, inRange, describedBy }, handlers: { onMouseDown, onMouseEnter, onMouseLeave, onFocus, onBlur, onKeyDown }, frozenLeft, isFrozenEdge }: CellProps) {
  const base = cellClass(cell, marks, isCursor, inRange)
  const className = frozenLeft == null ? base : [base, 'frozen', isFrozenEdge && 'frozen-edge'].filter(Boolean).join(' ')
  const words = markWords(marks)
  const hasNote = noteOf(marks) != null
  return (
    <td
      role={cell.rowLabel ? 'rowheader' : 'gridcell'}
      data-address={cell.address}
      className={className}
      style={frozenLeft == null ? undefined : { left: frozenLeft }}
      aria-selected={isSelected}
      aria-label={cell.rowLabel ? cell.text : `${cell.address} ${cell.text ? spokenAmount(cell.text) : '빈 칸'}${cell.blankZero ? `, ${BLANK_ZERO_WORDS}` : ''}${words ? ', ' + words : ''}`}
      aria-describedby={describedBy}
      tabIndex={isTabStop ? 0 : -1}
      onMouseDown={(event) => onMouseDown(event, cell.address)}
      onMouseEnter={(event) => onMouseEnter(cell.address, event.currentTarget)}
      onMouseLeave={onMouseLeave}
      onFocus={(event) => onFocus(cell.address, event.currentTarget)}
      onBlur={onBlur}
      onKeyDown={(event) => onKeyDown(event, cell.address)}
    >
      <span className="grid-cell-content">
        <span className="grid-cell-value" title={hasNote ? undefined : (cell.text || undefined)}>{cell.text}</span>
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
  // 틀 고정 열 수는 너비를 잰 뒤 Grid가 정하므로 그려진 값을 ref로 받아 스크롤에 쓴다.
  const frozenCount = useRef(0)
  const [scrollTop, setScrollTop] = useState(0)
  const [height, setHeight] = useState(FALLBACK_VIEWPORT)
  const [width, setWidth] = useState(0)

  useLayoutEffect(() => {
    const element = scroller.current
    if (!element || typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(() => {
      setHeight(element.clientHeight || FALLBACK_VIEWPORT)
      setWidth(element.clientWidth)
    })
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

    // 첫 번째 너비는 가로 스크롤에도 남는 행 번호, 그 뒤 frozenCount개는 틀 고정 열이다. 고정 열은 늘 보이니 옮기지 않는다.
    const frozen = frozenCount.current
    if (columnIndex < frozen) return
    const frozenWidth = widths.slice(1, frozen + 1).reduce((sum, w) => sum + w, 0)
    const left = widths.slice(1, columnIndex + 1).reduce((sum, width) => sum + width, 0) - frozenWidth
    const visibleWidth = element.clientWidth - widths[0] - frozenWidth
    const nextLeft = revealOffset(left, widths[columnIndex + 1], element.scrollLeft, visibleWidth)
    if (nextLeft !== element.scrollLeft) element.scrollLeft = nextLeft
  }
  const pageRows = Math.max(1, Math.floor((height - (model.headerRows.length + 1) * ROW_HEIGHT) / ROW_HEIGHT))
  return { scroller, scrollTop, setScrollTop, range: visibleRange(scrollTop, height, ROW_HEIGHT, model.rows.length), scrollToCell, pageRows, width, frozenCount }
}

type NavigationInput = {
  model: GridModel
  cursor: GridCursor
  multi: ReturnType<typeof useMultiSelect>
  viewport: ReturnType<typeof useViewport>
  range: SheetRange
  onCopied: (count: number) => void
  rangeSelect?: boolean
}

const JUMP_KEYS = new Set(['Home', 'End', 'PageUp', 'PageDown'])
const isMod = (event: KeyboardEvent | MouseEvent) => event.ctrlKey || event.metaKey

/** 엑셀처럼 칸을 옮긴다: 방향키·Home·End·PageUp·Down(Ctrl을 누르면 시트 끝), Shift로 범위 넓히기, Ctrl+A 전체, Ctrl+C 복사. */
function useCellNavigation({ model, cursor, multi, viewport, range, onCopied, rangeSelect = true }: NavigationInput) {
  const { active, onActive } = cursor
  const { scroller, scrollTop, scrollToCell, pageRows } = viewport
  const wantsFocus = useRef(false)

  useEffect(() => {
    if (!wantsFocus.current || !active) return
    wantsFocus.current = false
    scroller.current?.querySelector<HTMLElement>(`[data-address="${active}"]`)?.focus({ preventScroll: true })
  }, [active, scrollTop, scroller])

  const moveTo = (next: string, from: string | null) => {
    wantsFocus.current = next !== from // 끝 칸에서는 옮길 곳이 없어 포커스를 다시 줄 일도 없다.
    scrollToCell(next)
    onActive(next)
  }
  const copy = () => {
    const cells = multi.enabled ? [...multi.selectedCells()] : range.cells
    if (cells.length === 0 || !navigator.clipboard) return
    void navigator.clipboard.writeText(toTsv(model, cells)).then(() => onCopied(cells.length))
  }
  const selectAll = () => {
    const first = model.rows[0]?.cells[0]?.address
    const last = model.rows.at(-1)?.cells.at(-1)?.address
    if (!first || !last || multi.enabled || !rangeSelect) return
    range.setAnchor(first)
    moveTo(last, active)
  }
  const onMouseDown = (event: MouseEvent, address: string) => {
    if (!multi.enabled && rangeSelect) {
      if (event.shiftKey && active) range.extendFrom(active)
      else range.beginDrag(address)
    }
    onActive(address)
    multi.press(event, address)
  }
  const onMouseEnter = (address: string) => {
    if (multi.enabled) return multi.dragOver(address)
    if (rangeSelect && range.isDragging()) onActive(address)
  }
  const onKeyDown = (event: KeyboardEvent, address: string) => {
    if (isMod(event) && (event.key === 'c' || event.key === 'C')) return copy()
    if (isMod(event) && (event.key === 'a' || event.key === 'A')) {
      event.preventDefault()
      return selectAll()
    }
    if (event.key.startsWith('Arrow') || JUMP_KEYS.has(event.key)) {
      event.preventDefault()
      if (!multi.enabled) {
        if (event.shiftKey && rangeSelect) range.extendFrom(address)
        else range.collapse()
      }
      return moveTo(jumpTarget(model, address, event.key, { ctrl: isMod(event), pageRows }), address)
    }
    if ((event.key === ' ' || event.key === 'Enter') && multi.enabled) {
      event.preventDefault()
      multi.toggle(address)
    } else if (event.key === 'Escape') {
      multi.clear()
      range.collapse()
    }
  }
  /** 이름 상자에서 고른 칸으로 간다 */
  const jump = (address: string) => {
    range.collapse()
    moveTo(address, active)
  }
  return { onMouseDown, onMouseEnter, onKeyDown, jump }
}

/** 엑셀의 이름 상자. 고른 칸(범위)의 이름을 보이고, 주소를 쳐서 Enter를 누르면 그 칸으로 간다. */
function NameBox({ model, name, onJump }: { model: GridModel; name: string; onJump: (address: string) => void }) {
  const [draft, setDraft] = useState<string | null>(null)
  const [invalid, setInvalid] = useState(false)
  const reset = () => {
    setDraft(null)
    setInvalid(false)
  }
  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'Escape') return reset()
    if (event.key !== 'Enter' || draft == null) return
    event.preventDefault()
    const address = resolveNameBox(model, draft)
    if (!address) return setInvalid(true)
    reset()
    onJump(address)
  }
  return (
    <input
      className="namebox" aria-label="이름 상자" aria-invalid={invalid || undefined} title={invalid ? '시트에 없는 주소입니다' : '주소를 치고 Enter를 누르면 그 칸으로 갑니다'}
      value={draft ?? name} spellCheck={false} autoComplete="off"
      onChange={(event) => { setDraft(event.target.value); setInvalid(false) }}
      onKeyDown={onKeyDown} onBlur={reset} onFocus={(event) => event.currentTarget.select()}
    />
  )
}

/** 엑셀 아래 상태 표시줄. 두 칸 이상 고르면 평균·개수·합계, 복사하면 복사한 칸 수를 알린다. */
function StatusBar({ model, cells, copied, showIdleStatus = true }: { model: GridModel; cells: readonly string[]; copied: number | null; showIdleStatus?: boolean }) {
  const stats = selectionStats(model, cells)
  const parts = cells.length < 2 ? [] : stats.numericCount > 0
    ? [`평균 ${formatAmount(stats.average)}`, `개수 ${stats.count}`, `합계 ${formatAmount(stats.sum)}`]
    : [`개수 ${stats.count}`]
  const message = copied != null ? `${copied}칸을 복사했습니다` : (showIdleStatus ? '준비' : '')
  return (
    <div className="grid-status" role="status" aria-label="상태 표시줄">
      <span>{message}</span>
      <span className="grid-status-stats">{parts.map((part) => <span key={part}>{part}</span>)}</span>
    </div>
  )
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
  selection: SheetRange
  handlers: CellHandlers
  frozen: Frozen
  noteAddress: string | null
  noteId: string
}

function GridRows({ model, range, headRows, marks, active, tabStop, multi, selection, handlers, frozen, noteAddress, noteId }: RowsProps) {
  const spansRange = selection.cells.length > 1
  return model.rows.slice(range.start, range.end).map((row, offset) => (
    <tr key={row.rowNo} aria-rowindex={headRows + range.start + offset + 1}>
      <th scope="row" className={selection.rows.has(row.rowNo) ? 'active' : undefined}>{row.rowNo}</th>
      {row.cells.map((cell, columnIndex) => {
        const inRange = !multi.enabled && spansRange && selection.has(cell.address)
        return (
          <GridCell
            key={cell.address} cell={cell} marks={marks?.get(cell.address) ?? NO_MARKS} handlers={handlers}
            frozenLeft={frozen.left(columnIndex)} isFrozenEdge={columnIndex === frozen.count - 1}
            state={{
              isSelected: multi.enabled ? multi.isSelected(cell.address) : selection.has(cell.address),
              isCursor: cell.address === active && (multi.enabled || spansRange),
              isTabStop: cell.address === tabStop,
              inRange,
              describedBy: cell.address === noteAddress ? noteId : undefined,
            }}
          />
        )
      })}
    </tr>
  ))
}

/** 복사 알림을 상태 표시줄에 잠깐 보이는 시간 */
const COPIED_NOTICE_MS = 2500

/**
 * CP-01 엑셀형 격자. 위에는 이름 상자·fx·수식 입력줄, 아래에는 시트 탭·상태 표시줄이 있다.
 * 읽기 전용이며 값 편집·붙여넣기·행 추가가 없다(GR-1). 고르기·옮기기·복사만 엑셀처럼 된다.
 */
export function Grid({ label, tabs, model, marks, cursor, multiSelect, reveal, formula, collapsibleMeta = false, showIdleStatus = true, rangeSelect = true }: GridProps) {
  const foldable = useMemo(() => (collapsibleMeta ? foldableMetaColumns(model) : []), [collapsibleMeta, model])
  const foldableSet = useMemo(() => new Set(foldable), [foldable])
  const [metaState, setMetaState] = useState<{ sheetId: string; collapsed: boolean }>({ sheetId: tabs.activeId, collapsed: true })
  const metaCollapsed = foldable.length > 0 && (metaState.sheetId === tabs.activeId ? metaState.collapsed : true)
  const handledReveal = useRef<number | null>(null)
  const deferredNameBoxJump = useRef<string | null>(null)

  const displayModel = useMemo(() => (metaCollapsed ? filterGridColumns(model, foldableSet) : model), [metaCollapsed, model, foldableSet])
  const multi = useMultiSelect(displayModel, multiSelect)
  const selection = useSheetRange(displayModel, cursor.active, !multi.enabled, tabs.activeId)
  const base = useMemo(() => columnWidths(displayModel, collapsibleMeta), [displayModel, collapsibleMeta, marks])
  // 사용자가 바꾼 열 너비. 시트나 메타 접기 상태가 바뀌면 처음 너비로 돌아간다.
  const resizeKey = `${tabs.activeId}:${metaCollapsed ? '1' : '0'}`
  const [resized, setResized] = useState<{ key: string; widths: ReadonlyMap<number, number> }>({ key: resizeKey, widths: NO_RESIZE })
  const overrides = resized.key === resizeKey ? resized.widths : NO_RESIZE
  const columns = useMemo(() => base.map((width, index) => (index === 0 ? width : (overrides.get(index - 1) ?? width))), [base, overrides])
  const resize = (index: number, width: number) => setResized((previous) => {
    const kept = previous.key === resizeKey ? previous.widths : NO_RESIZE
    return { key: resizeKey, widths: new Map(kept).set(index, clampWidth(width)) }
  })
  const viewport = useViewport(displayModel, columns)
  const frozen = useMemo(() => frozenOf(displayModel, columns, viewport.width), [displayModel, columns, viewport.width])
  const { frozenCount } = viewport
  // 그려진 고정 열 수를 스크롤 계산에 넘긴다(reveal 효과보다 먼저 돈다).
  useLayoutEffect(() => {
    frozenCount.current = frozen.count
  }, [frozenCount, frozen.count])
  const { scroller, setScrollTop, range, scrollToCell } = viewport
  const [copied, setCopied] = useState<number | null>(null)
  const [memoAnchor, setMemoAnchor] = useState<{ address: string; pos: { left: number; top: number } } | null>(null)
  const navigation = useCellNavigation({ model: displayModel, cursor, multi, viewport, range: selection, onCopied: setCopied, rangeSelect })
  const tableWidth = columns.reduce((width, column) => width + column, 0)

  useEffect(() => {
    if (copied == null) return
    const timer = setTimeout(() => setCopied(null), COPIED_NOTICE_MS)
    return () => clearTimeout(timer)
  }, [copied])

  useEffect(() => {
    setMemoAnchor(null)
  }, [tabs.activeId])

  // 같은 이동 요청은 한 번만 처리해야 사용자가 해당 열을 다시 접을 수 있다.
  useEffect(() => {
    if (!reveal || handledReveal.current === reveal.nonce || !model.byAddress.has(reveal.address)) return
    if (!displayModel.byAddress.has(reveal.address)) {
      setMetaState({ sheetId: tabs.activeId, collapsed: false })
      return
    }
    handledReveal.current = reveal.nonce
    scrollToCell(reveal.address)
  }, [reveal, model, displayModel, tabs.activeId, scrollToCell])

  useEffect(() => {
    const address = deferredNameBoxJump.current
    if (!address || metaCollapsed) return
    deferredNameBoxJump.current = null
    navigation.jump(address)
  }, [metaCollapsed, navigation])

  const jumpFromNameBox = (address: string) => {
    const col = parseAddress(address)?.column
    if (metaCollapsed && col && foldableSet.has(col)) {
      deferredNameBoxJump.current = address
      setMetaState({ sheetId: tabs.activeId, collapsed: false })
      return
    }
    navigation.jump(address)
  }

  const openMemo = (address: string, target: HTMLElement) => {
    const note = noteOf(marks?.get(address) ?? NO_MARKS)
    setMemoAnchor(note ? { address, pos: memoPosition(target.getBoundingClientRect()) } : null)
  }
  const closeMemo = () => setMemoAnchor(null)
  const handlers: CellHandlers = {
    onMouseDown: navigation.onMouseDown,
    onMouseEnter: (address, target) => {
      navigation.onMouseEnter(address)
      openMemo(address, target)
    },
    onMouseLeave: closeMemo,
    onFocus: (address, target) => {
      if (address !== cursor.active) cursor.onActive(address)
      openMemo(address, target)
    },
    onBlur: closeMemo,
    onKeyDown: (event, address) => {
      if (event.key === 'Escape') closeMemo()
      navigation.onKeyDown(event, address)
    },
  }
  const panelId = useId()
  const noteId = useId()
  const activeNote = memoAnchor ? noteOf(marks?.get(memoAnchor.address) ?? NO_MARKS) : null
  const columnCount = displayModel.columns.length + 1
  // 낭독기가 읽는 행 번호는 머리글(열 이름 한 줄 + 양식 머리글)을 포함해 1부터 센다.
  const headRows = displayModel.headerRows.length + 1
  const statusCells = multi.enabled ? [...multi.selectedCells()] : selection.cells
  const activeColumns = multi.enabled ? new Set(cursor.active ? [parseAddress(cursor.active)?.column ?? ''] : []) : selection.columns
  const foldableRange = foldable.length > 1 ? `${foldable[0]}~${foldable.at(-1)}` : foldable[0]
  return (
    <div className="grid">
      <div className="grid-formula" role="group" aria-label="셀 해석">
        <NameBox model={model} name={multi.enabled ? (cursor.active ?? '') : selection.name} onJump={jumpFromNameBox} />
        <span className="fx" aria-hidden="true">fx</span>
        <div className="formula">{formula ?? <span className="reading muted">셀을 고르면 여기에 해석이 보입니다.</span>}</div>
        {foldable.length > 0 && (
          <button
            type="button"
            className="grid-meta-toggle"
            aria-pressed={metaCollapsed}
            onClick={() => setMetaState({ sheetId: tabs.activeId, collapsed: !metaCollapsed })}
          >
            {metaCollapsed ? `설명 열 펼치기 (${foldableRange})` : `설명 열 접기 (${foldableRange})`}
          </button>
        )}
      </div>
      <div className="grid-scroll" id={panelId} role="tabpanel" aria-label={label} ref={scroller} onScroll={(event) => { setScrollTop(event.currentTarget.scrollTop); closeMemo() }} onMouseLeave={closeMemo}>
        <table role="grid" aria-label={label} aria-readonly="true" aria-multiselectable={multi.enabled || selection.cells.length > 1 || undefined} aria-rowcount={headRows + displayModel.rows.length} style={{ width: tableWidth }}>
          <colgroup>{columns.map((width, index) => <col key={index} style={{ width }} />)}</colgroup>
          <GridHead model={displayModel} activeColumns={activeColumns} frozen={frozen} widths={columns} onResize={resize} onFit={(index) => resize(index, fitWidth(displayModel, index))} />
          <tbody>
            <Spacer rows={range.start} columns={columnCount} />
            <GridRows model={displayModel} range={range} headRows={headRows} marks={marks} active={cursor.active} tabStop={tabStopOf(displayModel, range, cursor.active)} multi={multi} selection={selection} handlers={handlers} frozen={frozen} noteAddress={activeNote ? memoAnchor?.address ?? null : null} noteId={noteId} />
            <Spacer rows={displayModel.rows.length - range.end} columns={columnCount} />
          </tbody>
        </table>
      </div>
      {memoAnchor && activeNote && <CellMemo id={noteId} note={activeNote} pos={memoAnchor.pos} />}
      <div className="grid-foot">
        <SheetTabs tabs={tabs} panelId={panelId} />
        {(rangeSelect || multi.enabled) && <StatusBar model={displayModel} cells={statusCells} copied={copied} showIdleStatus={showIdleStatus} />}
      </div>
    </div>
  )
}

export type LegendItem = 'plan' | 'estimate' | 'check' | 'linked'

type LegendEntry = { key: string; tone: string; sample: string; text: string }

function legendEntries(items: readonly LegendItem[]): LegendEntry[] {
  const hasPlan = items.includes('plan')
  const hasEst = items.includes('estimate')
  const entries: LegendEntry[] = []
  let addedGap = false
  for (const item of items) {
    if (item === 'plan' || item === 'estimate') {
      if (addedGap) continue
      addedGap = true
      const text = hasPlan && hasEst ? '갭(계획 대비·추정 변경)' : hasPlan ? '계획 대비 갭' : '추정 변경 갭'
      entries.push({ key: 'gap', tone: 'xl-gap', sample: '120', text })
    } else if (item === 'linked') {
      entries.push({ key: 'linked', tone: 'xl-linked', sample: '260', text: '소명 연결' })
      entries.push({ key: 'hl', tone: 'xl-hl', sample: '260', text: '고른 소명' })
    } else if (item === 'check') {
      entries.push({ key: 'check', tone: 'xl-check', sample: '3O', text: '확인 필요(소명 대상 아님)' })
    }
  }
  return entries
}

export function Legend({ items }: { items: LegendItem[] }) {
  const entries = legendEntries(items)
  return (
    <ul className="legend" aria-label="격자 표식">
      {entries.map((entry) => (
        <li key={entry.key}>
          <span className={`legend-chip ${entry.tone}`} aria-hidden="true">{entry.sample}</span>
          <span>{entry.text}</span>
        </li>
      ))}
      <li>
        <span className="legend-chip xl-auto" aria-hidden="true">코드</span>
        <span>자동 채운 칸</span>
      </li>
      <li>
        <span className="legend-chip xl-blank-zero" aria-hidden="true">0</span>
        <span>{BLANK_ZERO_WORDS}</span>
      </li>
      <li>칸에서 메모 보기</li>
    </ul>
  )
}
