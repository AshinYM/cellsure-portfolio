import { render, screen } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import { ErrorBoundary } from './ui'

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
