import { act, cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { api } from '../api/endpoints'
import { renderApp } from '../test/app'

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

const askBox = () => screen.findByRole<HTMLTextAreaElement>('textbox', { name: /질문/ })

test('분석 대화 탭은 ?view=chat 주소로 열리고 숫자 출처 안내가 한 줄 보인다', async () => {
  renderApp('/agent?view=chat', 'u-p1')

  expect(await screen.findByRole('button', { name: '분석 대화', pressed: true })).toBeTruthy()
  expect(await screen.findByText(/답에 쓰인 숫자는 DB 조회 결과이며, 확정은 사람이 합니다/)).toBeTruthy()
  expect(await screen.findByText('아직 한 질문이 없습니다')).toBeTruthy()
})

test('탭 단추로 분석 대화에 들어갈 수 있다', async () => {
  renderApp('/agent', 'u-a1')
  fireEvent.click(await screen.findByRole('button', { name: '분석 대화' }))
  expect(await askBox()).toBeTruthy()
})

test('질문을 보내면 ASK 실행을 만들고 답을 만드는 중 상태를 거쳐 말풍선으로 답이 보인다', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const create = vi.spyOn(api, 'createAgentRun')
  renderApp('/agent?view=chat', 'u-p1')
  fireEvent.change(await askBox(), { target: { value: 'ORG-A 4월 지급수수료는?' } })

  fireEvent.click(screen.getByRole('button', { name: '질문 보내기' }))

  expect(await screen.findByText(/답을 만드는 중/)).toBeTruthy()
  expect(create).toHaveBeenCalledWith({ agent_run_kind: 'ASK', message: 'ORG-A 4월 지급수수료는?' })
  expect(screen.getByText('ORG-A 4월 지급수수료는?')).toBeTruthy()
  expect((await askBox()).value).toBe('')
  await act(() => vi.advanceTimersByTimeAsync(4300))
  expect(await screen.findByText(/질문에 답했습니다/)).toBeTruthy()
  expect(screen.queryByText(/답을 만드는 중/)).toBeNull()
  expect(screen.queryByRole('region', { name: '출처' })).toBeNull()
})

test('답에 각주가 있으면 본문 아래 출처 목록으로 나누어 보인다', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  renderApp('/agent?view=chat', 'u-p1')
  fireEvent.change(await askBox(), { target: { value: '출처를 붙여 답해 줘' } })
  fireEvent.click(screen.getByRole('button', { name: '질문 보내기' }))
  await screen.findByText(/답을 만드는 중/)

  await act(() => vi.advanceTimersByTimeAsync(4300))

  const sources = await screen.findByRole('region', { name: '출처' })
  expect(within(sources).getAllByRole('listitem')).toHaveLength(2)
  expect(within(sources).getByText(/ORG-A · 지급수수료/)).toBeTruthy()
  expect(within(sources).getByText('REF-02')).toBeTruthy()
  expect(screen.getByText(/지급수수료는 12억원입니다/)).toBeTruthy()
  expect(screen.queryByText(/근거 각주 원문 목록/)).toBeNull()
})

test('실패한 질문은 이유를 알린다', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  renderApp('/agent?view=chat', 'u-a1')
  fireEvent.change(await askBox(), { target: { value: '실패를 시험한다' } })
  fireEvent.click(screen.getByRole('button', { name: '질문 보내기' }))
  await screen.findByText(/답을 만드는 중/)

  await act(() => vi.advanceTimersByTimeAsync(4300))

  const alert = await screen.findByRole('alert')
  expect(alert.textContent).toContain('Agent가 응답하지 못했습니다')
})

test('내 이전 질문은 최근순으로 보이고 다른 종류의 요청은 빠진다', async () => {
  renderApp('/agent?view=chat', 'u-p1')
  await api.createAgentRun({ agent_run_kind: 'ASK', message: '첫 질문' })
  await api.createAgentRun({ agent_run_kind: 'REVIEW_AGGREGATE', message: '집계 검토 요청', collection_cycle_id: (await api.cycles())[0].collection_cycle_id })
  await api.createAgentRun({ agent_run_kind: 'ASK', message: '둘째 질문' })
  cleanup()
  renderApp('/agent?view=chat', 'u-p1')

  const turns = await screen.findAllByRole('article')
  expect(turns.map((turn) => within(turn).getByText(/질문$/).textContent)).toEqual(['둘째 질문', '첫 질문'])
  expect(screen.queryByText('집계 검토 요청')).toBeNull()
})

test('2000자를 넘는 질문은 보낼 수 없다', async () => {
  renderApp('/agent?view=chat', 'u-p1')
  fireEvent.change(await askBox(), { target: { value: 'x'.repeat(2001) } })

  expect(screen.getByText('2000자까지 쓸 수 있습니다.')).toBeTruthy()
  expect(screen.getByRole<HTMLButtonElement>('button', { name: '질문 보내기' }).disabled).toBe(true)
})

test('질문을 보내지 못하면 오류를 보이고 입력은 남긴다', async () => {
  vi.spyOn(api, 'createAgentRun').mockRejectedValueOnce(new Error('서버가 응답하지 않습니다'))
  renderApp('/agent?view=chat', 'u-p1')
  fireEvent.change(await askBox(), { target: { value: '보낼 질문' } })

  fireEvent.click(screen.getByRole('button', { name: '질문 보내기' }))

  await waitFor(() => expect(screen.getByRole('alert').textContent).toContain('서버가 응답하지 않습니다'))
  expect((await askBox()).value).toBe('보낼 질문')
})
