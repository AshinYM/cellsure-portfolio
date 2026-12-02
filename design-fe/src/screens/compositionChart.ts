import type { AggregateView } from '../api/endpoints'
import { sumAmounts } from '../domain/format'
import { orgEstimate } from './aggregateShared'

/** 조직 색은 여덟 칸만 쓴다. 그 뒤 조직은 새 색을 만들지 않고 기타 색으로 묶는다. */
const SERIES_SLOTS = 8

export type CompositionSeries = { ledgerId: string; label: string; slot: string }
export type CompositionPart = { ledgerId: string; raw: string; from: number; to: number; share: number }
export type CompositionColumn = { month: string; parts: CompositionPart[]; total: string | null }
export type CompositionChart = { series: CompositionSeries[]; columns: CompositionColumn[]; min: number; max: number }

function stack(month: string, amounts: Array<{ ledgerId: string; raw: string }>): CompositionColumn {
  const positive = amounts.reduce((sum, { raw }) => sum + Math.max(0, Number(raw)), 0)
  let up = 0
  let down = 0
  const parts = amounts.map(({ ledgerId, raw }) => {
    const value = Number(raw)
    const from = value < 0 ? down : up
    if (value < 0) down += value
    else up += value
    return { ledgerId, raw, from, to: from + value, share: positive > 0 && value > 0 ? value / positive : 0 }
  })
  return { month, parts, total: amounts.length ? sumAmounts(amounts.map(({ raw }) => raw)) : null }
}

/**
 * 월별 조직 구성 차트의 데이터. 색 자리(slot)는 집계 대상 순서로 고정해 계정을 바꿔도 조직 색이 그대로다.
 * 승인본이 없는 조직은 집계에 들어가지 않으므로 그리지 않는다.
 */
export function compositionChart(aggregate: AggregateView, account: string, months: string[], orgName: (id: string) => string): CompositionChart {
  const ledgers = aggregate.used_versions.flatMap((used, index) => used.version
    ? [{ ledgerId: used.ledger.ledger_id, label: orgName(used.ledger.organization_id), slot: index < SERIES_SLOTS ? String(index + 1) : 'other' }]
    : [])
  const columns = months.map((month) => stack(month, ledgers.flatMap(({ ledgerId }) => {
    const raw = orgEstimate(aggregate, ledgerId, month, account)
    return raw != null ? [{ ledgerId, raw }] : []
  })))
  const drawn = new Set(columns.flatMap(({ parts }) => parts.map((part) => part.ledgerId)))
  const ends = columns.flatMap(({ parts }) => parts.map((part) => part.to))
  return { series: ledgers.filter(({ ledgerId }) => drawn.has(ledgerId)), columns, min: Math.min(0, ...ends), max: Math.max(0, ...ends) }
}
