import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { api } from '../api/endpoints'
import { installMockServer } from '../api/mock/server'
import { MOCK_USER_KEY } from '../api/mock/shared'
import { renderApp, versionId } from '../test/app'

const rowOf = (name: string) => screen.getByRole('rowheader', { name }).closest('tr')!

afterEach(() => vi.restoreAllMocks())

test('Contingency 목록은 이어 온 달을 한 번만 보이고, 처음 넣은 사람과 때를 그대로 적는다', async () => {
  renderApp('/aggregates')
  await screen.findByRole('rowheader', { name: 'ORG-A' })

  fireEvent.change(screen.getByLabelText('월'), { target: { value: '2026-05' } })
  fireEvent.change(screen.getByLabelText('금액(천원)'), { target: { value: '15' } })
  fireEvent.change(screen.getByLabelText('근거'), { target: { value: '5월 유보' } })
  fireEvent.click(screen.getByRole('button', { name: 'Contingency 추가' }))
  await screen.findByText(/Contingency를 반영했습니다/)

  await waitFor(() => {
    const list = screen.getByRole('table', { name: 'Contingency 항목' })
    const rows = within(list).getAllByRole('row').slice(1)
    expect(rows).toHaveLength(3)
    expect(rows[0].textContent).toMatch(/2026-04\(25\).*11-08.*현재/)
    expect(rows[1].textContent).toMatch(/2026-05.*15.*5월 유보.*현재/)
    expect(rows[2].textContent).toMatch(/2026-04\(20\).*이력/)
  })
})

test('Contingency의 같은 달 값을 바꾸면 이전 값은 이력으로 남는다', async () => {
  renderApp('/aggregates')
  await screen.findByRole('rowheader', { name: 'ORG-A' })

  // 저장 안내가 떠도 재조회가 끝나기 전에는 기존 표가 남는다.
  const adjustments = api.adjustments
  let finishReload!: () => void
  const reload = new Promise<void>((resolve) => { finishReload = resolve })
  vi.spyOn(api, 'adjustments').mockImplementation(async (cycleId) => {
    await reload
    return adjustments(cycleId)
  })

  fireEvent.change(screen.getByLabelText('월'), { target: { value: '2026-04' } })
  fireEvent.change(screen.getByLabelText('금액(천원)'), { target: { value: '-40' } })
  fireEvent.change(screen.getByLabelText('근거'), { target: { value: '추가 유보' } })
  fireEvent.click(screen.getByRole('button', { name: 'Contingency 추가' }))
  await screen.findByText(/Contingency를 반영했습니다/)

  const list = screen.getByRole('table', { name: 'Contingency 항목' })
  expect(within(list).getAllByRole('row')[1].textContent).toMatch(/\(25\).*현재/)
  finishReload()
  await waitFor(() => {
    const refreshed = screen.getByRole('table', { name: 'Contingency 항목' })
    const rows = within(refreshed).getAllByRole('row').slice(1)
    expect(rows).toHaveLength(3)
    expect(rows[0].textContent).toMatch(/2026-04\(40\).*추가 유보.*현재/)
    expect(rows[1].textContent).toMatch(/2026-04\(25\).*이력/)
    expect(rows[2].textContent).toMatch(/2026-04\(20\).*이력/)
  })
  expect(screen.getByText(/승인 금액 합계와 월별 전사 조정/)).toBeTruthy()
})

test('모든 갭에 소명이 붙은 제출에는 소명 요청 Ping을 권하지 않는다', async () => {
  const server = installMockServer()
  const id = versionId(server, 'led-a', 3)
  localStorage.setItem(MOCK_USER_KEY, 'u-a1')
  const { gaps } = await api.gaps(id)
  // 한 칸은 소명 하나에만 연결한다(D-17). 아직 소명이 없는 칸만 묶는다.
  const linked = new Set((await api.reasons(id)).flatMap((r) => r.links.map((l) => l.gap_cell_id)))
  await api.saveReason(id, { reason_revision_content: '나머지 칸 소명(예시)', gap_cell_ids: gaps.map((g) => g.gap_cell_id).filter((gapId) => !linked.has(gapId)) })
  renderApp('/submissions', 'u-p1', server)

  await screen.findByRole('rowheader', { name: 'ORG-A' })
  expect(within(rowOf('ORG-A')).queryByRole('button', { name: '소명 요청 Ping' })).toBeNull()
  expect(within(rowOf('ORG-A')).getByRole('link', { name: '갭·소명 보기' })).toBeTruthy()
})

