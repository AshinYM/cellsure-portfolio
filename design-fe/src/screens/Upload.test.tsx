import { fireEvent, screen, within } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import { ApiError } from '../api/client'
import { api } from '../api/endpoints'
import { renderApp } from '../test/app'

test('업로드가 차단되면 시트·셀별 사유를 표시하고 새 파일을 고를 때 지운다', async () => {
  const upload = vi.spyOn(api, 'upload').mockRejectedValueOnce(new ApiError('UPLOAD_BLOCKED', '파일 형식 오류', 422, [
    { issue_type: 'BAD_AMOUNT', sheet: 'OpEx', cell: 'J4', message: '숫자 형식을 확인하세요.' },
    { issue_type: 'MISSING_SHEET', sheet: null, cell: null, message: '필수 시트가 없습니다.' },
  ]))
  try {
    renderApp('/upload?ledger=led-d')
    const file = await screen.findByLabelText('회신 파일')
    fireEvent.change(file, { target: { files: [new File(['x'], '오류.xlsx')] } })
    fireEvent.click(screen.getByRole('button', { name: '업로드' }))

    const alert = within(await screen.findByRole('alert'))
    expect(alert.getByText(/OpEx.*J4/)).toBeTruthy()
    expect(alert.getByText('숫자 형식을 확인하세요.')).toBeTruthy()
    expect(alert.getByText('필수 시트가 없습니다.')).toBeTruthy()

    fireEvent.change(file, { target: { files: [new File(['x'], '수정.xlsx')] } })
    expect(screen.queryByText('필수 시트가 없습니다.')).toBeNull()
  } finally {
    upload.mockRestore()
  }
})

test('선택 가능한 원장이 하나면 바로 선택하고 업로드에 필요한 파일을 안내한다', async () => {
  renderApp('/upload', 'u-a1')
  const ledger = await screen.findByRole('combobox', { name: '원장' })
  expect(ledger).toHaveProperty('value', 'led-a')
  expect(screen.getByText('.xlsx 파일을 선택하세요.')).toBeTruthy()
})

test('업로드 화면 우측에 처리 절차 3단계와 재업로드 유의사항 안내 패널을 상시 표시한다', async () => {
  renderApp('/upload', 'u-p1')
  const guide = await screen.findByRole('complementary', { name: '업로드 처리 안내' })
  expect(within(guide).getByText('형식 확인')).toBeTruthy()
  expect(within(guide).getByText('숫자 읽기')).toBeTruthy()
  expect(within(guide).getByText('계획·승인본과 비교')).toBeTruthy()
  expect(within(guide).getByText(/원본 엑셀을 수정해 새 버전으로/)).toBeTruthy()
})
