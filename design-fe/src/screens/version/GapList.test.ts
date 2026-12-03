import { expect, test } from 'vitest'
import type { ReasonView } from '../../api/schema'
import { amountBrief } from './GapList'

/** 줄바꿈 없는 띄어쓰기 */
const NBSP = String.fromCharCode(0xa0)
const kept = (text: string) => text.replaceAll(' ', NBSP)

function viewWith(accounts: Array<[string, string]>): ReasonView {
  return { reason: {} as ReasonView['reason'], revisions: [], links: [], account_amounts: accounts.map(([key, amount]) => ({ data_row_account_key: key, amount })) }
}

test('소명 금액 요약은 앞의 계정 몇 개만 온전한 금액으로 보이고 나머지는 개수로 줄인다', () => {
  // Arrange
  const view = viewWith([['BWA', '54552'], ['Biz Data', '-41828'], ['Data통화료', '133532'], ['VAS', '58121'], ['로밍', '41324']])

  // Act
  const brief = amountBrief(view, 3)

  // Assert: 숫자를 중간에서 자르지 않는다
  expect(brief).toBe([kept('BWA +54,552'), kept('Biz Data −41,828'), kept('Data통화료 +133,532'), kept('외 2개 계정')].join(' · '))
})

test('계정이 한도 이하면 전부 보인다', () => {
  expect(amountBrief(viewWith([['BWA', '54552']]), 3)).toBe(kept('BWA +54,552'))
})
