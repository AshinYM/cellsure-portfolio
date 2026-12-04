import { screen, within } from '@testing-library/react'
import { expect, test } from 'vitest'
import { renderApp } from '../test/app'

test('전사 집계는 조건 카드 → 숫자 카드 → 섹션 카드 순서로 쌓는다', async () => {
  renderApp('/aggregates', 'u-p1')
  await screen.findByRole('rowheader', { name: 'ORG-A · 첨부1 · 2026' })

  const filters = screen.getByRole('search', { name: '집계 조건' })
  expect(within(filters).getByRole('group', { name: '집계 기간' })).toBeTruthy()
  const titles = ['조직별 누계', '전사 누계', '원장별 누계', 'Contingency', '연결 합산']
  for (const title of titles) {
    const card = screen.getByRole('region', { name: title })
    expect(card.classList.contains('board-card')).toBe(true)
    expect(within(card).getByRole('heading', { level: 2, name: title })).toBeTruthy()
  }
  // 숫자 카드가 첫 섹션 카드보다 먼저 온다.
  const stats = document.querySelector('.aggregates-overview')!
  const first = screen.getByRole('region', { name: '조직별 누계' })
  expect(stats.compareDocumentPosition(first) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  expect(stats.querySelectorAll('.stat-icon svg')).toHaveLength(3)
})
