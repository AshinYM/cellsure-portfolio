import type { Cell, Grid } from '../api/schema'
import { VALUE_TYPE } from './codes'
import { sumDecimals } from './sheet'

/** 한 버전·한 시트의 요약. 금액은 천원, 십진 문자열. 칸이 없으면 null */
export type SheetSummary = {
  /** 연간 계획(계획 칸 전부) */
  plan: string | null
  /** 누적 실적(실적 칸 전부) */
  actual: string | null
  /** 남은 달 추정(추정 칸 전부) */
  estimate: string | null
  /** 연간 전망 = 누적 실적 + 남은 추정 */
  outlook: string | null
  /** 실적이 있는 마지막 달(YYYY-MM-01) */
  actualThrough: string | null
  /** 그 달의 실적 */
  latestActual: string | null
  /** 연간 전망 − 연간 계획 */
  outlookVsPlan: string | null
}

const negate = (value: string) => (value.startsWith('-') ? value.slice(1) : `-${value}`)

/** BE 연결 합산(시트 합계)과 같은 기준: 월별 금액 칸(천원)만 더한다. */
const isMonthlyAmount = (cell: Cell) =>
  cell.cell_value_value_kind === 'AMOUNT' && cell.cell_value_period_kind === 'MONTH'
  && cell.cell_value_unit_code === 'KRW_THOUSAND' && cell.cell_value_normalized_value != null

/** 기준 버전 상단 요약: 버전을 바꾸면 이 숫자가 바뀌어 버전 차이를 먼저 알린다(12/1 멘토 피드백). */
export function summarizeSheet(grid: Grid, sheetId: string, year: number): SheetSummary {
  const rowIds = new Set(grid.rows.filter((r) => r.version_sheet_id === sheetId).map((r) => r.data_row_id))
  // 양식에 함께 있는 전년도 실적 칸은 빼고 원장 계획 연도만 본다.
  const cells = grid.cells.filter((c) => rowIds.has(c.data_row_id) && isMonthlyAmount(c) && c.cell_value_period_start?.startsWith(`${year}-`))
  const sumOf = (type: string, month?: string | null) => sumDecimals(cells
    .filter((c) => c.cell_value_value_type === type && (month === undefined || c.cell_value_period_start === month))
    .map((c) => c.cell_value_normalized_value!))
  const actualMonths = cells.filter((c) => c.cell_value_value_type === VALUE_TYPE.ACTUAL).map((c) => c.cell_value_period_start ?? '').filter(Boolean).sort()
  const actualThrough = actualMonths.at(-1) ?? null
  const actual = sumOf(VALUE_TYPE.ACTUAL)
  const estimate = sumOf(VALUE_TYPE.ESTIMATE)
  const parts = [actual, estimate].filter((value): value is string => value != null)
  const plan = sumOf(VALUE_TYPE.PLAN)
  const outlook = sumDecimals(parts)
  return {
    plan, actual, estimate, outlook,
    actualThrough, latestActual: actualThrough ? sumOf(VALUE_TYPE.ACTUAL, actualThrough) : null,
    outlookVsPlan: plan != null && outlook != null ? sumDecimals([outlook, negate(plan)]) : null,
  }
}
