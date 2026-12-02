import type { Cell, DataRow, GapView, Grid, ParseIssue, ReasonView } from '../api/schema'
import { GAP_KIND, issueKindLabel, REASON_KIND } from './codes'
import { formatAmount, formatDelta } from './format'
import type { CellMarks, CellNote } from './grid'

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
  /** 이번 버전에서 없어진 줄. 격자에 칸이 없어 sheetId는 빈 값이고 주소는 기준 버전의 칸이다 */
  removed?: true
}

/** 소명 대상으로 고른 갭의 키. 없어진 줄은 격자에 칸이 없어, 이번 버전의 같은 주소 칸과 섞이지 않게 따로 적는다. */
export const selectionKey = (entry: GapEntry): string => (entry.removed ? `removed:${entry.cellId}` : entry.address)

/** 소명 원문(조직 담당자가 쓴 최신 개정)과 경영기획 정리본(최신). */
export function splitRevisions(view: ReasonView) {
  const original = view.revisions.filter((r) => r.reason_revision_reason_kind === REASON_KIND.ORIGINAL).at(-1)
  const planning = view.revisions.filter((r) => r.reason_revision_reason_kind === REASON_KIND.PLANNING).at(-1)
  return { original, planning }
}

/**
 * 갭을 셀 단위로 모은다. 한 셀에 두 종류 갭이 겹치면 한 줄에 함께 적는다.
 * 서버는 임계를 넘지 않은 변동도 돌려주므로 넘은 것만 갭으로 센다(M2-6, 넘지 않은 칸은 소명 연결이 거부된다).
 * 이번 버전에서 없어진 줄은 현재 셀이 없어 기준 셀로 계정·기간을 적는다(M2-7).
 */
