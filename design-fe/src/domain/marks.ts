import type { Cell, GapView, Grid, ParseIssue, ReasonView } from '../api/schema'
import { GAP_KIND, REASON_KIND } from './codes'
import type { CellMarks } from './grid'

export interface GapEntry {
  address: string
  cellId: string
  sheetId: string
  account: string | null
  periodStart: string | null
  planDelta: string | null
  estimateDelta: string | null
  /** 비교한 기준 셀의 값: 연초 계획 값과 업로드 때 고정한 승인본의 추정 값. 기준 격자를 받지 못했으면 null */
  planBase: string | null
  approvedBase: string | null
  gapIds: string[]
  /** 이 셀에 연결된 소명 ID */
  reasonIds: string[]
}

/** 소명 원문(조직 담당자가 쓴 최신 개정)과 경영기획 정리본(최신). */
export function splitRevisions(view: ReasonView) {
  const original = view.revisions.filter((r) => r.reason_revision_reason_kind === REASON_KIND.ORIGINAL).at(-1)
  const planning = view.revisions.filter((r) => r.reason_revision_reason_kind === REASON_KIND.PLANNING).at(-1)
  return { original, planning }
}

/** 갭을 셀 단위로 모은다. 한 셀에 두 종류 갭이 겹치면 한 줄에 함께 적는다. */
export function gapEntries(grid: Grid, gapView: GapView | null, reasons: ReasonView[], baselineCells: Cell[] = []): GapEntry[] {
  if (!gapView) return []
  const baseValue = new Map(baselineCells.map((c) => [c.cell_value_id, c.cell_value_normalized_value]))
  const kindOf = new Map(gapView.comparisons.map((c) => [c.gap_comparison_id, c.gap_comparison_comparison_kind]))
  const cellById = new Map(grid.cells.map((c) => [c.cell_value_id, c]))
  const rowById = new Map(grid.rows.map((r) => [r.data_row_id, r]))
  const reasonByGap = new Map<string, string[]>()
  for (const view of reasons) {
    for (const link of view.links) reasonByGap.set(link.gap_cell_id, [...(reasonByGap.get(link.gap_cell_id) ?? []), view.reason.gap_reason_id])
  }

  const entries = new Map<string, GapEntry>()
  for (const gap of gapView.gaps) {
    const cell = cellById.get(gap.current_cell_value_id ?? '')
    const row = rowById.get(cell?.data_row_id ?? '')
    if (!cell || !row) continue
    const entry = entries.get(cell.cell_value_id) ?? {
      address: cell.cell_value_source_cell, cellId: cell.cell_value_id, sheetId: row.version_sheet_id, account: row.data_row_account_key,
      periodStart: cell.cell_value_period_start, planDelta: null, estimateDelta: null, planBase: null, approvedBase: null, gapIds: [], reasonIds: [],
    }
    const isPlan = kindOf.get(gap.gap_comparison_id) === GAP_KIND.PLAN
    const base = baseValue.get(gap.baseline_cell_value_id ?? '') ?? null
    entries.set(cell.cell_value_id, {
      ...entry,
      planDelta: isPlan ? gap.gap_cell_delta_value : entry.planDelta,
      estimateDelta: isPlan ? entry.estimateDelta : gap.gap_cell_delta_value,
      planBase: isPlan ? base : entry.planBase,
      approvedBase: isPlan ? entry.approvedBase : base,
      gapIds: [...entry.gapIds, gap.gap_cell_id],
      reasonIds: [...new Set([...entry.reasonIds, ...(reasonByGap.get(gap.gap_cell_id) ?? [])])],
    })
  }
  return [...entries.values()]
}

/** 한 시트의 셀 표식. 색만이 아니라 무늬·글자 표식으로 그리도록 종류만 알려 준다. */
export function buildMarks(sheetId: string, issues: ParseIssue[], entries: GapEntry[], reasons: ReasonView[], highlightedReasonId: string | null): Map<string, CellMarks> {
  const marks = new Map<string, CellMarks>()
  const merge = (address: string, patch: CellMarks) => marks.set(address, { ...marks.get(address), ...patch })
  const cellCountByReason = new Map(reasons.map((view) => [view.reason.gap_reason_id, entries.filter((e) => e.reasonIds.includes(view.reason.gap_reason_id)).length]))

  for (const issue of issues) {
    if (issue.version_sheet_id === sheetId && issue.parse_issue_source_range) merge(issue.parse_issue_source_range, { needsReview: true })
  }
  for (const entry of entries.filter((e) => e.sheetId === sheetId)) {
    merge(entry.address, {
      planGap: entry.planDelta != null || undefined,
      estimateGap: entry.estimateDelta != null || undefined,
      reasonLinked: entry.reasonIds.length > 0 || undefined,
      // 셀 하나짜리 소명은 엑셀 메모처럼 모서리 표시를 한다.
      memo: entry.reasonIds.some((id) => cellCountByReason.get(id) === 1) || undefined,
      highlighted: (highlightedReasonId != null && entry.reasonIds.includes(highlightedReasonId)) || undefined,
    })
  }
  return marks
}
