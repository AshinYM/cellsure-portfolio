import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import { api } from '../api/endpoints'
import { ApiError } from '../api/client'
import { installMockServer } from '../api/mock/server'
import { SessionProvider, useCurrentCycle } from '../app/session'
import { renderApp } from '../test/app'
import { approveCycleTargets } from '../test/cycles'

function Focus({ year }: { year?: number }) {
  return <output data-testid="focus">{useCurrentCycle(year)?.collection_cycle_id}</output>
}

test.each([false, true])('회차 순서와 무관하게 선행 OPEN을 고르고 없으면 최신 마감을 고른다: %s', async (closed) => {
  const server = installMockServer()
  const cycle = server.db.cycles[0]
  server.db.cycles = [
    { ...cycle, collection_cycle_id: 'later', collection_cycle_collection_month: '2026-12-01', collection_cycle_status: closed ? 'CLOSED' : 'OPEN' },
    { ...cycle, collection_cycle_id: 'earlier', collection_cycle_collection_month: '2026-01-01', collection_cycle_status: closed ? 'CLOSED' : 'OPEN' },
    { ...cycle, collection_cycle_id: 'other-year', collection_cycle_planning_year: 2027, collection_cycle_collection_month: '2027-01-01' },
  ]
  localStorage.setItem('cellsure.mock.user', 'u-p1')
  render(<SessionProvider><Focus year={2026} /></SessionProvider>)
  await waitFor(() => expect(screen.getByTestId('focus').textContent).toBe(closed ? 'later' : 'earlier'))
})

test('기승인 제출 대상은 철회를 안내하고 파일을 골라도 업로드하지 않는다', async () => {
  renderApp('/upload?ledger=led-c', 'u-c1')
  expect(await screen.findByText('이번 회차 승인이 완료된 원장입니다. 수정하려면 먼저 승인본에서 승인을 철회하세요.')).toBeTruthy()
  fireEvent.change(screen.getByLabelText('회신 파일'), { target: { files: [new File(['x'], '월별.xlsx')] } })
  expect((screen.getByRole('button', { name: '업로드' }) as HTMLButtonElement).disabled).toBe(true)
})

test('월별 경계월 직접 지정은 회차 월로 시작하고 불일치하면 요청을 보내지 않는다', async () => {
  renderApp('/upload?ledger=led-a', 'u-a1')
  await screen.findByText(/회차에 제출합니다/)
  fireEvent.change(screen.getByLabelText('회신 파일'), { target: { files: [new File(['x'], '월별.xlsx')] } })
  fireEvent.click(screen.getByLabelText('직접 지정'))
  expect((screen.getByLabelText('실적 마감 월') as HTMLSelectElement).value).toBe('11')
  fireEvent.change(screen.getByLabelText('실적 마감 월'), { target: { value: '3' } })
  expect(await screen.findByText(/제출 회차 2026-11과 일치해야/)).toBeTruthy()
  expect((screen.getByRole('button', { name: '업로드' }) as HTMLButtonElement).disabled).toBe(true)
})

test('전체 승인 뒤 사유를 입력해 마감하면 다음 달 회차를 즉시 표시한다', async () => {
  const server = installMockServer()
  approveCycleTargets(server.db)
  renderApp('/submissions', 'u-p1', server)
  fireEvent.click(await screen.findByRole('button', { name: '회차 마감' }))
  const dialog = await screen.findByRole('dialog', { name: '회차를 마감할까요?' })
  // 어느 달이 열리는지 확인 창에서 미리 알린다.
  expect(dialog.textContent).toContain('2026년 11월 회차를 마감하고 2026년 12월 회차를 엽니다.')
  const confirm = within(dialog).getByRole<HTMLButtonElement>('button', { name: '마감 확정' })
  expect(confirm.disabled).toBe(true)
  fireEvent.change(within(dialog).getByRole('textbox', { name: '마감 사유' }), { target: { value: '전 조직 승인 확인' } })
  fireEvent.click(confirm)
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  expect(await screen.findByText('11월 회차를 마감했습니다. 12월 회차가 열렸습니다.')).toBeTruthy()
  expect(await screen.findByText('2026년 12월 회차')).toBeTruthy()
  expect(server.db.cycles.find((c) => c.collection_cycle_collection_month === '2026-11-01')?.collection_cycle_status).toBe('CLOSED')
})

