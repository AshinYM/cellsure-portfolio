import type { Cell, DataRow, Grid, Sheet } from '../api/schema'
import { label } from './codes'
import { formatAmount } from './format'

/**
 * 시트 레이아웃(version_sheet_layout_snapshot)에서 화면이 읽는 부분.
 * OpenAPI에는 object로만 적혀 있어 FE가 가정한 형태다(계약 확인 필요).
 */
export interface SheetLayout {
  columns: string[]
  /** 엑셀에서 읽은 픽셀 너비. 0이면 숨긴 열(CELL-194) */
  column_widths?: Record<string, number>
  header_rows: Array<Array<{ label: string; span?: number }>>
  /** 숫자가 아닌 칸의 글자(코드·계정명 등). 키는 셀 주소 */
  labels: Record<string, string>
  /** 코드표 조회로 자동 채운 칸(입력 칸 아님) */
  auto_filled?: string[]
}

export interface CellNote {
  /** 갭 종류·확인 필요 등 요약 제목 */
  kinds: string[]
  /** 비교 기준 금액과 차이(또는 확인 필요 사유) */
  comparisons: string[]
  /** 연결된 소명의 첫 줄 */
  reason?: string
}

export interface CellMarks {
  needsReview?: boolean
  planGap?: boolean
  estimateGap?: boolean
  reasonLinked?: boolean
  memo?: boolean
  highlighted?: boolean
  /** 마우스·키보드로 칸에 머물 때 엑셀 메모 상자에 보일 내용 */
  note?: CellNote
}

export interface GridCellView {
  address: string
  text: string
  numeric: boolean
  autoFilled: boolean
  /** 엑셀 빈칸을 0으로 계산한 칸(원본 값 없음). 원래 0을 적은 칸과 구분해 보인다(FR-M1-08, DR-05) */
  blankZero?: boolean
  /** 숫자 칸의 원값(정규화 값). 상태 표시줄 합계에 쓴다. 숫자가 아니면 없다 */
  value?: string
  /** 행 이름 칸(표를 시트로 바꿀 때의 첫 열). 낭독기에는 행 머리글로 읽힌다 */
  rowLabel?: boolean
  cell?: Cell
  row?: DataRow
}

export interface GridRowView {
  rowNo: number
  cells: GridCellView[]
}

export interface GridModel {
  columns: string[]
  columnWidths?: Record<string, number>
  headerRows: SheetLayout['header_rows']
  rows: GridRowView[]
  byAddress: Map<string, GridCellView>
}

const ADDRESS = /^([A-Z]+)(\d+)$/
const PURE_NUMBER = /^-?\d+(?:\.\d+)?$/
const CODE_HEADER = /code|코드/i
const KEEP_META_MIN = 2
const KEEP_META_MAX_WIDTH = 220
const FALLBACK_META_WIDTH = 80

export function parseAddress(address: string): { column: string; row: number } | null {
  const match = ADDRESS.exec(address)
  return match ? { column: match[1], row: Number(match[2]) } : null
}

function readLayout(sheet: Sheet): SheetLayout {
  // 형태가 계약에 없어(가정) 비어 있거나 null이어도 격자 없이 그리도록 받아 둔다.
  const raw = (sheet.version_sheet_layout_snapshot ?? {}) as Partial<SheetLayout>
  return {
    columns: Array.isArray(raw.columns) ? raw.columns : [],
    column_widths: raw.column_widths,
    header_rows: Array.isArray(raw.header_rows) ? raw.header_rows : [],
    labels: raw.labels ?? {},
    auto_filled: raw.auto_filled ?? [],
  }
}

/** 숨긴 열을 빼도 묶인 머리글이 원래 범위의 보이는 열만 차지하도록 한다. */
function visibleHeaders(headers: SheetLayout['header_rows'], visible: readonly boolean[]): SheetLayout['header_rows'] {
  if (visible.every(Boolean)) return headers
  return headers.map((row) => {
    let start = 0
    return row.flatMap((header) => {
      const end = start + (header.span ?? 1)
      const span = visible.slice(start, end).filter(Boolean).length
      start = end
      return span > 0 ? [{ ...header, span }] : []
    })
  })
}

