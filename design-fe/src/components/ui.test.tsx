import { fireEvent, render, screen } from '@testing-library/react'
import { StrictMode } from 'react'
import { expect, test, vi } from 'vitest'
import { Dialog, ErrorBoundary } from './ui'

function Broken(): never {
  throw new Error('그리다 실패')
}

test('화면을 그리다 난 오류는 그 화면 안에 가두고, 주소가 바뀌면 다시 그린다', () => {
  const silenced = vi.spyOn(console, 'error').mockImplementation(() => {})
  try {
    const { rerender } = render(<ErrorBoundary resetKey="/a"><Broken /></ErrorBoundary>)
    expect(screen.getByRole('alert').textContent).toContain('화면을 그리지 못했습니다')

    rerender(<ErrorBoundary resetKey="/b"><p>다른 화면</p></ErrorBoundary>)
    expect(screen.getByText('다른 화면')).toBeTruthy()
  } finally {
    silenced.mockRestore()
  }
})

test('확인 상자는 열려 있는 동안 온 닫힘 신호를 무시한다(개발 모드에서 열자마자 닫히지 않는다)', () => {
  const onClose = vi.fn()
  render(<StrictMode><Dialog title="확인" onClose={onClose} actions={null}>내용</Dialog></StrictMode>)
  const dialog = screen.getByRole('dialog', { hidden: true }) as HTMLDialogElement

  // 개발 모드는 효과를 한 번 더 돌린다. 첫 정리에서 닫으며 생긴 close 이벤트가 다시 연 뒤에 도착한다.
  dialog.setAttribute('open', '')
  fireEvent(dialog, new Event('close'))
  expect(onClose).not.toHaveBeenCalled()

  dialog.removeAttribute('open')
  fireEvent(dialog, new Event('close'))
  expect(onClose).toHaveBeenCalledTimes(1)
})
