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

test('업로드 화면은 중복 부제와 원장 하단 중복 설명을 제거하고 우측에 올리기 전 확인을 표시한다', async () => {
  renderApp('/upload', 'u-p1')
  const guide = await screen.findByRole('complementary', { name: '올리기 전 확인' })
  expect(screen.queryByText(/회신 파일을 올리면/)).toBeNull()
  expect(screen.queryByText(/원장은 조직 \+ 양식 \+ 경영계획 연도입니다/)).toBeNull()
  expect(screen.getByRole('button', { name: '원장 설명 보기' })).toBeTruthy()
  expect(within(guide).getByRole('heading', { name: '올리기 전 확인' })).toBeTruthy()
  expect(within(guide).getByText(/새 버전으로 올립니다/)).toBeTruthy()
  expect(within(guide).getByText(/\.xlsx · 최대 20MB/)).toBeTruthy()
  expect(within(guide).getByText(/대체됨/)).toBeTruthy()
})

test('양식→원장→파일 선행 단계가 준비되기 전에는 후속 입력을 잠그고 상위 재선택 시 하위 값을 초기화한다', async () => {
  renderApp('/upload', 'u-p1')
  const ledgerSelect = await screen.findByRole<HTMLSelectElement>('combobox', { name: '원장' })
  const fileInput = screen.getByLabelText<HTMLInputElement>('회신 파일')
  const commentInput = screen.getByLabelText<HTMLTextAreaElement>('업로드 코멘트')

  // 원장 미선택: 파일·경계 월·코멘트 모두 잠김
  expect(ledgerSelect.value).toBe('')
  expect(fileInput.disabled).toBe(true)
  expect(commentInput.disabled).toBe(true)

  // 원장 미선택 상태에서 파일을 드롭해도 무시된다
  fireEvent.drop(fileInput.closest('label')!, { dataTransfer: { files: [new File(['x'], '무시.xlsx')] } })
  expect(screen.queryByText('무시.xlsx')).toBeNull()

  // 원장 선택: 파일만 열리고 경계 월·코멘트는 유효한 파일 전까지 잠김
  fireEvent.change(ledgerSelect, { target: { value: 'led-a' } })
  expect(fileInput.disabled).toBe(false)
  expect(commentInput.disabled).toBe(true)

  // 유효한 파일 선택: 경계 월·코멘트 열림
  fireEvent.change(fileInput, { target: { files: [new File(['x'], 'A회신.xlsx')] } })
  expect(commentInput.disabled).toBe(false)

  // 하위 값 입력
  fireEvent.change(commentInput, { target: { value: 'ORG-A 8월 실적 반영' } })

  // 상위 원장 재선택: 파일·경계 월·코멘트가 이전 대상에 남지 않고 초기화·재잠금
  fireEvent.change(ledgerSelect, { target: { value: 'led-b' } })
  expect(screen.queryByText('A회신.xlsx')).toBeNull()
  expect(commentInput.value).toBe('')
  expect(commentInput.disabled).toBe(true)
})

test('실적·추정 경계 월은 고르지 않고 답안지 머리글에서 읽는다고 안내하며 지정 월을 보내지 않는다(QA #14)', async () => {
  const formSet = vi.spyOn(FormData.prototype, 'set')
  renderApp('/upload?ledger=led-a', 'u-a1')
  await screen.findByText(/회차에 제출합니다/)
  fireEvent.change(screen.getByLabelText('회신 파일'), { target: { files: [new File(['x'], '경계.xlsx')] } })

  expect(screen.queryByRole('radio', { name: /직접 지정|자동 판독/ })).toBeNull()
  expect(screen.queryByRole('combobox', { name: '실적 마감 월' })).toBeNull()
  expect(screen.getByText(/실적·추정 경계 월은 답안지 머리글에서 읽습니다/)).toBeTruthy()
  expect(screen.getByText(/2026년 11월 회차 파일이어야/)).toBeTruthy()
  expect(screen.getByText(/코멘트 없음/).textContent).not.toMatch(/경계 월/)

  fireEvent.click(screen.getByRole('button', { name: '업로드' }))
  await screen.findByText(/인식률/)
  expect(formSet.mock.calls.map(([key]) => key)).toContain('ledger_id')
  expect(formSet.mock.calls.map(([key]) => key)).not.toContain('document_version_actual_through_month')
  formSet.mockRestore()
})

test('업로드 스타일은 원장 라벨 폰트를 통일하고 원장 도움말 툴팁의 좌측 잘림을 방지한다', () => {
  const css = readFileSync(`${import.meta.dirname}/../styles/upload/layout.css`, 'utf8')
  expect(css).toMatch(/\.field-head label,\s*\.field-head \.label\s*\{[^}]*font-size:\s*var\(--cellsure-font-size-sm\);[^}]*font-weight:\s*var\(--font-weight-semibold\);/)
  expect(css).toMatch(/\.upload-fieldset > legend\.label\s*\{[^}]*font-size:\s*var\(--cellsure-font-size-sm\);[^}]*font-weight:\s*var\(--font-weight-semibold\);/)
  expect(css).toMatch(/\.field-head \.term-bubble\s*\{[^}]*left:\s*0;[^}]*translate:\s*0 0;/)
})
