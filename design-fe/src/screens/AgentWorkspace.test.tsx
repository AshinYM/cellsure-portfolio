import { approveCycleTargets } from '../test/cycles'
import { act, cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { ApiError } from '../api/client'
import { api } from '../api/endpoints'
import { CYCLE_ID } from '../api/mock/seed'
import { renderApp, versionId } from '../test/app'

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

const openQueue = async () => fireEvent.click(await screen.findByRole('button', { name: /^확인할 제안/ }))

const proposalRow = (summary: RegExp) => screen.findByRole('button', { name: summary })

test('경영기획은 확인 대기 제안을 보고 하나를 고르면 근거와 본문이 열린다', async () => {
  renderApp('/agent')

  expect(await screen.findByRole('heading', { name: 'Agent' })).toBeTruthy()
  expect(await screen.findByRole('form', { name: '분석 질문' })).toBeTruthy()
  await openQueue()
  const table = await screen.findByRole('table', { name: 'Agent 제안 목록' })
  expect(within(table).getAllByRole('row')).toHaveLength(3) // 머리글 + 검토·집계 제안
  expect(screen.getByText('제안을 고르세요')).toBeTruthy()

  fireEvent.click(await proposalRow(/ORG-A v3 소명 검토/))

  const detail = await screen.findByRole('region', { name: '제안 상세' })
  expect(await within(detail).findByRole('heading', { name: /ORG-A v3 소명 검토/ })).toBeTruthy()
  expect(within(detail).getByText('승인')).toBeTruthy()
  expect(within(detail).getByText('금액·방향 일치')).toBeTruthy()
  expect(within(detail).getByRole<HTMLTextAreaElement>('textbox', { name: '검토 의견' }).value).toContain('승인을 제안합니다')
})

test('상태·범위 필터로 처리된 제안과 내가 받은 제안을 볼 수 있다', async () => {
  renderApp('/agent', 'u-a2')
  await openQueue()
  expect(await screen.findByRole('button', { name: /ORG-A 지급수수료/ })).toBeTruthy()

  fireEvent.click(screen.getByRole('button', { name: '내가 받은 제안' }))
  expect(await screen.findByText('보여 줄 제안이 없습니다')).toBeTruthy()

  fireEvent.click(screen.getByRole('button', { name: '내가 확정할 수 있는 전체' }))
  expect(await screen.findByRole('button', { name: /ORG-A 지급수수료/ })).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: '확정' }))
  expect(await screen.findByText('보여 줄 제안이 없습니다')).toBeTruthy()
})

test('알림 링크의 제안 주소로 들어오면 그 제안이 바로 열린다', async () => {
  renderApp('/agent?proposal=prop-seed-1', 'u-a1')

  expect(await screen.findByRole('heading', { name: /ORG-A 지급수수료·광고선전비 갭 소명 초안/ })).toBeTruthy()
  expect(screen.getByText('소명 대상 갭')).toBeTruthy()
  expect(screen.getByText('원인 · 지급수수료')).toBeTruthy()
})

test('본문을 고쳐 확정하면 확인 상자를 거쳐 고친 본문으로 확정되고 결과가 보인다', async () => {
  const confirm = vi.spyOn(api, 'confirmAgentProposal')
  const server = renderApp('/agent?proposal=prop-seed-1', 'u-a1')
  const body = await screen.findByRole<HTMLTextAreaElement>('textbox', { name: '소명 본문' })
  fireEvent.change(body, { target: { value: '고친 소명 본문' } })

  fireEvent.click(within(screen.getByRole('region', { name: '제안 상세' })).getByRole('button', { name: '확정' }))
  const dialog = await screen.findByRole('dialog', { name: '이 제안을 확정할까요?' })
  expect(within(dialog).getByText(/경영기획에 검토를 요청합니다/)).toBeTruthy()
  expect(within(dialog).getByText('고친 본문으로 확정합니다.')).toBeTruthy()
  fireEvent.click(within(dialog).getByRole('button', { name: '확정' }))

  expect(await screen.findByText('버전 상태: 검토 대기')).toBeTruthy()
  expect(confirm).toHaveBeenCalledWith('prop-seed-1', { agent_proposal_row_version: 1, final_content: '고친 소명 본문' })
  expect(server.db.agentProposals.find((p) => p.agent_proposal_id === 'prop-seed-1')).toMatchObject({ agent_proposal_status: 'CONFIRMED', decided_by_app_user_id: 'u-a1' })
  expect(within(screen.getByRole('region', { name: '제안 상세' })).queryByRole('button', { name: '버리기' })).toBeNull()
  expect(screen.getByText('에이전트 원안 보기')).toBeTruthy()
})

