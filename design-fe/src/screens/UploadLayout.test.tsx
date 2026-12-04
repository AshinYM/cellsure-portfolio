import { fireEvent, screen, within } from '@testing-library/react'
import { expect, test } from 'vitest'
import { renderApp } from '../test/app'

test('업로드는 제출 대상 → 올릴 파일 → 추가 설정 순서로 묶고 필수 뱃지 없이 (선택)만 표시한다', async () => {
  renderApp('/upload?ledger=led-a', 'u-a1')

  const target = await screen.findByRole('region', { name: '제출 대상' })
  expect(within(target).getByRole('combobox', { name: '원장' })).toBeTruthy()
  // 회차 안내와 검토 대기 대체 경고는 원장 바로 아래(제출 대상 안)에 둔다.
  expect(await within(target).findByText(/2026년 11월 회차에 제출합니다/)).toBeTruthy()
  expect(await within(target).findByText(/검토 대기 중인/)).toBeTruthy()
  // 양식은 첨부1 하나라 따로 한 줄을 두지 않고 제출 대상 설명에 적는다.
  expect(target.textContent).toContain('첨부1 매출·OpEx')

  const file = screen.getByRole('region', { name: '올릴 파일' })
  expect(within(file).getByLabelText('회신 파일')).toBeTruthy()
  const extra = within(file).getByText('추가 설정').closest('details')!
  expect(extra.open).toBe(false)
  expect(extra.textContent).toContain('(선택)')
  expect(within(extra).getByLabelText('업로드 코멘트')).toBeTruthy()

  expect(document.querySelector('form')!.textContent).not.toContain('필수')
  expect(screen.getByRole('button', { name: '업로드' }).closest('.upload-actions')).not.toBeNull()
})

test('파일을 고르면 파일 행에 이름·크기와 지우기가 생기고 지우면 다시 고를 수 있다', async () => {
  renderApp('/upload?ledger=led-a', 'u-a1')
  fireEvent.change(await screen.findByLabelText('회신 파일'), { target: { files: [new File(['12345'], 'A회신.xlsx')] } })

  const row = screen.getByRole('group', { name: '고른 파일' })
  expect(row.textContent).toContain('A회신.xlsx')
  expect(row.textContent).toContain('5 B')
  fireEvent.click(within(row).getByRole('button', { name: '파일 지우기' }))
  expect(screen.queryByRole('group', { name: '고른 파일' })).toBeNull()
  expect((screen.getByLabelText('업로드 코멘트') as HTMLTextAreaElement).disabled).toBe(true)
})

test('오른쪽 안내 패널 없이 올리기 전 확인 세 줄은 업로드 단추 위에 둔다', async () => {
  renderApp('/upload', 'u-p1')
  const checks = await screen.findByRole('list', { name: '올리기 전 확인' })
  expect(document.querySelector('.upload-layout > aside')).toBeNull()
  expect(within(checks).getAllByRole('listitem')).toHaveLength(3)
  expect(checks.textContent).toContain('원본 엑셀')
  expect(checks.nextElementSibling?.className).toBe('upload-actions')
})
