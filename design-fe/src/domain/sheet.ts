import { parseAddress, step, type GridCellView, type GridModel } from './grid'

/** PageUp·PageDown 한 번에 옮기는 행 수(화면 높이를 모를 때) */
const DEFAULT_PAGE_ROWS = 20
/** 합계를 셀 때 쓰는 소수 자릿수. 금액은 천원 단위라 이 정도면 잘리지 않는다 */
const SCALE_DIGITS = 6
/** 상태 표시줄 평균의 소수 자릿수 */
const AVERAGE_DIGITS = 4

export type JumpOptions = { ctrl: boolean; pageRows?: number }

const cellAt = (model: GridModel, rowIndex: number, columnIndex: number) => model.rows[rowIndex]?.cells[columnIndex]?.address

/**
 * 엑셀의 빠른 이동 키. Ctrl+방향키는 그 방향의 시트 끝, Home·End는 행의 처음·끝, Ctrl+Home·End는 시트의 처음·끝,
 * PageUp·Down은 한 화면만큼 옮긴다. 모르는 키는 제자리다.
 * shortcut: Ctrl+방향키는 엑셀처럼 "데이터 덩어리의 끝"이 아니라 시트 끝으로 간다. 빈 칸이 섞인 큰 양식에서 필요해지면 덩어리 경계를 찾는다.
 */
export function jumpTarget(model: GridModel, address: string, key: string, { ctrl, pageRows = DEFAULT_PAGE_ROWS }: JumpOptions): string {
  const parsed = parseAddress(address)
  const rowIndex = parsed ? model.rows.findIndex((row) => row.rowNo === parsed.row) : -1
  const columnIndex = parsed ? model.columns.indexOf(parsed.column) : -1
  if (rowIndex < 0 || columnIndex < 0) return address
  const lastRow = model.rows.length - 1
  const lastColumn = model.columns.length - 1
  const targets: Record<string, [number, number]> = ctrl
    ? { ArrowUp: [0, columnIndex], ArrowDown: [lastRow, columnIndex], ArrowLeft: [rowIndex, 0], ArrowRight: [rowIndex, lastColumn], Home: [0, 0], End: [lastRow, lastColumn] }
    : { Home: [rowIndex, 0], End: [rowIndex, lastColumn], PageUp: [Math.max(0, rowIndex - pageRows), columnIndex], PageDown: [Math.min(lastRow, rowIndex + pageRows), columnIndex] }
  const target = targets[key]
  if (target) return cellAt(model, target[0], target[1]) ?? address
  return key.startsWith('Arrow') ? step(model, address, key) : address
}

const columnOrder = (a: string, b: string) => a.length - b.length || a.localeCompare(b)

/** 이름 상자에 보이는 범위 이름. 한 칸이면 주소 하나, 여러 칸이면 왼쪽 위:오른쪽 아래(A1:C3). */
export function rangeLabel(from: string, to: string): string {
  const a = parseAddress(from)
  const b = parseAddress(to)
  if (!a || !b || from === to) return from
  const [left, right] = [a.column, b.column].sort(columnOrder)
  return `${left}${Math.min(a.row, b.row)}:${right}${Math.max(a.row, b.row)}`
}

function toScaled(value: string): bigint | null {
  const match = /^(-?)(\d+)(?:\.(\d+))?$/.exec(value.trim())
  if (!match) return null
  const scaled = BigInt(match[2] + (match[3] ?? '').padEnd(SCALE_DIGITS, '0').slice(0, SCALE_DIGITS))
  return match[1] ? -scaled : scaled
}

function fromScaled(value: bigint, digits: number): string {
  const negative = value < 0n
  const text = (negative ? -value : value).toString().padStart(SCALE_DIGITS + 1, '0')
  const fraction = text.slice(-SCALE_DIGITS).slice(0, digits).replace(/0+$/, '')
  const whole = text.slice(0, -SCALE_DIGITS)
  return `${negative && (whole !== '0' || fraction) ? '-' : ''}${whole}${fraction ? `.${fraction}` : ''}`
}

/** 십진 문자열 합계(부동소수 오차 없음). 더할 값이 없으면 null. */
export function sumDecimals(values: readonly string[]): string | null {
  const scaled = values.flatMap((value) => {
    const parsed = toScaled(value)
    return parsed == null ? [] : [parsed]
  })
  return scaled.length === 0 ? null : fromScaled(scaled.reduce((total, value) => total + value, 0n), SCALE_DIGITS)
}

