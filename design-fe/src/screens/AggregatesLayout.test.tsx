import { screen, within } from '@testing-library/react'
import { expect, test } from 'vitest'
import { renderApp } from '../test/app'

test('전사 집계는 조회 조건 다음에 반영 원장과 전사 금액을 보여 준다', async () => {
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
  const coverage = screen.getByText('집계 반영 원장 3/4건')
  const first = screen.getByRole('region', { name: '전사 누계' })
  const organizations = screen.getByRole('region', { name: '조직별 누계' })
  expect(filters.compareDocumentPosition(coverage) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  expect(coverage.compareDocumentPosition(first) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  expect(first.compareDocumentPosition(organizations) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
})