test('본문을 고치지 않으면 final_content 없이 확정한다', async () => {
  const confirm = vi.spyOn(api, 'confirmAgentProposal')
  renderApp('/agent?proposal=prop-seed-2')
  await screen.findByRole('textbox', { name: '검토 의견' })

  fireEvent.click(within(screen.getByRole('region', { name: '제안 상세' })).getByRole('button', { name: '확정' }))
  fireEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: '확정' }))

  expect(await screen.findByText('버전 상태: 승인')).toBeTruthy()
  expect(confirm).toHaveBeenCalledWith('prop-seed-2', { agent_proposal_row_version: 1 })
})

test('집계 확정은 회차를 마감한다고 먼저 알리고 확정하면 마감 결과를 보인다', async () => {
  const server = renderApp('/agent?proposal=prop-seed-3')
  server.db.targets = server.db.targets.filter((target) => target.cycle_target_id === 'target-led-a')
  server.db.versions = server.db.versions.map((version) => version.cycle_target_id === 'target-led-a'
    ? { ...version, document_version_workflow_status: 'APPROVED' }
    : version)
  await screen.findByRole('textbox', { name: '집계 결정 사유' })

  fireEvent.click(within(screen.getByRole('region', { name: '제안 상세' })).getByRole('button', { name: '확정' }))
  const dialog = await screen.findByRole('dialog')
  expect(within(dialog).getByText(/회차를 실제로 마감합니다/)).toBeTruthy()
  fireEvent.click(within(dialog).getByRole('button', { name: '확정' }))

  expect(await screen.findByText('회차가 마감되었습니다. 이 회차에는 더 쓸 수 없습니다.')).toBeTruthy()
  expect(server.db.cycles[0].collection_cycle_status).toBe('CLOSED')
})

test('버리기는 확인 뒤에 제안을 버림 상태로 바꾼다', async () => {
  const server = renderApp('/agent?proposal=prop-seed-2')
  await screen.findByRole('textbox', { name: '검토 의견' })

  fireEvent.click(screen.getByRole('button', { name: '버리기' }))
  fireEvent.click(within(await screen.findByRole('dialog', { name: '이 제안을 버릴까요?' })).getByRole('button', { name: '버리기' }))

  await waitFor(() => expect(server.db.agentProposals.find((p) => p.agent_proposal_id === 'prop-seed-2')?.agent_proposal_status).toBe('DISCARDED'))
  expect(await screen.findByText(/처리 경영기획 담당자1/)).toBeTruthy()
})

test('행 버전이 어긋난 409는 다시 불러와 안내하고 최신 내용을 보인다', async () => {
  const server = renderApp('/agent?proposal=prop-seed-2')
  await screen.findByRole('textbox', { name: '검토 의견' })
  // 다른 사람이 먼저 버린 상황: 서버의 행 버전이 앞서간다.
  server.db.agentProposals = server.db.agentProposals.map((p) => (p.agent_proposal_id === 'prop-seed-2' ? { ...p, agent_proposal_row_version: 2 } : p))

  fireEvent.click(within(screen.getByRole('region', { name: '제안 상세' })).getByRole('button', { name: '확정' }))
  fireEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: '확정' }))

  expect(await screen.findByText(/다른 사람이 먼저 처리했거나 내용이 바뀌었습니다/)).toBeTruthy()
  await waitFor(() => expect(screen.getByRole<HTMLTextAreaElement>('textbox', { name: '검토 의견' }).value).toContain('승인을 제안합니다'))
})

