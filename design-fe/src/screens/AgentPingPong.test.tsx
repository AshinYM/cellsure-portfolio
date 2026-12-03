import { cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { ApiError } from '../api/client'
import { api } from '../api/endpoints'
import { installMockServer } from '../api/mock/server'
import { renderApp, versionId } from '../test/app'

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

const PINGPONG = '/agent?view=pingpong'

test('Agent 화면의 Agent 협업 현황 탭을 누르면 대화방 목록이 열린다', async () => {
  renderApp('/agent')

  fireEvent.click(await screen.findByRole('link', { name: '협업 현황' }))

  expect((await screen.findByTestId('location')).textContent).toBe(PINGPONG)
  const table = await screen.findByRole('complementary', { name: '조직별 대화방' })
  expect(within(table).getAllByRole('button')).toHaveLength(2) // 조직 대화방 + 전사 집계
  expect(within(table).getByRole('button', { name: '전사 집계' })).toBeTruthy()
  expect(screen.getByText('대화방을 고르세요')).toBeTruthy()
  expect(document.querySelectorAll('.state img')).toHaveLength(0)
})

test('대화방을 고르면 Agent 간 메시지와 인라인 확인 카드와 묶인 제안과 접이식 감사 기록이 보인다', async () => {
  renderApp(PINGPONG)
  const table = await screen.findByRole('complementary', { name: '조직별 대화방' })

  fireEvent.click(within(table).getByRole('button', { name: /ORG-A/ }))

  const detail = await screen.findByRole('region', { name: '대화방 상세' })
  const messages = await within(detail).findByRole('list', { name: 'Agent 간 메시지' })
  expect(within(messages).getAllByRole('listitem')).toHaveLength(6) // 메시지 5건(요청·초안·보완 요청·수정 초안·승인 제안) + 제안 등록
  expect(within(messages).getByText('반려 보완 요청')).toBeTruthy()
  expect(within(messages).getByText('보완 응답 완료')).toBeTruthy()
  expect(within(messages).getByText(/승인·반려 제안 등록/)).toBeTruthy()
  expect(within(messages).getByText(/갭 두 건에 소명이 필요합니다/)).toBeTruthy()
  expect(within(messages).getByText('소명 요청')).toBeTruthy()
  expect(within(messages).queryByText('REQUEST')).toBeNull()
  expect(within(detail).getByRole('region', { name: '확인 필요한 제안' })).toBeTruthy()
  expect(within(detail).queryByRole('textbox')).toBeNull()
  expect(within(detail).queryByRole('list', { name: '사람 확인 4단계' })).toBeNull()
  expect(within(within(detail).getByRole('list', { name: '묶인 제안' })).getAllByRole('listitem').length).toBeGreaterThan(0)
  fireEvent.click(within(detail).getByText(/감사 기록 펼치기/))
  const audit = within(detail).getByRole('table', { name: '감사 기록' })
  expect(within(audit).getAllByRole('row')).toHaveLength(6) // 머리글 + 메시지 5건(확정 이벤트 없음)
  expect((await screen.findByTestId('location')).textContent).toMatch(/^\/agent\?view=pingpong&thread=version(:|%3A)/)
})

test('확정한 제안은 타임라인 마일스톤과 감사 기록에 오른다', async () => {
  const server = installMockServer()
  const proposal = server.db.agentProposals.find((p) => p.agent_proposal_id === 'prop-seed-1')!
  Object.assign(proposal, { agent_proposal_status: 'CONFIRMED', agent_proposal_decided_at: '2026-11-09T09:20:00+09:00', decided_by_app_user_id: 'u-a1' })
  renderApp(`${PINGPONG}&thread=version:${versionId(server, 'led-a', 3)}`, 'u-a1', server)

  await screen.findByRole('list', { name: 'Agent 간 메시지' })
  const timeline = within(screen.getByRole('region', { name: '대화방 상세' })).getByRole('list', { name: 'Agent 간 메시지' })
  expect(within(timeline).getByText(/소명 제출을 확정해 검토 요청함/)).toBeTruthy()
  expect(within(timeline).getByText('사람 확인')).toBeTruthy() // 사람이 확정한 순간은 Agent 메시지와 구분해 표시한다
  fireEvent.click(within(screen.getByRole('region', { name: '대화방 상세' })).getByText(/감사 기록 펼치기/))
  const audit = within(screen.getByRole('region', { name: '대화방 상세' })).getByRole('table', { name: '감사 기록' })
  expect(within(audit).getByText('소명 제출 확정')).toBeTruthy()
  expect(within(audit).getAllByRole('row')).toHaveLength(7) // 머리글 + 메시지 5건 + 확정 1건
})

test('조직 담당자는 자기 조직의 버전 대화방만 보고 회차 대화방은 보지 못한다', async () => {
  renderApp(PINGPONG, 'u-a1')

  const table = await screen.findByRole('complementary', { name: '조직별 대화방' })
  expect(within(table).getAllByRole('button')).toHaveLength(1)
  expect(within(table).queryByRole('button', { name: '전사 집계' })).toBeNull()
})

test('대화방이 하나도 없으면 단일 빈 상태와 Agent에게 맡기기 이동 단추가 보인다', async () => {
  vi.spyOn(api, 'agentThreads').mockResolvedValue([])
  renderApp(PINGPONG)

  expect(await screen.findByText('보여 줄 대화방이 없습니다')).toBeTruthy()
  expect(screen.queryByText('대화방을 고르세요')).toBeNull()
  expect(document.querySelectorAll('.state img')).toHaveLength(1)
  fireEvent.click(within(document.querySelector('.state') as HTMLElement).getByRole('button', { name: 'Agent에게 맡기기' }))
  expect(await screen.findByRole('form', { name: 'Agent에게 요청' })).toBeTruthy()
})

test('목록을 불러오지 못하면 다시 시도 단추로 다시 부른다', async () => {
  const load = vi.spyOn(api, 'agentThreads').mockRejectedValueOnce(new ApiError('INTERNAL_ERROR', '서버가 응답하지 못했습니다.', 500))
  renderApp(PINGPONG)

  expect(await screen.findByText('서버가 응답하지 못했습니다.')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: '다시 시도' }))

  await waitFor(() => expect(load).toHaveBeenCalledTimes(2))
  expect(await screen.findByRole('complementary', { name: '조직별 대화방' })).toBeTruthy()
})

