import { cleanup, render, screen, within } from '@testing-library/react'
import { afterEach, expect, test } from 'vitest'
import { RichText } from './RichText'

afterEach(cleanup)

const REPLY = [
  '## 한 줄 요약',
  '지급수수료는 **12억원**입니다 [REF-01].',
  '',
  '- 광고선전비 집행 **당김**',
  '',
  '| 계정 | 실적 |',
  '|---|---:|',
  '| 지급수수료 | 1,200 |',
].join('\n')

test('굵게·제목·목록·표를 화면 요소로 그리고 마크다운 기호는 보이지 않는다', () => {
  const { container } = render(<RichText text={REPLY} />)

  expect(container.textContent).not.toContain('**')
  expect(container.textContent).not.toContain('##')
  expect(screen.getByText('12억원').tagName).toBe('STRONG')
  expect(screen.getByText('한 줄 요약').closest('.md-heading')).toBeTruthy()
  expect(within(screen.getByRole('list')).getByRole('listitem').textContent).toBe('광고선전비 집행 당김')
  const table = screen.getByRole('table')
  expect(within(table).getAllByRole('columnheader').map((cell) => cell.textContent)).toEqual(['계정', '실적'])
  expect(within(table).getByRole('cell', { name: '1,200' }).getAttribute('data-numeric')).toBe('true')
})

test('본문 글자는 넘겨받은 그리기 함수로 그려 출처 표기를 단추로 바꿀 수 있다', () => {
  render(<RichText text={REPLY} renderText={(text) => text.split(/(\[REF-\d+\])/).map((part, index) => /^\[REF/.test(part) ? <button key={index} type="button">{part}</button> : part)} />)

  expect(screen.getByRole('button', { name: '[REF-01]' })).toBeTruthy()
})

test('답변의 음수는 세모로 표시하고 날짜와 출처 번호는 보존한다', () => {
  const text = '2026-04-01 [REF-01] 대비 **-25천원** 및 −7.5%'
  const { container } = render(<RichText text={text} />)
  expect(container.textContent).toBe('2026-04-01 [REF-01] 대비 △25천원 및 △7.5%')
})