test('12월 회차 마감은 다음 회차가 없다고 알리고 연도 종료를 안내한다', async () => {
  const server = installMockServer()
  approveCycleTargets(server.db)
  server.db.cycles = server.db.cycles.map((c) => c.collection_cycle_collection_month === '2026-11-01' ? { ...c, collection_cycle_collection_month: '2026-12-01' } : c)
  const close = vi.spyOn(api, 'closeCycle').mockResolvedValue({} as Awaited<ReturnType<typeof api.closeCycle>>)
  try {
    renderApp('/submissions', 'u-p1', server)
    fireEvent.click(await screen.findByRole('button', { name: '회차 마감' }))
    const dialog = await screen.findByRole('dialog', { name: '회차를 마감할까요?' })
    expect(dialog.textContent).toContain('2026년 12월 회차를 마감합니다. 마지막 회차라 다음 회차는 열리지 않습니다.')
    fireEvent.change(within(dialog).getByRole('textbox', { name: '마감 사유' }), { target: { value: '연말 마감' } })
    fireEvent.click(within(dialog).getByRole('button', { name: '마감 확정' }))
    expect(await screen.findByText('12월 회차를 마감했습니다. 2026년 회차가 모두 끝났습니다.')).toBeTruthy()
  } finally { close.mockRestore() }
})

test('미승인 대상이 남으면 마감 버튼을 비활성화한다', async () => {
  renderApp('/submissions')
  await screen.findByRole('rowheader', { name: 'ORG-D' })
  expect((screen.getByRole('button', { name: '회차 마감' }) as HTMLButtonElement).disabled).toBe(true)
})

test('마감 요청 중 중복 제출과 취소를 막고 서버 충돌을 안내한다', async () => {
  const server = installMockServer()
  approveCycleTargets(server.db)
  renderApp('/submissions', 'u-p1', server)
  let release!: () => void
  const gate = new Promise<void>((resolve) => { release = resolve })
  const close = vi.spyOn(api, 'closeCycle').mockImplementation(async () => { await gate; throw new ApiError('CONFLICT', '제출 상태가 바뀌었습니다.', 409) })
  try {
    fireEvent.click(await screen.findByRole('button', { name: '회차 마감' }))
    const dialog = screen.getByRole('dialog', { name: '회차를 마감할까요?' })
    fireEvent.change(within(dialog).getByLabelText('마감 사유'), { target: { value: '확인' } })
    const button = within(dialog).getByRole<HTMLButtonElement>('button', { name: '마감 확정' })
    fireEvent.click(button)
    fireEvent.click(button)
    expect(button.disabled).toBe(true)
    expect(within(dialog).getByRole<HTMLButtonElement>('button', { name: '취소' }).disabled).toBe(true)
    expect(close).toHaveBeenCalledTimes(1)
    release()
    expect(await within(dialog).findByRole('alert')).toHaveProperty('textContent', '제출 상태가 바뀌었습니다.')
  } finally { release(); close.mockRestore() }
})

test('과거 월 승인 철회 뒤 제출 현황은 새로 열린 선행 회차를 즉시 표시한다', async () => {
  const server = installMockServer()
  const cycle = server.db.cycles[0]
  server.db.cycles = [{ ...cycle, collection_cycle_status: 'CLOSED' }, { ...cycle, collection_cycle_id: 'dec', collection_cycle_collection_month: '2026-12-01' }]
  const id = server.db.versions.find((v) => v.ledger_id === 'led-c' && v.document_version_version_no === 2)!.document_version_id
  renderApp(`/versions/${id}/gaps`, 'u-p2', server)
  fireEvent.click(await screen.findByRole('button', { name: '승인 철회' }))
  const dialog = screen.getByRole('dialog', { name: '승인을 철회합니다' })
  fireEvent.click(within(dialog).getByRole('button', { name: '승인 철회' }))
  await screen.findByText(/승인을 철회했습니다/)
  fireEvent.click(screen.getByRole('link', { name: '제출 현황' }))
  expect(await screen.findByText('2026년 11월 회차')).toBeTruthy()
})