export function gapEntries(grid: Grid, gapView: GapView | null, reasons: ReasonView[], baselineCells: Cell[] = [], baselineRows: DataRow[] = []): GapEntry[] {
  if (!gapView) return []
  const baseCellById = new Map(baselineCells.map((c) => [c.cell_value_id, c]))
  const baseRowById = new Map(baselineRows.map((r) => [r.data_row_id, r]))
  const kindOf = new Map(gapView.comparisons.map((c) => [c.gap_comparison_id, c.gap_comparison_comparison_kind]))
  const cellById = new Map(grid.cells.map((c) => [c.cell_value_id, c]))
  const rowById = new Map(grid.rows.map((r) => [r.data_row_id, r]))
  const reasonByGap = new Map<string, string[]>()
  for (const view of reasons) {
    for (const link of view.links) reasonByGap.set(link.gap_cell_id, [...(reasonByGap.get(link.gap_cell_id) ?? []), view.reason.gap_reason_id])
  }

  const entries = new Map<string, GapEntry>()
  for (const gap of gapView.gaps) {
    if (!gap.gap_cell_exceeds_threshold) continue
    const baseCell = baseCellById.get(gap.baseline_cell_value_id ?? '')
    const current = cellById.get(gap.current_cell_value_id ?? '')
    const removed = gap.current_cell_value_id == null
    const cell = current ?? (removed ? baseCell : undefined)
    const row = removed ? baseRowById.get(cell?.data_row_id ?? '') : rowById.get(cell?.data_row_id ?? '')
    if (!cell || !row) continue
    const entry = entries.get(cell.cell_value_id) ?? {
      address: cell.cell_value_source_cell, cellId: cell.cell_value_id, sheetId: removed ? '' : row.version_sheet_id, account: row.data_row_account_key,
      periodStart: cell.cell_value_period_start, planDelta: null, estimateDelta: null, planBase: null, approvedBase: null, gapIds: [], reasonIds: [],
      ...(removed ? { removed: true as const } : {}),
    }
    const isPlan = kindOf.get(gap.gap_comparison_id) === GAP_KIND.PLAN
    const base = baseCell?.cell_value_normalized_value ?? null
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

function firstLine(text: string | undefined): string | undefined {
  if (!text) return undefined
  const line = text.split(/\r?\n/).map((part) => part.trim()).find(Boolean)
  return line || undefined
}

function mergeNote(prev: CellNote | undefined, next: CellNote): CellNote {
  return {
    kinds: [...new Set([...(prev?.kinds ?? []), ...next.kinds])],
    comparisons: [...(prev?.comparisons ?? []), ...next.comparisons],
    reason: next.reason ?? prev?.reason,
  }
}

function reasonPreview(reasonIds: readonly string[], reasonById: ReadonlyMap<string, ReasonView>): string | undefined {
  const first = reasonIds.map((id) => reasonById.get(id)).find((view): view is ReasonView => view != null)
  if (!first) return undefined
  const { original, planning } = splitRevisions(first)
  const line = firstLine(original?.reason_revision_content ?? planning?.reason_revision_content)
  if (!line) return undefined
  return reasonIds.length > 1 ? `${line} 외 ${reasonIds.length - 1}건` : line
}

function gapNote(entry: GapEntry, reasonById: ReadonlyMap<string, ReasonView>): CellNote {
  const kinds = [entry.planDelta != null && '계획 대비 갭', entry.estimateDelta != null && '추정 변경 갭'].filter((v): v is string => Boolean(v))
  const comparisons: string[] = []
  if (entry.planDelta != null) {
    comparisons.push(entry.planBase != null ? `계획 ${formatAmount(entry.planBase)} (${formatDelta(entry.planDelta)})` : `계획 대비 ${formatDelta(entry.planDelta)}`)
  }
  if (entry.estimateDelta != null) {
    comparisons.push(entry.approvedBase != null ? `승인 추정 ${formatAmount(entry.approvedBase)} (${formatDelta(entry.estimateDelta)})` : `추정 변경 ${formatDelta(entry.estimateDelta)}`)
  }
  const reason = reasonPreview(entry.reasonIds, reasonById)
  return reason ? { kinds, comparisons, reason } : { kinds, comparisons }
}

/** 한 시트의 셀 표식. 엑셀 조건부 서식 채우기 상태와 메모 상자 요약(갭 종류·비교 금액·소명 첫 줄)을 만든다. */
export function buildMarks(sheetId: string, issues: ParseIssue[], entries: GapEntry[], reasons: ReasonView[], highlightedReasonId: string | null): Map<string, CellMarks> {
  const marks = new Map<string, CellMarks>()
  const merge = (address: string, patch: CellMarks) => {
    const prev = marks.get(address)
    marks.set(address, { ...prev, ...patch, ...(patch.note ? { note: mergeNote(prev?.note, patch.note) } : {}) })
  }
  const reasonById = new Map(reasons.map((view) => [view.reason.gap_reason_id, view]))
  const cellCountByReason = new Map(reasons.map((view) => [view.reason.gap_reason_id, entries.filter((e) => e.reasonIds.includes(view.reason.gap_reason_id)).length]))

  for (const issue of issues) {
    if (issue.version_sheet_id !== sheetId || !issue.parse_issue_source_range) continue
    const detail = String((issue.parse_issue_detail as { message?: string } | null)?.message ?? '').trim()
    merge(issue.parse_issue_source_range, {
      needsReview: true,
      note: { kinds: ['확인 필요'], comparisons: [detail || issueKindLabel(issue.parse_issue_issue_type)] },
    })
  }
  for (const entry of entries.filter((e) => e.sheetId === sheetId)) {
    merge(entry.address, {
      planGap: entry.planDelta != null || undefined,
      estimateGap: entry.estimateDelta != null || undefined,
      reasonLinked: entry.reasonIds.length > 0 || undefined,
      // 셀 하나짜리 소명은 엑셀 메모처럼 모서리 표시를 한다.
      memo: entry.reasonIds.some((id) => cellCountByReason.get(id) === 1) || undefined,
      highlighted: (highlightedReasonId != null && entry.reasonIds.includes(highlightedReasonId)) || undefined,
      note: gapNote(entry, reasonById),
    })
  }
  return marks
}