/** 열별로 겹치는 모든 머리글 문구를 모은다. 코드 열(예산Code 등)을 금액과 가르는 데 쓴다. */
function codeColumnFlags(headers: SheetLayout['header_rows'], columnCount: number): boolean[] {
  const flags = Array.from({ length: columnCount }, () => false)
  for (const row of headers) {
    let start = 0
    for (const header of row) {
      const span = header.span ?? 1
      if (CODE_HEADER.test(header.label)) {
        for (let i = start; i < Math.min(columnCount, start + span); i += 1) flags[i] = true
      }
      start += span
    }
  }
  return flags
}

function cellText(cell: Cell): string {
  if (cell.cell_value_normalized_value != null) {
    return formatAmount(cell.cell_value_normalized_value)
  }
  return cell.cell_value_raw_value ?? ''
}

/** 서버의 시트·행·셀 목록을 원본과 같은 행·열 배치로 다시 짠다. */
export function buildGridModel(grid: Grid, sheetId: string): GridModel {
  const sheet = grid.sheets.find((s) => s.version_sheet_id === sheetId)
  if (!sheet) return { columns: [], headerRows: [], rows: [], byAddress: new Map() }
  const layout = readLayout(sheet)
  const visible = layout.columns.map((column) => layout.column_widths?.[column] !== 0)
  const columns = layout.columns.filter((_, index) => visible[index])
  const headerRows = visibleHeaders(layout.header_rows, visible)
  const codeColumns = codeColumnFlags(headerRows, columns.length)
  const sheetRows = grid.rows.filter((r) => r.version_sheet_id === sheetId)
  const rowById = new Map(sheetRows.map((r) => [r.data_row_id, r]))
  const rowByNo = new Map(sheetRows.map((r) => [r.data_row_source_row, r]))
  const cellByAddress = new Map(grid.cells.filter((c) => rowById.has(c.data_row_id)).map((c) => [c.cell_value_source_cell, c]))
  const autoFilled = new Set(layout.auto_filled)

  const rowNumbers = new Set<number>(rowByNo.keys())
  for (const address of Object.keys(layout.labels)) {
    const parsed = parseAddress(address)
    if (parsed) rowNumbers.add(parsed.row)
  }

  const byAddress = new Map<string, GridCellView>()
  const rows = [...rowNumbers].sort((a, b) => a - b).map((rowNo) => ({
    rowNo,
    cells: columns.map((column, colIndex) => {
      const address = `${column}${rowNo}`
      const cell = cellByAddress.get(address)
      const rawLabel = layout.labels[address]
      const trimmed = rawLabel?.trim()
      const numericLabel = !cell && !codeColumns[colIndex] && trimmed != null && PURE_NUMBER.test(trimmed) ? trimmed : null
      const view: GridCellView = {
        address,
        text: cell ? cellText(cell) : (numericLabel != null ? formatAmount(numericLabel) : (rawLabel ?? '')),
        numeric: cell != null || numericLabel != null,
        autoFilled: autoFilled.has(address),
        blankZero: cell != null && cell.cell_value_raw_value == null && cell.cell_value_normalized_value != null,
        value: cell ? (cell.cell_value_normalized_value ?? undefined) : (numericLabel ?? undefined),
        cell,
        row: rowByNo.get(rowNo),
      }
      byAddress.set(address, view)
      return view
    }),
  }))
  return { columns, columnWidths: layout.column_widths, headerRows, rows, byAddress }
}

/** 첫 화면에서 금액 열을 바로 보이도록 접어 둘 앞쪽 보조 메타 열 목록. 핵심 식별 열(2~3개)은 남긴다. */
export function foldableMetaColumns(model: GridModel): string[] {
  const firstNumeric = model.columns.findIndex((_, index) => model.rows.some((row) => row.cells[index]?.numeric))
  if (firstNumeric <= KEEP_META_MIN) return []
  const widthOf = (column: string) => model.columnWidths?.[column] ?? FALLBACK_META_WIDTH
  let keep = KEEP_META_MIN
  if (firstNumeric > KEEP_META_MIN + 1 && widthOf(model.columns[0]) + widthOf(model.columns[1]) + widthOf(model.columns[2]) <= KEEP_META_MAX_WIDTH) {
    keep = KEEP_META_MIN + 1
  }
  return model.columns.slice(keep, firstNumeric)
}

