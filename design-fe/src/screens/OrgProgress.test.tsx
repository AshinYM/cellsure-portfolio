import { screen, within } from '@testing-library/react'
import { expect, test } from 'vitest'
import { renderApp } from '../test/app'
import { PROGRESS_STEPS, progressStage } from './OrgProgress'
import { COMPARING_FILTER, COMPARISON_UNAVAILABLE, QUEUE_FILTER, REASON_FILTER } from './Submissions'

test('업무 단계는 제출 → 갭 비교 → 소명 → 검토 → 승인 4칸으로 센다', () => {
  expect(PROGRESS_STEPS).toEqual(['제출', '갭 비교', '소명', '검토', '승인'])
  expect(progressStage('미제출')).toBe(0)
  expect(progressStage(COMPARING_FILTER)).toBe(1)
  expect(progressStage(COMPARISON_UNAVAILABLE)).toBe(1)
  expect(progressStage(REASON_FILTER)).toBe(2)
  expect(progressStage('반려')).toBe(2)
  expect(progressStage(QUEUE_FILTER)).toBe(3)
  expect(progressStage('승인')).toBe(4)
})

test('경영기획 업무 홈은 조직별 진행을 가로 막대와 상태 글자로 보여 준다', async () => {
  renderApp('/home', 'u-p1')

  const chart = await screen.findByRole('region', { name: '조직별 진행' })
  const items = within(chart).getAllByRole('listitem').filter((item) => item.hasAttribute('data-stage'))
  expect(items.map((item) => item.querySelector('.org-progress-name')?.textContent)).toEqual(['ORG-A', 'ORG-B', 'ORG-C', 'ORG-D'])
  const orgA = items[0]
  // 색만으로 구분하지 않게 막대 끝에 상태 글자를 함께 둔다.
  expect(orgA.textContent).toContain('소명 필요 · 조직 차례')
  expect(orgA.getAttribute('data-stage')).toBe('2')
  expect(items[3].textContent).toContain('미제출')
  expect(items[3].getAttribute('data-stage')).toBe('0')
  // 단계 눈금과 범례
  expect(within(chart).getByRole('list', { name: '범례' })).toBeTruthy()
})

test('조직 담당자 업무 홈에는 조직별 진행을 두지 않는다', async () => {
  renderApp('/home', 'u-a1')
  await screen.findByRole('heading', { level: 1, name: '업무 홈' })
  expect(screen.queryByRole('region', { name: '조직별 진행' })).toBeNull()
})
