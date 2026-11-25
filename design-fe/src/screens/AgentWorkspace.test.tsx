import { fireEvent, render, screen, within } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import { api } from '../api/endpoints'
import { renderApp } from '../test/app'
import { AgentChat } from './agent/AgentChat'
import { AgentPendingActions } from './agent/AgentPendingActions'

test('Agent 기본 화면은 Ping-Pong 현황을 보여 주고 업무 집계를 조회하지 않는다', async () => {
  const fetchAggregate = vi.spyOn(api, 'aggregates')
  const fetchSubmissions = vi.spyOn(api, 'submissions')
  try {
    renderApp('/agent')
    const status = await screen.findByRole('region', { name: 'Ping-Pong 현황' })
    expect(within(status).getByText('A2A 연결 대기')).toBeTruthy()
    const activity = within(status).getByRole('region', { name: '최근 요청·응답' })
    expect(within(activity).getByText('A2A 서비스가 연결되면 요청과 응답이 표시됩니다.')).toBeTruthy()
    expect(within(activity).queryByRole('row')).toBeNull()
    expect(fetchAggregate).not.toHaveBeenCalled()
    expect(fetchSubmissions).not.toHaveBeenCalled()
    expect(screen.queryByRole('textbox', { name: '질문' })).toBeNull()
  } finally {
    fetchAggregate.mockRestore()
    fetchSubmissions.mockRestore()
  }
})

test('A2A 연결 전에는 확인 대기 목록이 비어 있고 확정과 반려를 할 수 없다', async () => {
  renderApp('/agent')

  const pending = await screen.findByRole('region', { name: '사람 확인 대기' })

  expect(within(pending).queryByRole('row')).toBeNull()
  for (const name of ['확정', '반려']) {
    const button = within(pending).getByRole<HTMLButtonElement>('button', { name })
    expect(button.disabled).toBe(true)
    expect(document.getElementById(button.getAttribute('aria-describedby')!)?.textContent).toContain('A2A 서비스 연결 후')
  }
})

test('대화 서비스 연결 전에는 질문 입력과 전송을 막고 숫자의 출처를 안내한다', async () => {
  renderApp('/agent')
  expect(await screen.findByRole('heading', { name: 'Agent' })).toBeTruthy()
  expect(screen.queryByRole('button', { name: '질문 보내기' })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: '에이전트 대화' }))

  expect(screen.getByText('대화 서비스 연결 대기')).toBeTruthy()
  expect(screen.getByText('아직 주고받은 메시지가 없습니다.')).toBeTruthy()
  expect(screen.getByText(/숫자는 정규화 DB 조회 결과/)).toBeTruthy()
  expect(screen.getByRole<HTMLTextAreaElement>('textbox', { name: '질문' }).disabled).toBe(true)
  expect(screen.getByRole<HTMLButtonElement>('button', { name: '질문 보내기' }).disabled).toBe(true)
})

test('조직 담당자가 개발용 Agent 주소에 직접 들어가면 볼 수 없다', async () => {
  renderApp('/agent', 'u-a1')
  expect(await screen.findByRole('heading', { name: '볼 수 없는 화면입니다' })).toBeTruthy()
})

test('사람 확인 기록의 상태와 실패 원인을 표시한다', () => {
  const proposal = { pending_id: 1, kind: 'SUBMIT_REASON', proposed_by: '조직 Agent', created_at: '2026-11-25T00:00:00Z' }
  render(<AgentPendingActions items={[
    { ...proposal, summary: '소명 검토 요청', status: 'PENDING' },
    { ...proposal, pending_id: 2, summary: '소명 처리 실패', status: 'FAILED', result: { error: 'FORBIDDEN', message: '처리 권한이 없습니다.' } },
    { ...proposal, pending_id: 3, summary: '소명 검토 요청 완료', status: 'CONFIRMED' },
    { ...proposal, pending_id: 4, summary: '소명 제안 폐기', status: 'DISCARDED' },
  ]} />)

  const table = screen.getByRole('table', { name: '사람 확인 기록' })
  expect(within(table).getByText('확인 대기')).toBeTruthy()
  const failed = within(table).getByRole('row', { name: /소명 처리 실패/ })
  expect(within(failed).getByText('실패')).toBeTruthy()
  expect(within(failed).getByText('처리 권한이 없습니다.')).toBeTruthy()
  expect(within(table).getByText('확정')).toBeTruthy()
  expect(within(table).getByText('반려')).toBeTruthy()
})

test('답변의 DB 조회값을 그대로 표시하고 각 숫자에서 해당 출처로 이동할 수 있다', () => {
  const source = { org_name: '조직 A', account_code: 'TEST', year_month: '2026-11' }
  render(<AgentChat answer={[
    '실적은 ',
    { ...source, value_type: 'ACTUAL', amount: '9007199254740993' },
    ', 계획은 ',
    { ...source, value_type: 'PLAN', amount: '0' },
    '입니다.',
  ]} />)

  const answer = screen.getByRole('region', { name: '답변' })
  expect(answer.textContent).toContain('실적은 9007199254740993천원[1], 계획은 0천원[2]입니다.')
  for (const [index, valueType] of [[1, '실적'], [2, '계획']] as const) {
    const link = within(answer).getByRole('link', { name: `숫자 출처 ${index}` })
    const note = document.getElementById(link.getAttribute('href')!.slice(1))
    expect(note?.textContent).toBe(`조직 A · TEST · 2026-11 · ${valueType}`)
  }
})
