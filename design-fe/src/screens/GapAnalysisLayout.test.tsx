import { screen, within } from '@testing-library/react'
import { expect, test } from 'vitest'
import { renderApp } from '../test/app'

test('갭 분석은 조건·갭 목록·사유를 각각 카드로 묶는다', async () => {
  renderApp('/gap-analysis', 'u-p1')

  const list = await screen.findByRole('region', { name: '갭 목록' })
  expect(within(list).getByRole('heading', { level: 2, name: '갭 목록' })).toBeTruthy()
  expect(within(list).getByRole('table', { name: '갭 목록' })).toBeTruthy()
  const filters = screen.getByRole('search', { name: '갭 조건' })
  expect(within(filters).getByRole('group', { name: '비교 종류' })).toBeTruthy()
  expect(within(filters).getByLabelText('기준월')).toBeTruthy()
  const reasons = screen.getByRole('region', { name: '사유 모아 보기' })
  expect(within(reasons).getByRole('heading', { level: 2, name: '사유 모아 보기' })).toBeTruthy()
  const largest = screen.getByRole('group', { name: '가장 큰 차이' })
  expect(largest.getAttribute('data-tone')).toBe('brand')
  expect(largest.compareDocumentPosition(screen.getByRole('group', { name: '갭이 있는 칸' })) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
})
