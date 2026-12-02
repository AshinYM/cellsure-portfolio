import { act, cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { api } from '../api/endpoints'
import { installMockServer } from '../api/mock/server'
import { MOCK_USER_KEY } from '../api/mock/shared'
import { CYCLE_ID } from '../api/mock/seed'
import * as download from '../app/download'
import { renderApp } from '../test/app'
import { buildReportMessage } from './agent/report'

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

const finish = async () => {
  await act(() => vi.advanceTimersByTimeAsync(2100))
  await act(() => vi.advanceTimersByTimeAsync(2100))
}
const makeButton = (form: HTMLElement) => within(form).getByRole('button', { name: '초안 만들기' })

test('경영기획에게만 리포트 탭이 보인다', async () => {
  renderApp('/agent', 'u-p1')
  expect(await screen.findByRole('link', { name: '리포트' })).toBeTruthy()
  cleanup()

  renderApp('/agent', 'u-a1')
  await screen.findByRole('link', { name: 'Agent에게 맡기기' })
  expect(screen.queryByRole('link', { name: '리포트' })).toBeNull()
})

test('조직 담당자가 ?view=report로 들어와도 리포트 화면은 열리지 않는다', async () => {
  renderApp('/agent?view=report', 'u-a1')
  expect(await screen.findByRole('link', { name: '확인할 제안' })).toBeTruthy()
  expect(screen.queryByRole('form', { name: '리포트 초안 만들기' })).toBeNull()
})

test('월간 실적 요약은 요청문 틀에 값을 넣은 질문 실행을 만들고 완료되면 미리보기를 보인다', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const create = vi.spyOn(api, 'createAgentRun')
  renderApp('/agent?view=report')
  const form = await screen.findByRole('form', { name: '리포트 초안 만들기' })
  expect(screen.getByText(/초안이며 숫자는 DB 조회 결과/)).toBeTruthy()

  fireEvent.click(makeButton(form))

  await waitFor(() => expect(create).toHaveBeenCalledWith({ agent_run_kind: 'ASK', message: buildReportMessage('MONTHLY', '2026-11'), collection_cycle_id: CYCLE_ID }))
  expect(await screen.findByText(/Agent가 작성하는 중입니다/)).toBeTruthy()
  await finish()

  const preview = await screen.findByRole('article', { name: '리포트 미리보기' })
  expect(within(preview).getByRole('heading', { name: '월간 실적 요약 · 2026-11' })).toBeTruthy()
  expect(within(preview).getByText('AI 초안 · 사람이 검토 후 확정')).toBeTruthy()
  // 리포트 요청문은 출처 각주를 요구하므로 목 서버가 각주 붙은 분석 답을 돌려준다
  expect(within(preview).getByText(/지급수수료는 12억원입니다/)).toBeTruthy()
  expect(within(preview).getByText(/대상/)).toBeTruthy()
})

test('연간 갭 분석은 연도를 대상으로 보내고 그 해의 가장 늦은 회차에 붙인다', async () => {
  const create = vi.spyOn(api, 'createAgentRun')
  renderApp('/agent?view=report')
  const form = await screen.findByRole('form', { name: '리포트 초안 만들기' })

  fireEvent.change(within(form).getByRole('combobox', { name: '리포트 종류' }), { target: { value: 'ANNUAL' } })
  expect(within(form).queryByRole('combobox', { name: '대상 회차' })).toBeNull()
  fireEvent.click(makeButton(form))

  await waitFor(() => expect(create).toHaveBeenCalledWith({ agent_run_kind: 'ASK', message: buildReportMessage('ANNUAL', '2026년'), collection_cycle_id: CYCLE_ID }))
})