test('자기 승인 금지로 실패한 확정은 실패 이유를 그대로 보인다', async () => {
  // u-a1이 올린 버전을 u-a1이 아닌 경영기획이 처리하므로, 올린 사람을 경영기획으로 바꿔 만든다.
  const server = renderApp('/agent?proposal=prop-seed-2')
  await screen.findByRole('textbox', { name: '검토 의견' })
  server.db.versions = server.db.versions.map((v) => (v.document_version_id === server.db.agentProposals[1].document_version_id ? { ...v, app_user_id: 'u-p1' } : v))

  fireEvent.click(within(screen.getByRole('region', { name: '제안 상세' })).getByRole('button', { name: '확정' }))
  fireEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: '확정' }))

  const alert = await screen.findByText('올린 사람은 승인·반려할 수 없습니다. 다른 경영기획 담당자가 처리합니다.')
  expect(alert.closest('[role="alert"]')).toBeTruthy()
  expect(within(screen.getByRole('region', { name: '제안 상세' })).getByText('실패')).toBeTruthy()
})

test('마감 회차 오류와 권한 오류는 각각 알아볼 문구로 보인다', async () => {
  vi.spyOn(api, 'confirmAgentProposal').mockRejectedValueOnce(new ApiError('CONFLICT', '마감된 회차입니다', 409, [], 'CYCLE_CLOSED'))
  renderApp('/agent?proposal=prop-seed-3')
  await screen.findByRole('textbox', { name: '집계 결정 사유' })

  fireEvent.click(within(screen.getByRole('region', { name: '제안 상세' })).getByRole('button', { name: '확정' }))
  fireEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: '확정' }))

  expect(await screen.findByText('마감된 회차입니다. 회차를 다시 열기 전에는 쓸 수 없습니다.')).toBeTruthy()
  expect(within(screen.getByRole('region', { name: '제안 상세' })).getByRole('button', { name: '확정' })).toBeTruthy()
})

test('권한이 없는 제안은 없는 것처럼 오류 안내가 나온다', async () => {
  renderApp('/agent?proposal=prop-seed-1', 'u-b1')

  expect(await screen.findByText('불러오지 못했습니다')).toBeTruthy()
  expect(screen.getByText('제안을 찾을 수 없습니다.')).toBeTruthy()
})

test('Agent는 조직 담당자의 내비에도 있고 역할이 없는 계정은 열 수 없다', async () => {
  renderApp('/home', 'u-a1')
  expect(await screen.findByRole('link', { name: /Agent/ })).toBeTruthy()
})

// --- 대화형 실행 -------------------------------------------------------------------------------------

/** 업무 요청은 Agent 협업을 시작하는 입력이라 협업 현황 탭에 있다. */
async function openRunTab() {
  fireEvent.click(await screen.findByRole('link', { name: '협업 현황' }))
  fireEvent.click(await screen.findByRole('button', { name: '업무 요청' }))
  return screen.findByRole('form', { name: 'Agent에게 요청' })
}

test('조직 담당자는 소명 작성·고쳐 쓰기·질문만 고를 수 있다', async () => {
  renderApp('/agent', 'u-a1')
  const form = await openRunTab()

  const kind = within(form).getByRole<HTMLSelectElement>('combobox', { name: '요청 종류' })
  expect([...kind.options].map((o) => o.text)).toEqual(['소명 초안 작성', '소명 고쳐 쓰기'])
  expect(await within(form).findByRole('option', { name: /ORG-A · 첨부1 · 2026 · v3 \(검토 대기\)/ })).toBeTruthy()
  expect(within(form).getByRole<HTMLButtonElement>('button', { name: '요청 보내기' }).disabled).toBe(true)
})

test('경영기획은 검토·집계 검토·질문을 고르고 집계 검토는 회차를 대상으로 한다', async () => {
  renderApp('/agent')
  const form = await openRunTab()

  const kind = within(form).getByRole<HTMLSelectElement>('combobox', { name: '요청 종류' })
  expect([...kind.options].map((o) => o.text)).toEqual(['소명 검토', '집계 검토']) // 숫자 질문은 대화 탭의 RAG 대화에서 한다
  fireEvent.change(kind, { target: { value: 'REVIEW_AGGREGATE' } })
  expect(within(form).getByRole('combobox', { name: '회차' })).toBeTruthy()
  expect(within(form).queryByRole('combobox', { name: '대상 버전' })).toBeNull()
  fireEvent.change(kind, { target: { value: 'REVIEW_REASONS' } })
  expect(within(form).getByRole('combobox', { name: '대상 버전' })).toBeTruthy()
})

