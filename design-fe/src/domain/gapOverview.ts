import type { GapOverview, ReasonView, Submission } from '../api/schema'
import { GAP_KIND, label } from './codes'

/** 한 가지 비교의 결과: 기준 값에서 얼마나, 몇 % 달라졌는지. */
export type Comparison = { gapId: string; baseline: string | null; delta: string | null; rate: string | null }

/** 갭 목록의 한 줄 = 한 칸. 같은 칸의 계획 대비와 추정 변경을 한 줄에 묶어, 같은 내용을 두 번 읽지 않게 한다. */
export type Gap = {
  id: string
  targetId: string
  organizationId: string
  /** 제출 최신 버전 번호(상세 표시용) */
  versionNo?: number | null
  /** 원본 시트. 검토 화면에서 이 칸을 바로 고르는 데 쓴다 */
  sheetId: string
  account: string
  periodStart: string | null
  periodKind: string | null
  valueKind: string | null
  /** 값 구분(ACTUAL=실적 · ESTIMATE=추정 · PLAN=계획). cell_value_value_kind(AMOUNT 등)와 분리한다. */
  valueType: string | null
  unit: string
  address: string
  current: string | null
  plan?: Comparison
  estimate?: Comparison
  reasons: ReasonView[]
  /** 이번 제출에서 없어진 줄. 현재 값이 없고 조직·계정·기간은 기준 셀에서 읽는다 */
  removed?: true
}

const amount = (comparison: Comparison | undefined) => Math.abs(Number(comparison?.delta ?? 0))
export const sizeOf = (gap: Gap) => Math.max(amount(gap.plan), amount(gap.estimate))
/** 그 칸에서 더 크게 벌어진 비교. 상세의 큰 숫자와 요약에 쓴다. */
export function widest({ plan, estimate }: Gap): [kind: string, comparison: Comparison] {
  if (plan && (!estimate || amount(plan) >= amount(estimate))) return [GAP_KIND.PLAN, plan]
  return [GAP_KIND.ESTIMATE, estimate ?? { gapId: '', baseline: null, delta: null, rate: null }]
}

/** 차이가 큰 칸부터 늘어놓는다. 금액은 계정을 넘어 더하지 않는다(매출과 비용을 한 숫자로 합치면 뜻이 없다, D-16·D-19). */
export function toGaps(overview: GapOverview, reasons: ReasonView[], submissions: readonly Submission[] = []): Gap[] {
  const comparisons = new Map(overview.comparisons.map((c) => [c.gap_comparison_id, c]))
  const cellById = new Map(overview.cells.map((c) => [c.cell_value_id, c]))
  const rowById = new Map(overview.rows.map((r) => [r.data_row_id, r]))
  const submissionByTarget = new Map(submissions.map((s) => [s.target.cycle_target_id, s]))
  const byCell = new Map<string, Gap>()
  for (const gap of overview.gaps) {
    // 서버는 임계를 넘지 않은 변동도 돌려준다. 넘은 것만 갭이다(M2-6).
    if (!gap.gap_cell_exceeds_threshold) continue
    // 없어진 줄은 현재 셀이 없어 기준 셀로 조직·계정·기간을 읽는다(M2-7).
    const removed = gap.current_cell_value_id == null
    const cell = cellById.get((removed ? gap.baseline_cell_value_id : gap.current_cell_value_id) ?? '')
    const row = rowById.get(cell?.data_row_id ?? '')
    const comparisonOfGap = comparisons.get(gap.gap_comparison_id)
    if (!cell || !row || !comparisonOfGap) continue
    const submission = submissionByTarget.get(comparisonOfGap.cycle_target_id)
    const organizationId = row.organization_id || submission?.ledger.organization_id || ''
    const versionNo = submission?.versions.at(-1)?.document_version_version_no ?? null
    const known = byCell.get(cell.cell_value_id) ?? {
      id: cell.cell_value_id, targetId: comparisonOfGap.cycle_target_id, organizationId, versionNo,
      sheetId: row.version_sheet_id, account: row.data_row_account_key ?? '계정 미확정', periodStart: cell.cell_value_period_start,
      periodKind: cell.cell_value_period_kind, valueKind: cell.cell_value_value_kind, valueType: cell.cell_value_value_type ?? null, unit: label(cell.cell_value_unit_code ?? ''),
      address: cell.cell_value_source_cell, current: removed ? null : cell.cell_value_normalized_value, reasons: [],
      ...(removed ? { removed: true as const } : {}),
    }
    const comparison: Comparison = { gapId: gap.gap_cell_id, baseline: cellById.get(gap.baseline_cell_value_id ?? '')?.cell_value_normalized_value ?? null, delta: gap.gap_cell_delta_value, rate: gap.gap_cell_delta_rate }
    const linked = reasons.filter((view) => view.links.some((link) => link.gap_cell_id === gap.gap_cell_id))
    byCell.set(cell.cell_value_id, { ...known, [comparisonOfGap.gap_comparison_comparison_kind === GAP_KIND.PLAN ? 'plan' : 'estimate']: comparison, reasons: [...new Set([...known.reasons, ...linked])] })
  }
  return [...byCell.values()].sort((a, b) => sizeOf(b) - sizeOf(a))
}

/** 돌아올 자리. 검토 화면이 "○○으로 돌아가기"를 보이는 데 쓴다. */
export type Back = { to: string; label: string }

/** 이 칸을 낸 제출 대상의 최신 버전과 원본 위치를 연다. */
export function reviewPath(gap: Gap, submissions: Submission[]): string | undefined {
  const versionId = submissions.find((s) => s.target.cycle_target_id === gap.targetId)?.versions.at(-1)?.document_version_id
  // 없어진 줄은 이번 버전 격자에 칸이 없어 고를 셀이 없다.
  if (gap.removed) return versionId && `/versions/${versionId}/gaps`
  return versionId && `/versions/${versionId}/gaps?sheet=${encodeURIComponent(gap.sheetId)}&cell=${encodeURIComponent(gap.address)}`
}