test('내려받기는 미리보기 내용을 Markdown 파일로 저장한다', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const save = vi.spyOn(download, 'saveBlob').mockImplementation(() => undefined)
  renderApp('/agent?view=report')
  fireEvent.click(makeButton(await screen.findByRole('form', { name: '리포트 초안 만들기' })))
  await screen.findByText(/Agent가 작성하는 중입니다/)
  await finish()

  fireEvent.click(await screen.findByRole('button', { name: '.md로 내려받기' }))

  expect(save).toHaveBeenCalledTimes(1)
  const [blob, fileName] = save.mock.calls[0]
  expect(fileName).toBe('CellSure_리포트_2026-11_월간실적요약.md')
  expect(blob.type).toContain('text/markdown')
  expect(await blob.text()).toContain('AI 초안 · 사람이 검토 후 확정')
})

test('이전에 만든 리포트만 목록에 나오고 눌러 다시 열 수 있다', async () => {
  const server = installMockServer()
  localStorage.setItem(MOCK_USER_KEY, 'u-p1')
  const legacyMessage = buildReportMessage('ANNUAL', '2026년').replace('연간 갭 분석·내년 계획 제안', '연간 갭 분석·내년 계획 제언')
  const report = await api.createAgentRun({ agent_run_kind: 'ASK', message: legacyMessage, collection_cycle_id: CYCLE_ID })
  await api.createAgentRun({ agent_run_kind: 'ASK', message: '지금 회차 상태는?' })
  for (let step = 0; step < 2; step += 1) await api.agentRun(report.agent_run_id) // 목 서버는 조회할 때마다 한 단계 진행한다
  renderApp('/agent?view=report', 'u-p1', server)

  const list = await screen.findByRole('list', { name: '이전 리포트' })
  expect(within(list).getAllByRole('listitem')).toHaveLength(1)
  fireEvent.click(within(list).getByRole('button', { name: /연간 갭 분석·내년 계획 제안 · 2026년/ }))

  const preview = await screen.findByRole('article', { name: '리포트 미리보기' })
  expect(within(preview).getByRole('heading', { name: '연간 갭 분석·내년 계획 제안 · 2026년' })).toBeTruthy()
})

test('실패한 요청은 이유를 알리고 다시 만들 수 있게 둔다', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const original = api.createAgentRun
  vi.spyOn(api, 'createAgentRun').mockImplementationOnce((input) => original({ ...input, message: `${input.message}\n실패` })) // 목 서버는 "실패"가 든 메시지를 실패시킨다
  renderApp('/agent?view=report')
  const form = await screen.findByRole('form', { name: '리포트 초안 만들기' })
  fireEvent.click(makeButton(form))
  await screen.findByText(/Agent가 작성하는 중입니다/)
  await finish()

  expect(await screen.findByText(/Agent가 응답하지 못했습니다/)).toBeTruthy()
  expect(makeButton(form)).toHaveProperty('disabled', false)
})

test('요청을 보내지 못하면 이유를 알린다', async () => {
  vi.spyOn(api, 'createAgentRun').mockRejectedValueOnce(new Error('서버가 응답하지 않습니다.'))
  renderApp('/agent?view=report')
  fireEvent.click(makeButton(await screen.findByRole('form', { name: '리포트 초안 만들기' })))

  expect(await screen.findByText('서버가 응답하지 않습니다.')).toBeTruthy()
})

test('월간 리포트 초안 폼은 마감 회차가 뒤에 있어도 현재 열린 회차를 기본으로 고른다', async () => {
  const server = renderApp('/agent?view=report')
  const openCycle = server.db.cycles[0]
  server.db.cycles = [
    openCycle,
    { ...openCycle, collection_cycle_id: 'cycle-closed-12', collection_cycle_collection_month: '2026-12-01', collection_cycle_status: 'CLOSED' },
  ]
  cleanup()
  renderApp('/agent?view=report', 'u-p1', server)

  const form = await screen.findByRole('form', { name: '리포트 초안 만들기' })
  const targetSelect = within(form).getByRole<HTMLSelectElement>('combobox', { name: '대상 회차' })
  expect(targetSelect.value).toBe(openCycle.collection_cycle_id)
})