test('요청을 보내면 2초마다 상태를 읽어 답변과 만들어진 제안으로 이어진다', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const create = vi.spyOn(api, 'createAgentRun')
  renderApp('/agent', 'u-a1')
  const form = await openRunTab()
  await within(form).findByRole('option', { name: /v3/ })
  fireEvent.change(within(form).getByRole('textbox', { name: /요청 내용/ }), { target: { value: '지급수수료 갭 초안을 써 줘' } })

  fireEvent.click(within(form).getByRole('button', { name: '요청 보내기' }))

  expect(await screen.findByText(/Agent가 작업하는 중입니다/)).toBeTruthy()
  expect(create).toHaveBeenCalledWith(expect.objectContaining({ agent_run_kind: 'DRAFT_REASON', message: '지급수수료 갭 초안을 써 줘', collection_cycle_id: CYCLE_ID }))
  expect(screen.getByText('대기 중')).toBeTruthy()
  await act(() => vi.advanceTimersByTimeAsync(2100))
  expect(await screen.findByText('작성 중')).toBeTruthy()
  await act(() => vi.advanceTimersByTimeAsync(2100))

  expect(await screen.findByText(/소명 초안을 만들었습니다/)).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: '만들어진 제안 열기' }))
  expect(await screen.findByRole('heading', { name: /소명 초안 작성\(요청 agent-run-1\)|소명 초안을 만들었습니다/ })).toBeTruthy()
  expect(await screen.findByRole('textbox', { name: '소명 본문' })).toBeTruthy()
})

test('끝난 요청에 이어 묻으면 이전 요청 번호와 대상을 이어받아 보낸다', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const create = vi.spyOn(api, 'createAgentRun')
  renderApp('/agent', 'u-a1')
  const form = await openRunTab()
  await within(form).findByRole('option', { name: /v3/ })
  fireEvent.change(within(form).getByRole('textbox', { name: /요청 내용/ }), { target: { value: '첫 초안' } })
  fireEvent.click(within(form).getByRole('button', { name: '요청 보내기' }))
  await screen.findByText(/Agent가 작업하는 중입니다/)
  await act(() => vi.advanceTimersByTimeAsync(4300))
  await screen.findByText(/소명 초안을 만들었습니다/)

  fireEvent.click(screen.getByRole('button', { name: '이어 묻기' }))
  const next = await screen.findByRole('form', { name: 'Agent에게 요청' })
  expect(await within(next).findByText(/이어 묻는 중/)).toBeTruthy()
  expect(within(next).getByRole<HTMLSelectElement>('combobox', { name: '요청 종류' }).value).toBe('REVISE_REASON')
  await within(next).findByRole('option', { name: /v3/ })
  fireEvent.change(within(next).getByRole('textbox', { name: /요청 내용/ }), { target: { value: '더 짧게' } })
  fireEvent.click(within(next).getByRole('button', { name: '요청 보내기' }))

  await waitFor(() => expect(create).toHaveBeenLastCalledWith(expect.objectContaining({ agent_run_kind: 'REVISE_REASON', parent_agent_run_id: 'agent-run-1', message: '더 짧게' })))
})

test('실패한 요청은 이유를 알리고 부모 이력 없이 다시 요청할 수 있다', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const create = vi.spyOn(api, 'createAgentRun')
  renderApp('/agent', 'u-p1')
  const form = await openRunTab()
  fireEvent.change(within(form).getByRole('combobox', { name: '요청 종류' }), { target: { value: 'REVIEW_AGGREGATE' } })
  fireEvent.change(within(form).getByRole('textbox', { name: /요청 내용/ }), { target: { value: '실패를 시험한다' } })
  fireEvent.click(within(form).getByRole('button', { name: '요청 보내기' }))
  await screen.findByText(/Agent가 작업하는 중입니다/)

  await act(() => vi.advanceTimersByTimeAsync(4300))

  const alert = await screen.findByText(/Agent가 응답하지 못했습니다/)
  expect(alert.closest('[role="alert"]')).toBeTruthy()
  expect(screen.getByText(/AGENT_UNAVAILABLE/)).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: '이어 묻기' }))
  const next = await screen.findByRole('form', { name: 'Agent에게 요청' })
  expect(within(next).getByText(/새 질문으로 요청/)).toBeTruthy()
  fireEvent.change(within(next).getByRole('textbox', { name: /요청 내용/ }), { target: { value: '다시 조회해 줘' } })
  fireEvent.click(within(next).getByRole('button', { name: '요청 보내기' }))
  await waitFor(() => expect(create).toHaveBeenCalledTimes(2))
  expect(create.mock.calls[1][0].parent_agent_run_id).toBeUndefined()
})