test('갭이 없는 시트에서는 갭 전체 선택을 누를 수 없다', async () => {
  const server = installMockServer()
  renderApp(`/versions/${versionId(server, 'led-a', 3)}/gaps`, 'u-a1', server)

  const selectAll = await screen.findByRole('button', { name: '이 시트의 갭 전체 선택' })
  expect((selectAll as HTMLButtonElement).disabled).toBe(false)
  fireEvent.click(screen.getByRole('tab', { name: '매출 세부(예시)' }))
  expect((screen.getByRole('button', { name: '이 시트의 갭 전체 선택' }) as HTMLButtonElement).disabled).toBe(true)
  expect(screen.getByText('이 시트에는 갭이 없습니다.')).toBeTruthy()
})

test('올리지 못한 이유는 한 번만 말한다', async () => {
  renderApp('/upload?ledger=led-b', 'u-b1')

  fireEvent.change(await screen.findByLabelText('회신 파일'), { target: { files: [new File([''], '합성_손상.xlsx')] } })
  const submit = screen.getByRole<HTMLButtonElement>('button', { name: '업로드' })
  await waitFor(() => expect(submit.disabled).toBe(false))
  fireEvent.click(submit)

  const alert = (await screen.findByText(/업로드할 파일이 비어 있습니다/)).closest('[role="alert"]')!
  expect(alert.textContent!.match(/업로드되지 않았습니다/g)).toHaveLength(1)
})

test('조회용 비교에 견줄 자료가 없으면 왜 비었는지 알린다', async () => {
  renderApp('/gap-analysis?basis=MOM')

  expect(await screen.findByText('조건에 맞는 갭이 없습니다')).toBeTruthy()
  expect(screen.getByText(/전월 대비로 견줄 과거 자료가 없습니다/)).toBeTruthy()
})

test('볼 수 없는 화면에서는 상단 경로에 그 화면 이름을 적지 않는다', async () => {
  renderApp('/gap-analysis', 'u-a1')

  expect(await screen.findByText('볼 수 없는 화면입니다')).toBeTruthy()
  expect(screen.getByRole('banner').textContent).not.toContain('갭 분석')
})

test('역할 지정을 기다리는 사람은 지정됐는지 다시 확인할 수 있다', async () => {
  const server = renderApp('/submissions', 'u-n1')
  await screen.findByText('역할 지정을 기다리고 있습니다')

  const user = server.db.users.find((u) => u.app_user_id === 'u-n1')!
  server.db.users = server.db.users.map((u) => (u === user ? { ...u, app_user_role: 'ORG_MEMBER' } : u))
  fireEvent.click(screen.getByRole('button', { name: '다시 확인' }))

  expect(await screen.findByRole('link', { name: '제출 현황' })).toBeTruthy()
})

test('화면 테마는 상단 바에서 바로 바꾼다', async () => {
  renderApp('/validation')

  const theme = within(await screen.findByRole('banner')).getByRole('group', { name: '화면 테마' })
  fireEvent.click(within(theme).getByRole('button', { name: '다크' }))
  expect(document.documentElement.dataset.theme).toBe('dark')
  expect(within(theme).getByRole('button', { name: '다크' }).getAttribute('aria-pressed')).toBe('true')

  fireEvent.click(within(theme).getByRole('button', { name: '시스템 설정' }))
  expect(document.documentElement.dataset.theme).toBeUndefined()
})

test('업로드는 올린 뒤에 일어나는 일을 옆에 적고, 고를 원장이 없으면 나머지 입력을 접는다', async () => {
  renderApp('/upload', 'u-a1')

  const after = await screen.findByRole('region', { name: '올린 뒤에 일어나는 일' })
  expect(within(after).queryByText('계획·승인본과 비교')).toBeNull()
  fireEvent.change(screen.getByLabelText('원장'), { target: { value: 'led-a' } })
  expect(within(after).getAllByRole('listitem').map((item) => item.querySelector('b')?.textContent)).toEqual(['형식 확인', '숫자 읽기', '계획·승인본과 비교', '인식 결과 열림'])
  expect(within(screen.getByLabelText('원장')).getByRole('option', { name: 'ORG-A · 첨부1 · 2026' })).toBeTruthy()

  fireEvent.click(screen.getByLabelText('첨부2'))
  expect(screen.getByText('이 양식으로 고를 수 있는 원장이 없습니다.')).toBeTruthy()
  expect(screen.queryByLabelText('회신 파일')).toBeNull()
  expect(screen.queryByRole('button', { name: '업로드' })).toBeNull()
})

test('화면마다 채운 주 단추는 하나다: 소명이 남았으면 소명 저장, 전사 집계는 내보내기', async () => {
  const server = installMockServer()
  renderApp(`/versions/${versionId(server, 'led-a', 3)}/gaps`, 'u-a1', server)

  expect((await screen.findByRole('button', { name: '소명 저장(셀 연결)' })).className).toContain('primary')
  expect(screen.getByRole('button', { name: '검토 요청' }).className).not.toContain('primary')
})

test('전사 집계의 주 단추는 내보내기다', async () => {
  renderApp('/aggregates')

  expect((await screen.findByRole('button', { name: '.xlsx 내보내기' })).className).toContain('primary')
})
