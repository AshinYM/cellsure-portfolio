import { act, cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { api } from '../api/endpoints'
import { citedReason } from '../api/mock/agent'
import { CYCLE_ID } from '../api/mock/seed'
import { renderApp } from '../test/app'

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

const askBox = () => screen.findByRole<HTMLTextAreaElement>('textbox', { name: /질문/ })

test('분석 대화 탭은 ?view=chat 주소로 열리고 숫자 출처 안내가 한 줄 보인다', async () => {
  renderApp('/agent?view=chat', 'u-p1')

  expect(await screen.findByRole('link', { name: '대화', current: 'page' })).toBeTruthy()
  expect(await screen.findByText(/답에 쓰인 숫자는 DB 조회 결과이며, 확정은 사람이 합니다/)).toBeTruthy()
  expect(await screen.findByText('아직 한 질문이 없습니다')).toBeTruthy()
})

test('대화 탭은 RAG 질문만 받고 업무 요청과 확인할 제안은 협업 현황에서 연다', async () => {
  renderApp('/agent?view=chat', 'u-p1')
  await askBox()
  expect(screen.queryByRole('button', { name: '업무 요청' })).toBeNull()
  expect(screen.queryByRole('form', { name: 'Agent에게 요청' })).toBeNull()

  fireEvent.click(screen.getByRole('button', { name: /^확인할 제안/ }))
  expect(await screen.findByRole('link', { name: '협업 현황', current: 'page' })).toBeTruthy()
  expect(await screen.findByRole('complementary', { name: '확인할 제안' })).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: '업무 요청' }))
  expect(await screen.findByRole('form', { name: 'Agent에게 요청' })).toBeTruthy()
})