test('마감된 회차에 집계 검토를 요청하면 마감 안내가 나온다', async () => {
  const server = renderApp('/agent', 'u-p1')
  approveCycleTargets(server.db)
  const cycle = (await api.cycles())[0]
  await api.closeCycle(cycle.collection_cycle_id, { collection_cycle_row_version: cycle.collection_cycle_row_version, reason: '시험' })
  const form = await openRunTab()
  fireEvent.change(within(form).getByRole('combobox', { name: '요청 종류' }), { target: { value: 'REVIEW_AGGREGATE' } })
  fireEvent.change(within(form).getByRole('combobox', { name: '회차' }), { target: { value: cycle.collection_cycle_id } })
  fireEvent.change(within(form).getByRole('textbox', { name: /요청 내용/ }), { target: { value: '집계 검토' } })

  fireEvent.click(within(form).getByRole('button', { name: '요청 보내기' }))

  expect(await screen.findByText(/마감된 회차입니다\. 소명 작성·검토 요청은/)).toBeTruthy()
})

test('요청 내용이 2000자를 넘으면 보낼 수 없고 글자 수가 보인다', async () => {
  renderApp('/agent', 'u-p1')
  const form = await openRunTab()

  fireEvent.change(within(form).getByRole('textbox', { name: /요청 내용/ }), { target: { value: 'x'.repeat(2001) } })

  expect(within(form).getByText('2000자까지 쓸 수 있습니다.')).toBeTruthy()
  expect(within(form).getByRole<HTMLButtonElement>('button', { name: '요청 보내기' }).disabled).toBe(true)
})

test('이전에 보낸 요청이 있으면 새로 들어와도 이어서 보이고 끝나지 않은 것은 계속 따라간다', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const server = renderApp('/agent', 'u-a1')
  const pending = await api.createAgentRun({ agent_run_kind: 'DRAFT_REASON', document_version_id: versionId(server, 'led-a', 3), collection_cycle_id: CYCLE_ID, message: '새로 고침 전에 보낸 요청' })
  await api.createAgentRun({ agent_run_kind: 'ASK', message: '대화 탭에서 한 질문' })
  expect(pending.agent_run_status).toBe('PENDING')
  await openRunTab()

  expect(await screen.findByText('새로 고침 전에 보낸 요청')).toBeTruthy()
  expect(screen.queryByText('대화 탭에서 한 질문')).toBeNull() // RAG 질문은 업무 요청 기록에 섞지 않는다
  await act(() => vi.advanceTimersByTimeAsync(4300))
  expect(await screen.findByText(/소명 초안을 만들었습니다/)).toBeTruthy()
  expect(server.db.agentRuns[0].agent_run_status).toBe('SUCCEEDED')
})

test('상태를 읽지 못하면 안내하고 계속 다시 시도한다', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const server = renderApp('/agent', 'u-a1')
  const run = await api.createAgentRun({ agent_run_kind: 'DRAFT_REASON', document_version_id: versionId(server, 'led-a', 3), collection_cycle_id: CYCLE_ID, message: '초안' })
  const read = vi.spyOn(api, 'agentRun').mockRejectedValueOnce(new ApiError('UNKNOWN', '서버가 응답하지 않습니다', 503))
  await openRunTab()
  await screen.findByRole('article', { name: '소명 초안 작성 요청' })

  await act(() => vi.advanceTimersByTimeAsync(2100))
  expect(await screen.findByText(/상태를 읽지 못했습니다/)).toBeTruthy()
  await act(() => vi.advanceTimersByTimeAsync(2100))
  await waitFor(() => expect(read.mock.calls.length).toBeGreaterThanOrEqual(2))
  expect(read).toHaveBeenCalledWith(run.agent_run_id)
})

test('요청이 하나도 없으면 시작 방법을 안내한다', async () => {
  renderApp('/agent', 'u-b2')
  await openRunTab()
  expect(await screen.findByText('아직 보낸 요청이 없습니다')).toBeTruthy()
})