test('대화방 상세를 불러오지 못하면 그 자리에서 다시 시도할 수 있다', async () => {
  const server = installMockServer()
  const detail = vi.spyOn(api, 'agentThread').mockRejectedValueOnce(new ApiError('NOT_FOUND', '대화방을 찾을 수 없습니다.', 404))
  renderApp(`${PINGPONG}&thread=version:${versionId(server, 'led-a', 3)}`, 'u-p1', server)

  expect(await screen.findByText('대화방을 찾을 수 없습니다.')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: '다시 시도' }))

  await waitFor(() => expect(detail).toHaveBeenCalledTimes(2))
  expect(await screen.findByRole('list', { name: 'Agent 간 메시지' })).toBeTruthy()
})

test('메시지와 제안이 없는 대화방은 타임라인과 감사 기록의 빈 상태를 보인다', async () => {
  const server = installMockServer()
  server.db.agentMessages = []
  server.db.agentProposals = []
  renderApp(`${PINGPONG}&thread=version:${versionId(server, 'led-a', 3)}`, 'u-p1', server)

  expect(await screen.findByText('아직 협업 기록이 없습니다')).toBeTruthy()
  fireEvent.click(screen.getByText(/감사 기록 펼치기/))
  expect(screen.getByText('남은 기록이 없습니다')).toBeTruthy()
})
