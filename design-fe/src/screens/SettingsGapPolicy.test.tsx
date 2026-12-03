import { fireEvent, screen } from '@testing-library/react'
import { expect, test } from 'vitest'
import { renderApp } from '../test/app'

const save = () => screen.getByRole<HTMLButtonElement>('button', { name: '갭 기준 저장' })

test('갭 기준은 0보다 큰 숫자만 받고 0·음수·문자는 저장을 막는다', async () => {
  renderApp('/settings')
  const rate = await screen.findByLabelText('다음 회차부터 — 증감률(%)')
  const amount = screen.getByLabelText('다음 회차부터 — 금액(천원)')

  for (const value of ['0', '0.0', '-3', 'abc']) {
    fireEvent.change(amount, { target: { value } })
    expect(screen.getByText('0보다 큰 숫자로 적으세요.')).toBeTruthy()
    expect(save().disabled).toBe(true)
  }
  fireEvent.change(amount, { target: { value: '' } })
  fireEvent.change(rate, { target: { value: '0' } })
  expect(save().disabled).toBe(true)

  fireEvent.change(rate, { target: { value: '0.5' } })
  expect(screen.queryByText('0보다 큰 숫자로 적으세요.')).toBeNull()
  expect(save().disabled).toBe(false)
})

test('갭 판단 안내는 금액 칸이 아니라 두 칸 아래에 한 번만 둔다', async () => {
  renderApp('/settings')
  const amount = await screen.findByLabelText('다음 회차부터 — 금액(천원)')

  const note = screen.getByText('증감률과 금액 중 하나라도 기준을 초과하면 갭으로 봅니다. 한 칸만 적으면 그 기준만 봅니다.')
  expect(amount.closest('.field')!.contains(note)).toBe(false)
  expect(note.closest('.settings-fields')).toBeNull()
  expect(screen.queryByText(/기준값이 0이면/)).toBeNull()
})