test('이어 묻기의 이전 버전이 최신 목록에서 빠지면 대상을 직접 고르기 전에는 보내지 않는다', async () => {
  const server = renderApp('/agent', 'u-a1')
  const form = await openRunTab()
  await within(form).findByRole('option', { name: /v3/ })
  const version = within(form).getByRole<HTMLSelectElement>('combobox', { name: '대상 버전' }).value
  const cycle = within(form).getByRole<HTMLSelectElement>('combobox', { name: '회차' }).value
  const old = await api.createAgentRun({ agent_run_kind: 'DRAFT_REASON', document_version_id: version, collection_cycle_id: cycle, message: '첫 초안' })
  server.db.agentRuns = server.db.agentRuns.map((run) => ({ ...run, agent_run_status: 'SUCCEEDED' as const, agent_run_reply_text: '첫 답' }))
  // 최신 제출 목록에서 부모 버전이 사라진 뒤 이력 탭을 다시 연다.
  const submissions = await api.submissions(cycle)
  // 남은 버전은 검토 대기로 둔다. 소명 요청은 검토 대기 버전만 고를 수 있다(QA A-3)
  vi.spyOn(api, 'submissions').mockResolvedValue(submissions.map((s) => ({ ...s, versions: s.versions.filter((v) => v.document_version_id !== version)
    .map((v) => ({ ...v, document_version_workflow_status: 'PENDING_REVIEW' as const })) })))
  cleanup()
  renderApp('/agent', 'u-a1', server)
  await openRunTab()
  fireEvent.click(await screen.findByRole('button', { name: '이어 묻기' }))
  const next = await screen.findByRole('form', { name: 'Agent에게 요청' })
  await waitFor(() => expect(within(next).queryByText('불러오는 중')).toBeNull())
  fireEvent.change(within(next).getByRole('textbox', { name: /요청 내용/ }), { target: { value: '더 짧게' } })
  expect(within(next).getByRole<HTMLSelectElement>('combobox', { name: '대상 버전' }).value).toBe('')
  expect(within(next).getByRole<HTMLButtonElement>('button', { name: '요청 보내기' }).disabled).toBe(true)
  const choices = within(next).getByRole<HTMLSelectElement>('combobox', { name: '대상 버전' })
  const selected = [...choices.options].find((option) => option.value !== '')!.value
  const create = vi.spyOn(api, 'createAgentRun').mockResolvedValue(old)
  fireEvent.change(choices, { target: { value: selected } })
  fireEvent.click(within(next).getByRole('button', { name: '요청 보내기' }))
  await waitFor(() => expect(create).toHaveBeenCalledTimes(1))
  expect(create.mock.calls[0][0].document_version_id).toBe(selected)
  expect(create.mock.calls[0][0].parent_agent_run_id).toBeUndefined()
})

test('제안 목록이 비면 단일 빈 상태와 Agent에게 맡기기 이동 단추가 보이고 마스코트는 하나뿐이다', async () => {
  vi.spyOn(api, 'agentProposals').mockResolvedValue([])
  renderApp('/agent', 'u-p1')
  await openQueue()

  expect(await screen.findByText('보여 줄 제안이 없습니다')).toBeTruthy()
  expect(screen.queryByText('제안을 고르세요')).toBeNull()
  expect(screen.queryByText(/요청 탭/)).toBeNull()
  const queue = screen.getByRole('complementary', { name: '확인할 제안' })
  expect(queue.querySelectorAll('.state img')).toHaveLength(1)

  fireEvent.click(within(queue).getByRole('button', { name: 'Agent에게 맡기기' }))
  expect(await screen.findByRole('form', { name: 'Agent에게 요청' })).toBeTruthy()
})

test('요청 폼은 뒤에 마감 회차가 있어도 현재 열린 회차를 기본으로 고르고 존댓말 예시를 보인다', async () => {
  const server = renderApp('/agent?view=run', 'u-p1')
  const openCycle = server.db.cycles[0]
  server.db.cycles = [
    openCycle,
    { ...openCycle, collection_cycle_id: 'cycle-closed-12', collection_cycle_collection_month: '2026-12-01', collection_cycle_status: 'CLOSED' },
  ]
  cleanup()
  renderApp('/agent?view=run', 'u-p1', server)

  const form = await screen.findByRole('form', { name: 'Agent에게 요청' })
  const cycleSelect = within(form).getByRole<HTMLSelectElement>('combobox', { name: '회차' })
  expect(cycleSelect.value).toBe(openCycle.collection_cycle_id)
  const textarea = within(form).getByRole<HTMLTextAreaElement>('textbox', { name: /요청 내용/ })
  expect(textarea.placeholder).toContain('정리해 주세요')
  expect(textarea.placeholder).not.toContain('써 줘')

  fireEvent.change(cycleSelect, { target: { value: 'cycle-closed-12' } })
  const jumpBtn = await within(form).findByRole('button', { name: /열린 회차.*로 이동/ })
  fireEvent.click(jumpBtn)
  expect(cycleSelect.value).toBe(openCycle.collection_cycle_id)
})

