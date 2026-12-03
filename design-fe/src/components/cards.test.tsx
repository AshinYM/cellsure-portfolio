import { render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { expect, test } from 'vitest'
import { ChartCard, FilterCard, StatCards, TableCard } from './cards'
import { Stat, Stats } from './viz'

const wrap = (node: React.ReactNode) => render(<MemoryRouter>{node}</MemoryRouter>)

test('숫자 카드 줄은 이름·숫자·단위를 읽히게 두고 강조 카드는 하나만 표시한다', () => {
  wrap(<StatCards label="이번 회차 제출" items={[
    { label: '내 차례', value: 3, unit: '건', icon: 'check', emphasis: true, to: '/submissions' },
    { label: '승인', value: '12', unit: '건', icon: 'baseline' },
    { label: '미제출', value: 0, unit: '건', icon: 'alert', tone: 'gap', note: '마감 12/10' },
  ]} />)

  const list = screen.getByRole('list', { name: '이번 회차 제출' })
  const cards = within(list).getAllByRole('listitem')
  expect(cards).toHaveLength(3)
  expect(cards[0].textContent).toContain('내 차례')
  expect(cards[0].textContent).toContain('3건')
  expect(cards[0].getAttribute('data-emphasis')).toBe('true')
  expect(cards[1].getAttribute('data-emphasis')).toBeNull()
  expect(cards[2].getAttribute('data-tone')).toBe('gap')
  expect(cards[2].textContent).toContain('마감 12/10')
  // 링크가 있는 카드는 카드 전체가 그 화면으로 가는 링크다.
  expect(within(cards[0]).getByRole('link', { name: /내 차례/ }).getAttribute('href')).toBe('/submissions')
  expect(within(cards[1]).queryByRole('link')).toBeNull()
})

test('표 카드는 제목 영역과 더 보기 링크를 둔다', () => {
  wrap(<TableCard title="검토 큐" moreTo="/submissions" moreLabel="검토 큐 더 보기"><table><tbody><tr><td>행</td></tr></tbody></table></TableCard>)

  const card = screen.getByRole('region', { name: '검토 큐' })
  expect(within(card).getByRole('heading', { level: 2, name: '검토 큐' })).toBeTruthy()
  const more = within(card).getByRole('link', { name: '검토 큐 더 보기' })
  expect(more.getAttribute('href')).toBe('/submissions')
  expect(more.textContent).toBe('더 보기')
  expect(within(card).getByRole('table')).toBeTruthy()
})

test('표 카드는 더 보기 대상이 없으면 링크를 두지 않는다', () => {
  wrap(<TableCard title="사용자"><p>본문</p></TableCard>)
  expect(within(screen.getByRole('region', { name: '사용자' })).queryByRole('link')).toBeNull()
})

test('검색 카드는 조회 조건 묶음으로 읽힌다', () => {
  wrap(<FilterCard label="조회 조건"><label>회차<select><option>11월</option></select></label></FilterCard>)
  const group = screen.getByRole('search', { name: '조회 조건' })
  expect(within(group).getByLabelText('회차')).toBeTruthy()
})

test('차트 카드는 제목과 보조 설명, 범례를 둔다', () => {
  wrap(<ChartCard title="조직별 진행" caption="2026년 11월 회차" legend={[{ label: '승인', tone: 'approved' }, { label: '검토 대기', tone: 'pending' }]}><svg role="img" aria-label="막대" /></ChartCard>)
  const card = screen.getByRole('region', { name: '조직별 진행' })
  expect(card.textContent).toContain('2026년 11월 회차')
  expect(within(card).getByRole('list', { name: '범례' }).textContent).toBe('승인검토 대기')
  expect(within(card).getByRole('img', { name: '막대' })).toBeTruthy()
})

test('요약 지표 카드의 선 아이콘은 장식이라 낭독기에 읽히지 않는다', () => {
  render(<Stats><Stat icon="check" label="내 차례" value={2} unit="건" tone="brand" /></Stats>)
  const card = screen.getByRole('group', { name: '내 차례' })
  expect(card.querySelector('.stat-icon svg')?.getAttribute('aria-hidden')).toBe('true')
  expect(card.getAttribute('data-tone')).toBe('brand')
  expect(card.textContent).toBe('내 차례2건')
})
