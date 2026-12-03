import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { TermTooltip } from './ui'

const rect = (left: number, width: number, top = 100) => ({ left, right: left + width, width, top, bottom: top + 60, height: 60, x: left, y: top, toJSON: () => ({}) }) as DOMRect

afterEach(() => {
  vi.restoreAllMocks()
  document.body.innerHTML = ''
})

function placeBubbleAt(left: number, top = 100) {
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
    if (this.classList.contains('term-bubble')) return rect(left, 280, top)
    return this.classList.contains('main') ? rect(260, 1000) : rect(0, 0)
  })
}

function renderInMain() {
  const main = document.createElement('div')
  main.className = 'main'
  document.body.appendChild(main)
  return render(<TermTooltip term="갭" />, { container: main })
}

test('도움말 말풍선이 본문 왼쪽 밖(사이드바 밑)으로 나가면 본문 안으로 민다(QA #13)', () => {
  placeBubbleAt(150)
  renderInMain()

  fireEvent.click(screen.getByRole('button', { name: '갭 설명 보기' }))

  expect(screen.getByRole('tooltip').style.marginLeft).toBe('118px')
})

test('도움말 말풍선이 화면 오른쪽 밖으로 나가면 왼쪽으로 당긴다', () => {
  vi.spyOn(window, 'innerWidth', 'get').mockReturnValue(1280)
  placeBubbleAt(1100)
  renderInMain()

  fireEvent.click(screen.getByRole('button', { name: '갭 설명 보기' }))

  expect(screen.getByRole('tooltip').style.marginLeft).toBe('-108px')
})

test('도움말 말풍선이 본문 안에 있으면 위치를 바꾸지 않는다', () => {
  placeBubbleAt(500)
  renderInMain()

  fireEvent.click(screen.getByRole('button', { name: '갭 설명 보기' }))

  expect(screen.getByRole('tooltip').style.marginLeft).toBe('')
})

test('도움말 말풍선 위쪽이 화면 위로 잘리면 아래로 펼친다', () => {
  placeBubbleAt(500, -20)
  renderInMain()

  fireEvent.click(screen.getByRole('button', { name: '갭 설명 보기' }))

  expect(screen.getByRole('tooltip').classList.contains('term-bubble-below')).toBe(true)
})