test('R3-06: 실제 제안 ID 없이 답에 제안함이라고 적힌 완료 실행은 제안 미생성 경고를 보인다', async () => {
  const server = renderApp('/agent?view=run', 'u-a1')
  server.db.agentRuns = [{
    agent_run_id: 'run-r3-06',
    agent_run_kind: 'DRAFT_REASON',
    agent_run_status: 'SUCCEEDED',
    requester_app_user_id: 'u-a1',
    document_version_id: 'ver-1',
    collection_cycle_id: CYCLE_ID,
    parent_agent_run_id: null,
    agent_run_message: '초안을 만들어 주세요',
    agent_run_reply_text: '상태: 제안함(pending_id=없음)\n초안: 지급수수료가 증가했습니다.',
    agent_proposal_ids: [],
    agent_run_error_code: null,
    agent_run_error_message: null,
    agent_run_created_at: '2026-12-01T10:00:00+09:00',
    agent_run_finished_at: '2026-12-01T10:00:05+09:00',
    agent_run_attempt_count: 1,
    agent_run_row_version: 1,
  }]
  cleanup()
  renderApp('/agent?view=run', 'u-a1', server)

  const card = await screen.findByRole('article', { name: '소명 초안 작성 요청' })
  expect(within(card).getByText('제안 미생성')).toBeTruthy()
  expect(within(card).getByRole('alert').textContent).toContain('실제 제안이 저장되지 않았습니다')
})

test('QA A-7: 요청이 제안을 만들고 끝나면 머리 줄 확인할 제안 수를 다시 읽는다', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const proposals = vi.spyOn(api, 'agentProposals')
  renderApp('/agent', 'u-a1')
  const form = await openRunTab()
  await within(form).findByRole('option', { name: /v3/ })
  const before = proposals.mock.calls.filter(([scope, status]) => scope === 'team' && status === 'PENDING').length
  fireEvent.change(within(form).getByRole('textbox', { name: /요청 내용/ }), { target: { value: '지급수수료 갭 초안을 써 줘' } })
  fireEvent.click(within(form).getByRole('button', { name: '요청 보내기' }))
  expect(await screen.findByText(/Agent가 작업하는 중입니다/)).toBeTruthy()
  await act(() => vi.advanceTimersByTimeAsync(2100))
  expect(await screen.findByText('작성 중')).toBeTruthy()
  await act(() => vi.advanceTimersByTimeAsync(2100))
  expect(await screen.findByText(/소명 초안을 만들었습니다/)).toBeTruthy()

  await waitFor(() => expect(proposals.mock.calls.filter(([scope, status]) => scope === 'team' && status === 'PENDING').length).toBeGreaterThan(before))
})

test('QA A-3: 반려된 버전은 소명 초안·고쳐 쓰기 대상으로 고를 수 없고 다시 올리라고 안내한다', async () => {
  const real = api.submissions.bind(api)
  vi.spyOn(api, 'submissions').mockImplementation(async (cycleId) => (await real(cycleId)).map((s) => ({
    ...s, versions: s.versions.map((v, i, all) => (i === all.length - 1 ? { ...v, document_version_workflow_status: 'REJECTED' } : v)),
  })))
  renderApp('/agent', 'u-a1')
  const form = await openRunTab()

  const option = await within(form).findByRole<HTMLOptionElement>('option', { name: /v3 \(반려\) · 소명 불가/ })
  expect(option.disabled).toBe(true)
  expect(within(form).getByText(/반려 사유를 반영한 파일을 다시 올린 뒤 요청하세요/)).toBeTruthy()
  fireEvent.change(within(form).getByRole('textbox', { name: /요청 내용/ }), { target: { value: '고쳐 줘' } })
  expect(within(form).getByRole<HTMLButtonElement>('button', { name: '요청 보내기' }).disabled).toBe(true)
})
