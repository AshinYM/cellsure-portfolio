import { fireEvent, screen, within } from '@testing-library/react'
import { expect, test } from 'vitest'
import { renderApp } from '../test/app'

test('제출 현황 표는 조직·진행·소명 연결 열 정렬 헤더를 제공하고 오름·내림차순으로 정렬한다', async () => {
  renderApp('/submissions')
  const table = await screen.findByRole('table', { name: '회차별 제출 현황' })

  const orgHeader = within(table).getByRole('columnheader', { name: '조직' })
  const orgBtn = within(orgHeader).getByRole('button', { name: '조직' })
  expect(orgHeader.getAttribute('aria-sort')).toBe('none')

  fireEvent.click(orgBtn)
  expect(orgHeader.getAttribute('aria-sort')).toBe('ascending')
  const asc = within(table).getAllByRole('rowheader').map((row) => row.textContent)
  expect(asc).toEqual([...asc].sort((a, b) => (a ?? '').localeCompare(b ?? '', 'ko')))

  fireEvent.click(orgBtn)
  expect(orgHeader.getAttribute('aria-sort')).toBe('descending')
  const desc = within(table).getAllByRole('rowheader').map((row) => row.textContent)
  expect(desc).toEqual([...asc].reverse())

  fireEvent.click(orgBtn)
  expect(orgHeader.getAttribute('aria-sort')).toBe('none')

  const stageHeader = within(table).getByRole('columnheader', { name: '진행' })
  fireEvent.click(within(stageHeader).getByRole('button', { name: '진행' }))
  expect(stageHeader.getAttribute('aria-sort')).toBe('ascending')

  const gapHeader = within(table).getByRole('columnheader', { name: '소명 연결 / 갭 셀' })
  fireEvent.click(within(gapHeader).getByRole('button', { name: '소명 연결 / 갭 셀' }))
  expect(gapHeader.getAttribute('aria-sort')).toBe('ascending')
  expect(stageHeader.getAttribute('aria-sort')).toBe('none')
})

test('제출 현황 머리글에서 소명·원장 용어 툴팁을 열 수 있다', async () => {
  renderApp('/submissions')
  await screen.findByRole('table', { name: '회차별 제출 현황' })

  fireEvent.click(screen.getByRole('button', { name: '소명 설명 보기' }))
  expect(screen.getByRole('tooltip').textContent).toContain('기준 초과 갭 칸을 묶어 적는 변동 이유')
})
