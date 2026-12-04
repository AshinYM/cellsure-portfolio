import { fireEvent, screen, within } from '@testing-library/react'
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

test('갭 판단 안내는 모달에서 보고 닫아도 작성 중인 기준값이 남는다', async () => {
  renderApp('/settings')
  const amount = await screen.findByLabelText<HTMLInputElement>('다음 회차부터 — 금액(천원)')
  fireEvent.change(amount, { target: { value: '20000' } })

  const rule = /하나라도 기준을 초과하면 갭으로 봅니다/
  expect(screen.queryByText(rule)).toBeNull()
  const help = screen.getByRole('button', { name: '갭 기준 입력 안내' })
  help.focus()
  fireEvent.click(help)
  const dialog = within(screen.getByRole('dialog', { name: '갭 기준 입력 안내' }))
  expect(dialog.getByText(rule)).toBeTruthy()
  fireEvent.click(dialog.getByRole('button', { name: '닫기' }))
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(amount.value).toBe('20000')
  expect(document.activeElement).toBe(help)
})
