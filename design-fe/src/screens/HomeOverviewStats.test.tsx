import { screen, within } from '@testing-library/react'
import { expect, test } from 'vitest'
import { renderApp } from '../test/app'

test('업무 홈 금액 카드 4개는 아이콘과 천원 단위 글자 없이 숫자만 둔다', async () => {
  renderApp('/home', 'u-p1')
  const labels = ['승인 금액 (실적 + 추정)', '계획 대비 차이', '누적 계획', '누적 실적·승인 추정']
  const cards = await Promise.all(labels.map((name) => screen.findByRole('group', { name })))
  await within(cards[3]).findByText('1,240')
  for (const card of cards) {
    expect(card.querySelector('.stat-icon')).toBeNull()
    expect(card.textContent).not.toContain('천원')
  }
})
