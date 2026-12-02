import { expect, test } from 'vitest'
import type { Cell, DataRow, GapCell, GapOverview, Submission } from '../api/schema'
import { GAP_KIND } from '../domain/codes'
import { reviewPath, toGaps } from '../domain/gapOverview'

const row = { data_row_id: 'r1', version_sheet_id: 'sheet-1', organization_id: 'org-a', data_row_account_key: '외주용역비' } as DataRow
const cell = (id: string, value: string) => ({ cell_value_id: id, data_row_id: 'r1', cell_value_source_cell: 'E1', cell_value_period_start: '2026-04-01', cell_value_unit_code: '천원', cell_value_normalized_value: value }) as Cell
const gap = (patch: Partial<GapCell>) => ({ gap_cell_id: 'g1', gap_comparison_id: 'cmp-plan', baseline_cell_value_id: 'base', current_cell_value_id: 'cur', gap_cell_delta_value: '20', gap_cell_delta_rate: '0.2', gap_cell_exceeds_threshold: true, ...patch }) as GapCell
const overview = (gaps: GapCell[], cells: Cell[]) => ({ comparisons: [{ gap_comparison_id: 'cmp-plan', gap_comparison_comparison_kind: GAP_KIND.PLAN, cycle_target_id: 'target-2' }], gaps, cells, rows: [row] }) as GapOverview

test('임계를 넘지 않은 변동은 갭 분석 목록에 넣지 않는다', () => {
  const result = toGaps(overview([gap({ gap_cell_exceeds_threshold: false })], [cell('cur', '120'), cell('base', '100')]), [])

  expect(result).toEqual([])
})

test('이번 제출에서 없어진 줄의 갭도 기준 셀의 조직·계정·기간으로 목록에 넣는다', () => {
  const result = toGaps(overview([gap({ current_cell_value_id: null, gap_cell_delta_value: '-100', gap_cell_delta_rate: null })], [cell('base', '100')]), [])

  expect(result).toHaveLength(1)
  expect(result[0]).toMatchObject({ organizationId: 'org-a', account: '외주용역비', periodStart: '2026-04-01', current: null, removed: true })
  expect(result[0].plan).toMatchObject({ baseline: '100', delta: '-100' })
})

test('같은 조직의 원장이 여럿이어도 갭을 낸 원장의 검토 버전을 연다', () => {
  const [entry] = toGaps(overview([gap({})], [cell('cur', '120'), cell('base', '100')]), [])
  const submissions = ['1', '2'].map((id) => ({
    target: { cycle_target_id: `target-${id}` },
    ledger: { organization_id: 'org-a' },
    versions: [{ document_version_id: `version-${id}` }],
  }) as Submission)

  expect(reviewPath(entry, submissions)).toBe('/versions/version-2/gaps?sheet=sheet-1&cell=E1')
})

test('행에 organization_id가 없으면 제출 원장의 organization_id를 폴백으로 쓴다', () => {
  const nullOrgOverview = {
    ...overview([gap({})], [cell('cur', '120'), cell('base', '100')]),
    rows: [{ ...row, organization_id: null }],
  } as GapOverview
  const submissions = [{
    target: { cycle_target_id: 'target-2' },
    ledger: { organization_id: 'org-c' },
    versions: [{ document_version_id: 'version-2', document_version_version_no: 2 }],
  }] as Submission[]

  const [entry] = toGaps(nullOrgOverview, [], submissions)

  expect(entry.organizationId).toBe('org-c')
})

test('실적(ACTUAL)·추정(ESTIMATE) 구분은 cell_value_value_kind가 AMOUNT여도 cell_value_value_type에서 읽는다', () => {
  const actualCell = {
    ...cell('cur', '667658'),
    cell_value_period_start: '2026-07-01',
    cell_value_value_kind: 'AMOUNT',
    cell_value_value_type: 'ACTUAL',
  } as Cell

  const [entry] = toGaps(overview([gap({})], [actualCell, cell('base', '524064')]), [])

  expect(entry.valueType).toBe('ACTUAL')
})