export type SelectionStats = { count: number; numericCount: number; sum: string | null; average: string | null }

/** 엑셀 아래 상태 표시줄의 개수·합계·평균. 빈 칸은 세지 않고, 숫자 원값(value)이 있는 칸만 더한다. */
export function selectionStats(model: GridModel, addresses: Iterable<string>): SelectionStats {
  const cells = [...addresses].flatMap((address) => model.byAddress.get(address) ?? [])
  const numbers = cells.flatMap((cell) => {
    const scaled = cell.value == null ? null : toScaled(cell.value)
    return scaled == null ? [] : [scaled]
  })
  const count = cells.filter((cell) => cell.text !== '').length
  if (numbers.length === 0) return { count, numericCount: 0, sum: null, average: null }
  const sum = numbers.reduce((total, value) => total + value, 0n)
  return { count, numericCount: numbers.length, sum: fromScaled(sum, SCALE_DIGITS), average: fromScaled(sum / BigInt(numbers.length), AVERAGE_DIGITS) }
}

/** 복사(Ctrl+C): 고른 칸을 화면에 보이는 글자 그대로, 행은 줄바꿈·열은 탭으로 잇는다. 엑셀에 붙여 넣으면 같은 모양이 된다. */
export function toTsv(model: GridModel, addresses: Iterable<string>): string {
  const picked = new Set(addresses)
  return model.rows
    .map((row) => row.cells.filter((cell) => picked.has(cell.address)).map((cell) => cell.text))
    .filter((texts) => texts.length > 0)
    .map((texts) => texts.join('\t'))
    .join('\n')
}

/** 이름 상자에 친 주소를 시트에 있는 셀 주소로 바꾼다. 없는 셀이면 null. */
export function resolveNameBox(model: GridModel, input: string): string | null {
  const address = input.trim().toUpperCase()
  return parseAddress(address) && model.byAddress.has(address) ? address : null
}

const LETTERS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'

/** 0부터 센 열 번호를 엑셀 열 이름으로(0 → A, 26 → AA). */
export function columnName(index: number): string {
  const rest = Math.floor(index / LETTERS.length)
  return (rest > 0 ? columnName(rest - 1) : '') + LETTERS[index % LETTERS.length]
}

/** numeric: 값이 비어도(—) 금액 칸이면 true. value가 있으면 저절로 숫자 칸이다 */
export type TableCell = { text: string; value?: string | null; numeric?: boolean }
export type TableRow = { cells: readonly TableCell[] }

/**
 * 화면의 표(전사 집계 등)를 엑셀형 격자 모델로 바꾼다. 머리글은 고정 머리글 줄, 첫 열은 행 이름(낭독기의 행 머리글)이다.
 * 숫자 원값(value)이 있는 칸만 숫자 칸으로 보고 상태 표시줄 합계에 넣는다.
 */
export function tableToGridModel(headers: readonly string[], rows: readonly TableRow[]): GridModel {
  const columns = headers.map((_, index) => columnName(index))
  const byAddress = new Map<string, GridCellView>()
  const gridRows = rows.map((row, rowIndex) => {
    const rowNo = rowIndex + 1
    const cells = columns.map((column, columnIndex): GridCellView => {
      const source = row.cells[columnIndex] ?? { text: '' }
      const value = source.value ?? undefined
      const view: GridCellView = { address: `${column}${rowNo}`, text: source.text, numeric: value != null || source.numeric === true, autoFilled: false, value, rowLabel: columnIndex === 0 || undefined }
      byAddress.set(view.address, view)
      return view
    })
    return { rowNo, cells }
  })
  return { columns, headerRows: [headers.map((label) => ({ label }))], rows: gridRows, byAddress }
}

/**
 * 틀 고정: 행 번호 뒤로 숫자가 하나도 없는 앞쪽 열(조직·계정명 등)을 몇 개 고정할지.
 * 고정한 열이 화면을 다 차지하지 않게 너비 합이 한도를 넘기 전까지만 고정한다. widths[0]은 행 번호 열이다.
 */
export function frozenColumnCount(model: GridModel, widths: readonly number[], maxWidth: number): number {
  const hasAnyNumber = model.rows.some((row) => row.cells.some((cell) => cell.numeric))
  if (!hasAnyNumber) return 0
  let count = 0
  let used = 0
  for (const [index] of model.columns.entries()) {
    const hasNumber = model.rows.some((row) => row.cells[index]?.numeric)
    used += widths[index + 1] ?? 0
    if (hasNumber || used > maxWidth) break
    count += 1
  }
  return count
}