/** 지정한 열을 숨긴 격자 모델. 묶인 머리글 span과 셀 조회 맵을 함께 맞춘다. */
export function filterGridColumns(model: GridModel, hidden: ReadonlySet<string>): GridModel {
  if (hidden.size === 0) return model
  const visible = model.columns.map((column) => !hidden.has(column))
  if (visible.every(Boolean)) return model
  const columns = model.columns.filter((_, index) => visible[index])
  const byAddress = new Map<string, GridCellView>()
  const rows = model.rows.map((row) => {
    const cells = row.cells.filter((_, index) => visible[index])
    for (const cell of cells) byAddress.set(cell.address, cell)
    return { rowNo: row.rowNo, cells }
  })
  return { columns, columnWidths: model.columnWidths, headerRows: visibleHeaders(model.headerRows, visible), rows, byAddress }
}

/** 가상 스크롤: 지금 그릴 행 범위. end는 포함하지 않는다. */
export function visibleRange(scrollTop: number, viewportHeight: number, rowHeight: number, total: number, overscan = 8): { start: number; end: number } {
  const first = Math.floor(Math.max(0, scrollTop) / rowHeight)
  const count = Math.ceil(viewportHeight / rowHeight)
  return { start: Math.max(0, first - overscan), end: Math.min(total, first + count + overscan) }
}

/** 드래그 선택: 두 셀이 만드는 직사각형 안의 주소. 행·열 순서는 모델을 따른다. */
export function rectangle(model: GridModel, from: string, to: string): string[] {
  const a = parseAddress(from)
  const b = parseAddress(to)
  if (!a || !b) return []
  const columnIndex = (column: string) => model.columns.indexOf(column)
  const [c1, c2] = [columnIndex(a.column), columnIndex(b.column)].sort((x, y) => x - y)
  const [r1, r2] = [a.row, b.row].sort((x, y) => x - y)
  if (c1 < 0) return []
  return model.rows
    .filter((row) => row.rowNo >= r1 && row.rowNo <= r2)
    .flatMap((row) => row.cells.slice(c1, c2 + 1).map((cell) => cell.address))
}

/** Tab으로 격자에 들어올 때 포커스를 받을 셀. 가상 스크롤로 그려지지 않은 셀이면 포커스할 곳이 없어 격자를 건너뛰므로, 그려진 행 안에서 고른다. */
export function tabStopOf(model: GridModel, range: { start: number; end: number }, active: string | null): string | null {
  const drawn = model.rows.slice(range.start, range.end)
  if (active && drawn.some((row) => row.cells.some((cell) => cell.address === active))) return active
  return drawn[0]?.cells[0]?.address ?? null
}

/** 방향키 이동: 모델 안에서 한 칸 옮긴 주소. 끝이면 제자리. */
export function step(model: GridModel, address: string, key: string): string {
  const parsed = parseAddress(address)
  if (!parsed) return address
  const rowIndex = model.rows.findIndex((row) => row.rowNo === parsed.row)
  const columnIndex = model.columns.indexOf(parsed.column)
  if (rowIndex < 0 || columnIndex < 0) return address
  const moves: Record<string, [number, number]> = { ArrowUp: [-1, 0], ArrowDown: [1, 0], ArrowLeft: [0, -1], ArrowRight: [0, 1] }
  const move = moves[key]
  if (!move) return address
  const nextRow = Math.min(model.rows.length - 1, Math.max(0, rowIndex + move[0]))
  const nextColumn = Math.min(model.columns.length - 1, Math.max(0, columnIndex + move[1]))
  return model.rows[nextRow].cells[nextColumn].address
}

/** 화면이 읽는 셀 해석 한 줄(기간·구분·단위). */
export function describeCell(cell: Cell): { period: string; valueType: string | null; unit: string | null } {
  const start = cell.cell_value_period_start
  return {
    period: start ? `${start.slice(0, 4)}년 ${Number(start.slice(5, 7))}월` : '—',
    valueType: cell.cell_value_value_type,
    unit: cell.cell_value_unit_code == null ? null : label(cell.cell_value_unit_code),
  }
}
