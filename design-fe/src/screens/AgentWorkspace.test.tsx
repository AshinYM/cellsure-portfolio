import { fireEvent, screen, within } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import { api } from '../api/endpoints'
import { renderApp } from '../test/app'

test('Agent 기본 화면은 Ping-Pong 현황을 보여 주고 업무 집계를 조회하지 않는다', async () => {
  const fetchAggregate = vi.spyOn(api, 'aggregates')
  const fetchSubmissions = vi.spyOn(api, 'submissions')
  try {
    renderApp('/agent')
    const status = await screen.findByRole('region', { name: 'Ping-Pong 현황' })
    expect(within(status).getByText('A2A 연결 대기')).toBeTruthy()
    for (const name of ['응답 대기', '사람 확인 대기', '실패']) {
      expect(within(within(status).getByRole('group', { name })).getByText('—')).toBeTruthy()
    }
    expect(within(status).getByRole('table', { name: '최근 요청·응답' })).toBeTruthy()
    expect(fetchAggregate).not.toHaveBeenCalled()
    expect(fetchSubmissions).not.toHaveBeenCalled()
    expect(screen.queryByRole('textbox', { name: '질문' })).toBeNull()
  } finally {
    fetchAggregate.mockRestore()
    fetchSubmissions.mockRestore()
  }
})

test('질문 입력은 에이전트 대화에 있고 탭을 다시 열어도 작성 중인 질문을 유지한다', async () => {
  renderApp('/agent')
  expect(await screen.findByRole('heading', { name: 'Agent' })).toBeTruthy()
  expect(screen.queryByRole('button', { name: '질문 보내기' })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: '에이전트 대화' }))
  expect(screen.getByText('아직 주고받은 메시지가 없습니다.')).toBeTruthy()
  const input = screen.getByRole('textbox', { name: '질문' })
  fireEvent.change(input, { target: { value: '이번 달 승인 금액 알려줘' } })
  expect(screen.getByRole('button', { name: '질문 보내기' }).hasAttribute('disabled')).toBe(true)
  fireEvent.click(screen.getByRole('button', { name: 'Ping-Pong 현황' }))
  fireEvent.click(screen.getByRole('button', { name: '에이전트 대화' }))
  expect((screen.getByRole('textbox', { name: '질문' }) as HTMLTextAreaElement).value).toBe('이번 달 승인 금액 알려줘')
})

test('조직 담당자가 개발용 Agent 주소에 직접 들어가면 볼 수 없다', async () => {
  renderApp('/agent', 'u-a1')
  expect(await screen.findByRole('heading', { name: '볼 수 없는 화면입니다' })).toBeTruthy()
})
