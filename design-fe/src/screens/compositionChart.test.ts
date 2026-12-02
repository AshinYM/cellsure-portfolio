import { expect, test } from 'vitest'
import type { AggregateView } from '../api/endpoints'
import { VALUE_TYPE } from '../domain/codes'
import { compositionChart } from './compositionChart'

const used = (ledgerId: string, organizationId: string, approved = true) => ({
  ledger: { ledger_id: ledgerId, organization_id: organizationId },
  version: approved ? { document_version_id: `v-${ledgerId}` } : null,
})
const orgValue = (ledger_id: string, period_month: string, approved_amount: string, value_type: string = VALUE_TYPE.ESTIMATE) => ({
  ledger_id, period_month, account_key: 'BWA', value_type, approved_amount,
})
const aggregate = (usedVersions: unknown[], organizationValues: unknown[]) =>
  ({ used_versions: usedVersions, values: [], organization_values: organizationValues }) as unknown as AggregateView
const names = (id: string | null | undefined) => `조직 ${id}`

test('조직 색 순서는 계정이 바뀌어도 집계 대상 순서를 따른다', () => {
  // Arrange: 첫 조직은 고른 달에 값이 없다
  const data = aggregate([used('L1', 'A'), used('L2', 'B'), used('L3', 'C')], [
    orgValue('L2', '2026-09-01', '200'), orgValue('L3', '2026-09-01', '100'),
  ])
  // Act
  const chart = compositionChart(data, 'BWA', ['2026-09-01'], names)
  // Assert: 값이 있는 조직만 범례에 남고, 슬롯은 원래 자리를 지킨다
  expect(chart.series).toEqual([
    { ledgerId: 'L2', label: '조직 B', slot: '2' },
    { ledgerId: 'L3', label: '조직 C', slot: '3' },
  ])
})

test('한 달의 조직 금액을 0에서부터 차례로 쌓고 합계를 낸다', () => {
  const data = aggregate([used('L1', 'A'), used('L2', 'B')], [
    orgValue('L1', '2026-09-01', '300'), orgValue('L2', '2026-09-01', '100'),
  ])
  const [column] = compositionChart(data, 'BWA', ['2026-09-01'], names).columns
  expect(column.parts.map(({ ledgerId, from, to }) => ({ ledgerId, from, to }))).toEqual([
    { ledgerId: 'L1', from: 0, to: 300 }, { ledgerId: 'L2', from: 300, to: 400 },
  ])
  expect(column.total).toBe('400')
  expect(column.parts[0].share).toBeCloseTo(0.75)
})

test('음수 금액은 0 아래로 따로 쌓는다', () => {
  const data = aggregate([used('L1', 'A'), used('L2', 'B')], [
    orgValue('L1', '2026-09-01', '300'), orgValue('L2', '2026-09-01', '-50'),
  ])
  const chart = compositionChart(data, 'BWA', ['2026-09-01'], names)
  expect(chart.columns[0].parts[1]).toMatchObject({ from: 0, to: -50 })
  expect(chart.columns[0].total).toBe('250')
  expect([chart.min, chart.max]).toEqual([-50, 300])
})

test('승인본이 없는 조직과 실적 칸은 그리지 않는다', () => {
  const data = aggregate([used('L1', 'A'), used('L2', 'B', false)], [
    orgValue('L1', '2026-09-01', '300', VALUE_TYPE.ACTUAL), orgValue('L2', '2026-09-01', '100'),
  ])
  const chart = compositionChart(data, 'BWA', ['2026-09-01'], names)
  expect(chart.series).toEqual([])
  expect(chart.columns[0]).toMatchObject({ parts: [], total: null })
})

test('여덟 번째 뒤 조직은 새 색을 만들지 않고 기타 색을 쓴다', () => {
  const ids = Array.from({ length: 9 }, (_, index) => `L${index + 1}`)
  const data = aggregate(ids.map((id) => used(id, id)), ids.map((id) => orgValue(id, '2026-09-01', '10')))
  const slots = compositionChart(data, 'BWA', ['2026-09-01'], names).series.map((s) => s.slot)
  expect(slots).toEqual(['1', '2', '3', '4', '5', '6', '7', '8', 'other'])
})
