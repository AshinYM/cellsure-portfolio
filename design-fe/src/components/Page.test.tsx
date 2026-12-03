import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { expect, test, vi } from 'vitest'
import { NAV } from '../app/nav'
import { Page } from './ui'

test.each(NAV.flatMap(group => group.items))('$name 머리글에는 아이콘과 메뉴 이름만 표시한다', item => {
  const action = vi.fn()
  render(<MemoryRouter initialEntries={[item.to]}>
    <Page title={item.to === '/settings' ? '전사 설정' : item.name} purpose="화면 설명"
      context="2026년 9월 회차" actions={<button type="button" onClick={action}>새로 고침</button>}>
      <p>본문</p>
    </Page>
  </MemoryRouter>)
  const header = screen.getByRole('heading', { level: 1, name: item.name }).closest('.page-head')!
  expect(header.textContent).toBe(item.name)
  expect(header.querySelector('svg')).toBeTruthy()
  expect(screen.queryByText('화면 설명')).toBeNull()
  expect(header.contains(screen.getByText('2026년 9월 회차'))).toBe(false)
  const button = screen.getByRole('button', { name: '새로 고침' })
  expect(header.contains(button)).toBe(false)
  fireEvent.click(button)
  expect(action).toHaveBeenCalledTimes(1)
})

test('머리글 위에 화면 묶음과 화면 이름으로 현재 위치를 보여 준다', () => {
  render(<MemoryRouter initialEntries={['/submissions']}><Page title="제출 현황"><p>본문</p></Page></MemoryRouter>)
  const trail = screen.getByRole('navigation', { name: '현재 위치' })
  expect(trail.textContent).toBe('홈으로제출과 버전제출 현황')
  expect(screen.getByRole('link', { name: '홈으로' }).getAttribute('href')).toBe('/home')
  expect(trail.querySelector('[aria-current="page"]')?.textContent).toBe('제출 현황')
})
