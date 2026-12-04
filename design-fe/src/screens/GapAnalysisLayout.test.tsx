import { fireEvent, screen, waitFor, within } from '@testing-library/react'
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
  const largest = screen.getByRole('group', { name: '가장 큰 차이' })
  expect(largest.getAttribute('data-tone')).toBe('brand')
  expect(largest.compareDocumentPosition(screen.getByRole('group', { name: '갭이 있는 칸' })) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
})

test('사유 모아 보기는 갭 목록과 다른 탭에 두고 고른 탭을 주소에 남긴다', async () => {
  renderApp('/gap-analysis', 'u-p1')

  await screen.findByRole('region', { name: '갭 목록' })
  const tabs = screen.getByRole('tablist', { name: '갭 분석 보기' })
  expect(within(tabs).getByRole('tab', { name: /갭 목록/, selected: true })).toBeTruthy()
  expect(screen.queryByRole('region', { name: '사유 모아 보기' })).toBeNull()

  fireEvent.click(within(tabs).getByRole('tab', { name: /사유 모아 보기/ }))

  const reasons = await screen.findByRole('region', { name: '사유 모아 보기' })
  expect(within(reasons).getByRole('heading', { level: 2, name: '사유 모아 보기' })).toBeTruthy()
  expect(within(reasons).getByRole('table', { name: '사유 모아 보기' }).closest('.reason-table-wrap')).not.toBeNull()
  expect(screen.queryByRole('region', { name: '갭 목록' })).toBeNull()
  expect(screen.getByRole('search', { name: '갭 조건' })).toBeTruthy()
  await waitFor(() => expect(screen.getByTestId('location').textContent).toContain('view=reasons'))
})

test('주소에 view=reasons가 있으면 사유 모아 보기 탭으로 바로 연다', async () => {
  renderApp('/gap-analysis?view=reasons', 'u-p1')

  expect(await screen.findByRole('region', { name: '사유 모아 보기' })).toBeTruthy()
  expect(screen.getByRole('tab', { name: /사유 모아 보기/, selected: true })).toBeTruthy()
})