test('탭 링크로 분석 대화에 들어갈 수 있다', async () => {
  renderApp('/agent', 'u-a1')
  fireEvent.click(await screen.findByRole('link', { name: '대화' }))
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

test('이어 묻는 질문은 바로 앞 질문의 실행 번호를 parent_agent_run_id로 보낸다', async () => {
  const create = vi.spyOn(api, 'createAgentRun')
  renderApp('/agent?view=chat', 'u-p1')
  fireEvent.change(await askBox(), { target: { value: '첫 질문' } })
  fireEvent.click(screen.getByRole('button', { name: '질문 보내기' }))
  await waitFor(() => expect(create).toHaveBeenCalledTimes(1))
  const first = await create.mock.results[0].value

  fireEvent.change(await askBox(), { target: { value: '이어 묻기' } })
  fireEvent.click(screen.getByRole('button', { name: '질문 보내기' }))

  await waitFor(() => expect(create).toHaveBeenCalledTimes(2))
  expect(create.mock.calls[0][0]).not.toHaveProperty('parent_agent_run_id')
  expect(create.mock.calls[1][0]).toEqual({ agent_run_kind: 'ASK', message: '이어 묻기', parent_agent_run_id: first.agent_run_id })
})

test('이전 질문이 보이는 상태로 들어오면 가장 최근 질문에 이어 묻는다', async () => {
  renderApp('/agent?view=chat', 'u-p1')
  const previous = await api.createAgentRun({ agent_run_kind: 'ASK', message: '어제 한 질문' })
  const create = vi.spyOn(api, 'createAgentRun')
  expect(await screen.findByText('어제 한 질문')).toBeTruthy()

  fireEvent.change(await askBox(), { target: { value: '오늘 이어 묻기' } })
  fireEvent.click(screen.getByRole('button', { name: '질문 보내기' }))

  await waitFor(() => expect(create).toHaveBeenCalledWith({ agent_run_kind: 'ASK', message: '오늘 이어 묻기', parent_agent_run_id: previous.agent_run_id }))
})

test('답에 각주가 있으면 본문 아래 출처 목록으로 나누어 보인다', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  renderApp('/agent?view=chat', 'u-p1')
  fireEvent.change(await askBox(), { target: { value: '출처를 붙여 답해 줘' } })
  fireEvent.click(screen.getByRole('button', { name: '질문 보내기' }))
  await screen.findByText(/답을 만드는 중/)

  await act(() => vi.advanceTimersByTimeAsync(4300))

  const sources = await screen.findByRole('region', { name: '출처' })
  expect(within(sources).getAllByRole('listitem')).toHaveLength(4)
  expect(within(sources).getAllByText(/ORG-A · 2026-04 · 지급수수료/).length).toBeGreaterThan(0)
  expect(within(sources).getByText('REF-02')).toBeTruthy()
  expect(within(sources).getByText('DATA-01')).toBeTruthy()
  expect(within(sources).getByText('원장 출처 외 3건')).toBeTruthy()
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

test('내 이전 질문은 대화 순서대로 보이고 다른 종류의 요청은 빠진다', async () => {
  renderApp('/agent?view=chat', 'u-p1')
  const first = await api.createAgentRun({ agent_run_kind: 'ASK', message: '첫 질문' })
  await api.createAgentRun({ agent_run_kind: 'REVIEW_AGGREGATE', message: '집계 검토 요청', collection_cycle_id: (await api.cycles())[0].collection_cycle_id })
  await api.createAgentRun({ agent_run_kind: 'ASK', message: '둘째 질문', parent_agent_run_id: first.agent_run_id })
  cleanup()
  renderApp('/agent?view=chat', 'u-p1')

  const turns = await screen.findAllByRole('article')
  expect(turns.map((turn) => within(turn).getByText(/질문$/).textContent)).toEqual(['첫 질문', '둘째 질문'])
  expect(screen.queryByText('집계 검토 요청')).toBeNull()
})

test('다시 들어오면 가장 최근 대화만 이어진 순서로 보인다', async () => {
  renderApp('/agent?view=chat', 'u-p1')
  await api.createAgentRun({ agent_run_kind: 'ASK', message: '지난 대화 질문' })
  const start = await api.createAgentRun({ agent_run_kind: 'ASK', message: '최근 대화 첫 질문' })
  await api.createAgentRun({ agent_run_kind: 'ASK', message: '최근 대화 이어 묻기', parent_agent_run_id: start.agent_run_id })
  cleanup()
  renderApp('/agent?view=chat', 'u-p1')

  const turns = await screen.findAllByRole('article')
  expect(turns.map((turn) => within(turn).getByText(/(질문|묻기)$/).textContent)).toEqual(['최근 대화 첫 질문', '최근 대화 이어 묻기'])
  expect(screen.queryByText('지난 대화 질문')).toBeNull()
})

test('새 대화를 누르면 새로고침해도 이전 대화가 다시 보이지 않고 첫 질문은 이어 묻지 않는다', async () => {
  renderApp('/agent?view=chat', 'u-p1')
  await api.createAgentRun({ agent_run_kind: 'ASK', message: '어제 한 질문' })
  cleanup()
  renderApp('/agent?view=chat', 'u-p1')
  expect(await screen.findByText('어제 한 질문')).toBeTruthy()

  fireEvent.click(screen.getByRole('button', { name: '새 대화' }))
  cleanup()
  renderApp('/agent?view=chat', 'u-p1')

  expect(await screen.findByText('아직 한 질문이 없습니다')).toBeTruthy()
  expect(screen.queryByText('어제 한 질문')).toBeNull()
  const create = vi.spyOn(api, 'createAgentRun')
  fireEvent.change(await askBox(), { target: { value: '새 대화 첫 질문' } })
  fireEvent.click(screen.getByRole('button', { name: '질문 보내기' }))
  await waitFor(() => expect(create).toHaveBeenCalledWith({ agent_run_kind: 'ASK', message: '새 대화 첫 질문' }))
})

test('새 대화는 사용자마다 따로 기억한다', async () => {
  renderApp('/agent?view=chat', 'u-p1')
  await api.createAgentRun({ agent_run_kind: 'ASK', message: '경영기획 질문' })
  cleanup()
  renderApp('/agent?view=chat', 'u-p1')
  await screen.findByText('경영기획 질문')
  fireEvent.click(screen.getByRole('button', { name: '새 대화' }))
  cleanup()

  renderApp('/agent?view=chat', 'u-a1')
  await api.createAgentRun({ agent_run_kind: 'ASK', message: '조직 담당자 질문' })
  cleanup()
  renderApp('/agent?view=chat', 'u-a1')
  expect(await screen.findByText('조직 담당자 질문')).toBeTruthy()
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

test('Agent 화면의 조회 근거 패널은 늘 열려 있고 출처 칩을 누르면 그 출처를 보인다', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  renderApp('/agent?view=chat', 'u-p1')
  const panel = await screen.findByRole('complementary', { name: '출처 근거 미리보기' })
  expect(within(panel).getByText(/답의 출처를 누르면/)).toBeTruthy()
  expect(within(panel).queryByRole('button', { name: '근거 닫기' })).toBeNull()

  fireEvent.change(await askBox(), { target: { value: '출처를 붙여 답해 줘' } })
  fireEvent.click(screen.getByRole('button', { name: '질문 보내기' }))
  await screen.findByText(/답을 만드는 중/)
  await act(() => vi.advanceTimersByTimeAsync(4300))
  fireEvent.click(await screen.findByRole('button', { name: '출처 REF-01 근거 보기' }))

  const drawer = screen.getByRole('complementary', { name: '출처 근거 미리보기' })
  expect(within(drawer).getByText(/출처 \[REF-01\]/)).toBeTruthy()
  expect(within(drawer).getAllByText(/ORG-A · 2026-04 · 지급수수료/).length).toBeGreaterThan(0)
})

test('입력 칸에서 Enter를 누르면 보내고 Shift+Enter는 보내지 않는다', async () => {
  const create = vi.spyOn(api, 'createAgentRun')
  renderApp('/agent?view=chat', 'u-p1')
  const box = await askBox()
  fireEvent.change(box, { target: { value: '엔터로 보내기' } })
  fireEvent.keyDown(box, { key: 'Enter', shiftKey: true })
  expect(create).not.toHaveBeenCalled()

  fireEvent.keyDown(box, { key: 'Enter' })
  await waitFor(() => expect(create).toHaveBeenCalledWith({ agent_run_kind: 'ASK', message: '엔터로 보내기' }))
})

test('인사이트 분석 대화에서는 출처를 누를 때 근거를 열고 닫을 수 있다', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  renderApp('/insights?view=qna', 'u-p1')
  expect(screen.queryByRole('complementary', { name: '출처 근거 미리보기' })).toBeNull()
  fireEvent.change(await askBox(), { target: { value: '출처를 붙여 답해 줘' } })
  fireEvent.click(screen.getByRole('button', { name: '질문 보내기' }))
  await screen.findByText(/답을 만드는 중/)
  await act(() => vi.advanceTimersByTimeAsync(4300))
  fireEvent.click(await screen.findByRole('button', { name: '출처 REF-01 근거 보기' }))

  const drawer = await screen.findByRole('complementary', { name: '출처 근거 미리보기' })
  fireEvent.click(within(drawer).getByRole('button', { name: '근거 닫기' }))
  expect(screen.queryByRole('complementary', { name: '출처 근거 미리보기' })).toBeNull()
})

test('대화가 비어 있을 때 추천 질문 칩을 누르면 질문 입력 칸에 채워진다', async () => {
  renderApp('/agent?view=chat', 'u-p1')

  const chip = await screen.findByRole('button', { name: /계획 대비 갭이 가장 큰 계정/ })
  fireEvent.click(chip)

  expect((await askBox()).value).toContain('계획 대비 갭이 가장 큰 계정')
})

test('인사이트 기존 QnA 주소에서도 같은 분석 대화 이름과 Agent 링크를 보인다', async () => {
  renderApp('/insights?view=qna', 'u-p1')

  const menu = await screen.findByRole('navigation', { name: '인사이트 메뉴' })
  expect(within(menu).getByRole('link', { name: '분석 대화', current: 'page' })).toBeTruthy()
  expect((await screen.findByRole('link', { name: /Agent 분석 대화로 열기/ })).getAttribute('href')).toBe('/agent?view=chat')
})

test('인사이트는 질문을 시간순으로 보여 주고 새 대화는 앞 질문을 이어받지 않는다', async () => {
  const create = vi.spyOn(api, 'createAgentRun')
  renderApp('/insights?view=qna', 'u-p1')
  fireEvent.click(await screen.findByRole('button', { name: '계획 대비 차이' }))
  const first = (await askBox()).value
  expect(first).toContain('계획 대비 갭')
  fireEvent.click(screen.getByRole('button', { name: '질문 보내기' }))
  await screen.findByText(first)

  fireEvent.change(await askBox(), { target: { value: '이어 묻는 질문' } })
  fireEvent.click(screen.getByRole('button', { name: '질문 보내기' }))
  await screen.findByText('이어 묻는 질문')
  const [initial, followUp] = screen.getAllByRole('article', { name: '질문과 답' })
  expect(within(initial).getByText(first)).toBeTruthy()
  expect(within(followUp).getByText('이어 묻는 질문')).toBeTruthy()

  fireEvent.click(screen.getByRole('button', { name: '새 대화' }))
  expect(screen.queryByRole('article', { name: '질문과 답' })).toBeNull()
  fireEvent.change(await askBox(), { target: { value: '별개의 질문' } })
  fireEvent.click(screen.getByRole('button', { name: '질문 보내기' }))
  await waitFor(() => expect(create).toHaveBeenLastCalledWith({ agent_run_kind: 'ASK', message: '별개의 질문' }))
})

test('새 대화를 시작하면 늦게 접수된 이전 질문이 새 입력을 지우지 않는다', async () => {
  let accept!: () => void
  const accepted = new Promise<void>((resolve) => { accept = resolve })
  const create = api.createAgentRun
  vi.spyOn(api, 'createAgentRun').mockImplementationOnce(async (input) => {
    const run = await create(input)
    await accepted
    return run
  })
  renderApp('/insights?view=qna', 'u-p1')
  fireEvent.change(await askBox(), { target: { value: '이전 대화에 보낸 질문' } })
  fireEvent.click(screen.getByRole('button', { name: '질문 보내기' }))
  await screen.findByText('보내는 중')

  fireEvent.click(screen.getByRole('button', { name: '새 대화' }))
  fireEvent.change(await askBox(), { target: { value: '새 대화에서 작성 중' } })
  await act(async () => { accept() })

  await waitFor(() => expect(screen.getByRole<HTMLButtonElement>('button', { name: '질문 보내기' }).disabled).toBe(false))
  expect((await askBox()).value).toBe('새 대화에서 작성 중')
  expect(screen.queryByText('이전 대화에 보낸 질문')).toBeNull()
})

test('미승인본을 표시하고 버전 순번만 있으면 원장 ID로 사용하지 않는다', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const read = api.agentRun
  vi.spyOn(api, 'agentRun').mockImplementation(async (id) => ({
    ...await read(id),
    agent_run_status: 'SUCCEEDED',
    agent_run_reply_text: '조회 결과 [1] [2].\n\n출처\n[1] 미승인본 · version 3\n[2] 승인본 · document_version_id: 72',
  }))
  renderApp('/agent?view=chat', 'u-p1')
  fireEvent.change(await askBox(), { target: { value: '두 버전을 비교해 주세요' } })
  fireEvent.click(screen.getByRole('button', { name: '질문 보내기' }))
  await screen.findByText(/답을 만드는 중/)
  await act(() => vi.advanceTimersByTimeAsync(4300))

  fireEvent.click(await screen.findByRole('button', { name: '출처 1 근거 보기' }))
  const evidence = () => within(screen.getByRole('complementary', { name: '출처 근거 미리보기' }))
  expect(evidence().getByText('검토·제출본 기준')).toBeTruthy()
  expect(evidence().getByRole('link').getAttribute('href')).toBe('/gap-analysis')

  fireEvent.click(screen.getByRole('button', { name: '출처 2 근거 보기' }))
  expect(evidence().getByText('승인본 기준')).toBeTruthy()
  expect(evidence().getByRole('link').getAttribute('href')).toBe('/versions/72/gaps')
})

test('답의 마크다운 굵게는 굵은 글씨로 보이고 출처 표기는 그대로 단추가 된다', async () => {
  const server = renderApp('/agent?view=chat', 'u-p1')
  const run = await api.createAgentRun({ agent_run_kind: 'ASK', message: '굵게 표기 확인' })
  server.db.agentRuns = server.db.agentRuns.map((item) => item.agent_run_id === run.agent_run_id
    ? { ...item, agent_run_status: 'SUCCEEDED' as const, agent_run_reply_text: '지급수수료는 **12억원**입니다 [REF-01].\n\n- **[REF-01]** 2026-11 · ORG-A · 지급수수료' }
    : item)
  cleanup()
  renderApp('/agent?view=chat', 'u-p1', server)

  const amount = await screen.findByText('12억원')
  expect(amount.tagName).toBe('STRONG')
  expect(amount.closest('.agent-chat-text')?.textContent).not.toContain('**')
  expect(screen.getByRole('button', { name: '출처 REF-01 근거 보기' })).toBeTruthy()
})

test('출처의 근거 ID로 업로드한 실제 파일명을 한 번만 보이고, 근거 ID 글자는 숨긴다', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const server = renderApp('/agent?view=chat', 'u-p1')
  const reason = citedReason(server.db, CYCLE_ID)!
  const version = server.db.versions.find((v) => v.document_version_id === reason.document_version_id)!
  const fileName = server.db.files.find((f) => f.file_asset_id === version.file_asset_id)!.file_asset_original_name
  fireEvent.change(await askBox(), { target: { value: '출처를 붙여 답해 줘' } })
  fireEvent.click(screen.getByRole('button', { name: '질문 보내기' }))
  await screen.findByText(/답을 만드는 중/)
  await act(() => vi.advanceTimersByTimeAsync(4300))

  const sources = await screen.findByRole('region', { name: '출처' })
  expect(await within(sources).findAllByText(fileName)).toHaveLength(1)
  expect(sources.textContent).not.toContain('근거 ID')
  fireEvent.click(screen.getByRole('button', { name: '출처 REF-01 근거 보기' }))
  const panel = screen.getByRole('complementary', { name: '출처 근거 미리보기' })
  expect(await within(panel).findByText(fileName)).toBeTruthy()
  expect(panel.textContent).not.toContain('근거 ID')
})
