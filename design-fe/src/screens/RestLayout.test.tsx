import { screen, within } from '@testing-library/react'
import { expect, test } from 'vitest'
import { renderApp } from '../test/app'

test('기준 버전 조회는 조직·원장·기준 선택을 조건 카드로 묶는다', async () => {
  renderApp('/baseline', 'u-p1')
  const filters = await screen.findByRole('search', { name: '기준 버전 조건' })
  expect(within(filters).getByLabelText('기준')).toBeTruthy()
})

test('원장·버전 계보는 원장 선택을 조건 카드로 둔다', async () => {
  renderApp('/ledgers', 'u-p1')
  const filters = await screen.findByRole('search', { name: '원장 선택' })
  expect(within(filters).getByRole('combobox')).toBeTruthy()
})

test('사용자 관리는 역할 필터·검색을 조건 카드로, 목록을 표 카드로 둔다', async () => {
  renderApp('/users', 'u-p1')
  const filters = await screen.findByRole('search', { name: '사용자 조건' })
  expect(within(filters).getByRole('group', { name: '역할 필터' })).toBeTruthy()
  const card = screen.getByRole('region', { name: '사용자 목록' })
  expect(card.classList.contains('board-card')).toBe(true)
  expect(within(card).getByRole('table')).toBeTruthy()
})

test('시나리오는 저장된 시나리오 목록을 표 카드로 둔다', async () => {
  renderApp('/scenarios', 'u-p1')
  const card = await screen.findByRole('region', { name: '저장된 시나리오' })
  expect(card.classList.contains('board-card')).toBe(true)
  expect(card.textContent).toContain('2개 저장됨')
})
