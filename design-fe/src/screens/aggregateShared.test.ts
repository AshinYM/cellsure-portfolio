import { expect, test } from 'vitest'
import type { AggregateValue } from '../api/schema'
import { VALUE_TYPE } from '../domain/codes'
import { monthsWithAmounts } from './aggregateShared'

const value = (period_month: string, account_key: string, approved: string | null, adjustment: string | null = null): AggregateValue => ({
  period_month, account_key, value_type: VALUE_TYPE.ESTIMATE, approved_amount: approved, adjustment_amount: adjustment, total_amount: approved,
})

test('고른 계정에 금액이 하나라도 있는 달만 남긴다', () => {
  const values = [
    value('2025-01-01', 'BWA', null),
    value('2026-02-01', 'BWA', '530137'),
    value('2026-03-01', 'BWA', null, '-25'),
    value('2026-04-01', 'VAS', '100'),
  ]
  expect(monthsWithAmounts(values, 'BWA')).toEqual(['2026-02-01', '2026-03-01'])
})

test('금액이 있는 달이 없으면 빈 목록이다', () => {
  expect(monthsWithAmounts([value('2025-01-01', 'BWA', null)], 'BWA')).toEqual([])
})
