import { readFileSync } from 'node:fs'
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

test('업로드 화면은 중복 부제와 원장 하단 중복 설명을 제거하고 우측에 제출 작업 유의사항을 표시한다', async () => {
  renderApp('/upload', 'u-p1')
  const guide = await screen.findByRole('complementary', { name: '제출 작업 유의사항' })
  expect(screen.queryByText(/회신 파일을 올리면/)).toBeNull()
  expect(screen.queryByText(/원장은 조직 \+ 양식 \+ 경영계획 연도입니다/)).toBeNull()
  expect(screen.getByRole('button', { name: '원장 설명 보기' })).toBeTruthy()
  expect(within(guide).getByRole('heading', { name: '제출 작업 유의사항' })).toBeTruthy()
  expect(within(guide).getByText(/원본 엑셀을 수정해 새 버전으로/)).toBeTruthy()
  expect(within(guide).getByText(/\.xlsx/)).toBeTruthy()
  expect(within(guide).getByText(/대체됨/)).toBeTruthy()
})

test('양식→원장→파일 선행 단계가 준비되기 전에는 후속 입력을 잠그고 상위 재선택 시 하위 값을 초기화한다', async () => {
  renderApp('/upload', 'u-p1')
  const ledgerSelect = await screen.findByRole<HTMLSelectElement>('combobox', { name: '원장' })
  const fileInput = screen.getByLabelText<HTMLInputElement>('회신 파일')
  const commentInput = screen.getByLabelText<HTMLTextAreaElement>('업로드 코멘트')
  const manualRadio = screen.getByLabelText<HTMLInputElement>('직접 지정')

  // 원장 미선택: 파일·경계 월·코멘트 모두 잠김
  expect(ledgerSelect.value).toBe('')
  expect(fileInput.disabled).toBe(true)
  expect(manualRadio.disabled).toBe(true)
  expect(commentInput.disabled).toBe(true)

  // 원장 미선택 상태에서 파일을 드롭해도 무시된다
  fireEvent.drop(fileInput.closest('label')!, { dataTransfer: { files: [new File(['x'], '무시.xlsx')] } })
  expect(screen.queryByText('무시.xlsx')).toBeNull()

  // 원장 선택: 파일만 열리고 경계 월·코멘트는 유효한 파일 전까지 잠김
  fireEvent.change(ledgerSelect, { target: { value: 'led-a' } })
  expect(fileInput.disabled).toBe(false)
  expect(manualRadio.disabled).toBe(true)
  expect(commentInput.disabled).toBe(true)

  // 유효한 파일 선택: 경계 월·코멘트 열림
  fireEvent.change(fileInput, { target: { files: [new File(['x'], 'A회신.xlsx')] } })
  expect(manualRadio.disabled).toBe(false)
  expect(commentInput.disabled).toBe(false)

  // 하위 값 입력
  fireEvent.click(manualRadio)
  fireEvent.change(screen.getByRole('combobox', { name: '실적 마감 월' }), { target: { value: '8' } })
  fireEvent.change(commentInput, { target: { value: 'ORG-A 8월 실적 반영' } })
  expect(screen.getByText(/1~8월 실적 · 9~12월 추정/)).toBeTruthy()

  // 상위 원장 재선택: 파일·경계 월·코멘트가 이전 대상에 남지 않고 초기화·재잠금
  fireEvent.change(ledgerSelect, { target: { value: 'led-b' } })
  expect(screen.queryByText('A회신.xlsx')).toBeNull()
  expect(commentInput.value).toBe('')
  expect(commentInput.disabled).toBe(true)
  expect(screen.getByLabelText<HTMLInputElement>('직접 지정').checked).toBe(false)
  expect(screen.getByLabelText<HTMLInputElement>('직접 지정').disabled).toBe(true)
})

test('실적·추정 경계 월은 확정 실적 마지막 월과 이후 추정 의미, 자동 판독과 직접 지정의 차이를 안내한다', async () => {
  renderApp('/upload?ledger=led-a', 'u-a1')
  const fileInput = await screen.findByLabelText<HTMLInputElement>('회신 파일')
  fireEvent.change(fileInput, { target: { files: [new File(['x'], '경계.xlsx')] } })

  expect(screen.getByRole('radio', { name: /자동 판독/ })).toBeTruthy()
  expect(screen.getByText(/확정 실적.*추정/)).toBeTruthy()
  expect(screen.getByText(/자동 판독은 엑셀 답안지 머리글을 읽어/)).toBeTruthy()

  fireEvent.click(screen.getByLabelText('직접 지정'))
  expect(screen.getByText(/직접 지정으로 파일 경계월을 덮어쓸 수 없습니다/)).toBeTruthy()
  fireEvent.change(screen.getByRole('combobox', { name: '실적 마감 월' }), { target: { value: '12' } })
  expect(screen.getByText(/1~12월 전체 실적/)).toBeTruthy()
})

test('업로드 스타일은 원장 라벨 폰트를 통일하고 원장 도움말 툴팁의 좌측 잘림을 방지한다', () => {
  const css = readFileSync(`${import.meta.dirname}/../styles/upload/layout.css`, 'utf8')
  expect(css).toMatch(/\.field-head label,\s*\.field-head \.label\s*\{[^}]*font-size:\s*var\(--cellsure-font-size-sm\);[^}]*font-weight:\s*var\(--font-weight-semibold\);/)
  expect(css).toMatch(/\.upload-fieldset > legend\.label\s*\{[^}]*font-size:\s*var\(--cellsure-font-size-sm\);[^}]*font-weight:\s*var\(--font-weight-semibold\);/)
  expect(css).toMatch(/\.field-head \.term-bubble\s*\{[^}]*left:\s*0;[^}]*translate:\s*0 0;/)
})
