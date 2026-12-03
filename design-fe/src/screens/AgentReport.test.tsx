import { act, cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { api } from '../api/endpoints'
import { installMockServer } from '../api/mock/server'
import { MOCK_USER_KEY } from '../api/mock/shared'
import { citedReason } from '../api/mock/agent'
import { CYCLE_ID } from '../api/mock/seed'
import { renderApp } from '../test/app'
import { monthlyCausesOctober } from '../test/monthlyCauses'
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
/** 리포트 초안은 대화상자에서 만든다. 새 초안 단추를 눌러 폼을 연다 */
const openComposer = async () => {
  fireEvent.click(await screen.findByRole('button', { name: '새 초안' }))
  return screen.findByRole('form', { name: '리포트 초안 만들기' })
}

test('경영기획에게만 리포트 탭이 보인다', async () => {
  renderApp('/agent', 'u-p1')
  expect(await screen.findByRole('link', { name: '리포트' })).toBeTruthy()
  cleanup()

  renderApp('/agent', 'u-a1')
  await screen.findByRole('link', { name: '협업 현황' })
  expect(screen.queryByRole('link', { name: '리포트' })).toBeNull()
})

test('조직 담당자가 ?view=report로 들어와도 리포트 화면은 열리지 않는다', async () => {
  renderApp('/agent?view=report', 'u-a1')
  expect(await screen.findByRole('button', { name: /^확인할 제안/ })).toBeTruthy()
  expect(screen.queryByRole('form', { name: '리포트 초안 만들기' })).toBeNull()
})

test('월간 실적 요약은 요청문 틀에 값을 넣은 질문 실행을 만들고 완료되면 미리보기를 보인다', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const create = vi.spyOn(api, 'createAgentRun')
  renderApp('/agent?view=report')
  const form = await openComposer()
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
  const form = await openComposer()

  fireEvent.change(within(form).getByRole('combobox', { name: '리포트 종류' }), { target: { value: 'ANNUAL' } })
  expect(within(form).queryByRole('combobox', { name: '대상 회차' })).toBeNull()
  fireEvent.click(makeButton(form))

  await waitFor(() => expect(create).toHaveBeenCalledWith({ agent_run_kind: 'ASK', message: buildReportMessage('ANNUAL', '2026년'), collection_cycle_id: CYCLE_ID }))
})

test('PDF 저장은 원장 자료까지 표시한 동일한 문서를 인쇄 창에서 연다', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const print = vi.spyOn(window, 'print').mockImplementation(() => undefined)
  vi.spyOn(api, 'consolidated').mockResolvedValue({ used_versions: [], intercompany_elimination_applied: false, values: [
    { period_month: '2026-10-01', account_key: '영업이익', value_type: 'PLAN', consolidated_amount: '1000.5', separate_amount: null, subsidiary_amount: null },
    { period_month: '2026-10-01', account_key: '영업이익', value_type: 'ACTUAL', consolidated_amount: '920.2', separate_amount: null, subsidiary_amount: null },
    { period_month: '2026-11-01', account_key: '영업이익', value_type: 'PLAN', consolidated_amount: '1100', separate_amount: null, subsidiary_amount: null },
    { period_month: '2026-11-01', account_key: '영업이익', value_type: 'ACTUAL', consolidated_amount: '40600', separate_amount: null, subsidiary_amount: null },
    { period_month: '2026-12-01', account_key: '영업이익', value_type: 'ESTIMATE', consolidated_amount: '900', separate_amount: null, subsidiary_amount: null },
  ] })
  vi.spyOn(api, 'monthlyCauses').mockResolvedValue({ ...monthlyCausesOctober, year_month: '2026-11', operating_profit: { base_amount: 1100, curr_amount: 1050, profit_impact: -50 } })
  renderApp('/agent?view=report')
  fireEvent.click(makeButton(await openComposer()))
  await screen.findByText(/Agent가 작성하는 중입니다/)
  await finish()

  const table = await screen.findByRole('table', { name: /월별 영업이익 계획과 실적/ })
  expect(within(table).getByText('1,000.5')).toBeTruthy()
  expect(within(table).getByText('△80.3')).toBeTruthy()
  const target = within(within(table).getByRole('row', { name: /2026년 11월/ }))
  expect(target.getByText('1,050')).toBeTruthy()
  expect(target.getByText('△50')).toBeTruthy()
  expect(within(table).queryByText('40,600')).toBeNull()
  expect(within(table).queryByText('2026년 12월')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'PDF 저장' }))

  await waitFor(() => expect(print).toHaveBeenCalledTimes(1))
  expect(document.title).toBe('CellSure 월간 실적 요약 · 2026-11')
  fireEvent(window, new Event('afterprint'))
  expect(document.title).toBe('Agent · CellSure')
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
  const form = await openComposer()
  fireEvent.click(makeButton(form))
  await screen.findByText(/Agent가 작성하는 중입니다/)
  await finish()

  expect(await screen.findByText(/Agent가 응답하지 못했습니다/)).toBeTruthy()
  expect(form.isConnected).toBe(false) // 보낸 뒤 대화상자는 닫히고, 새 초안으로 다시 만들 수 있다
  expect(makeButton(await openComposer())).toHaveProperty('disabled', false)
})

test('요청을 보내지 못하면 이유를 알린다', async () => {
  vi.spyOn(api, 'createAgentRun').mockRejectedValueOnce(new Error('서버가 응답하지 않습니다.'))
  renderApp('/agent?view=report')
  fireEvent.click(makeButton(await openComposer()))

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

  const form = await openComposer()
  const targetSelect = within(form).getByRole<HTMLSelectElement>('combobox', { name: '대상 회차' })
  expect(targetSelect.value).toBe(openCycle.collection_cycle_id)
})

test('연간 리포트는 차년도 계획 조회값을 차트 클릭 없이 월별 표에 표시한다', async () => {
  const server = installMockServer()
  localStorage.setItem(MOCK_USER_KEY, 'u-p1')
  const run = await api.createAgentRun({ agent_run_kind: 'ASK', message: buildReportMessage('ANNUAL', '2026년'), collection_cycle_id: CYCLE_ID })
  for (let step = 0; step < 2; step += 1) await api.agentRun(run.agent_run_id)
  const monthly = '2027-01'
  const annual = vi.spyOn(api, 'annualInsights').mockResolvedValue({
    start_month: '2026-01', end_month: '2026-12', plan_year: 2027,
    accounts: [{
      org_id: 'organization-a', org_name: '조직 A', account_code: 'cost-a', account_name: '원재료비',
      history: [{ month: '2026-12', plan: '120', actual: '140.3' }],
      submitted: [{ month: monthly, amount: '100.2' }], submitted_versions: [{ id: 'version-a', status: 'PENDING_REVIEW' }],
      baseline: { model_type: 'seasonal', is_synthetic_data: false, synthetic_notice: '', months: [{ year_month: monthly, baseline: '120.5', lo80: '110', hi80: '132' }] },
      baseline_status: 'READY',
    }],
    analysis: { recurring_causes: [], advice_items: [], citations: [], next_year_calendar: { summary_note: '' } },
  })
  renderApp('/agent?view=report', 'u-p1', server)

  const doc = await screen.findByRole('article', { name: '리포트 미리보기' })
  const table = await within(doc).findByRole('table', { name: /2027년 제출 계획/ })
  expect(annual).toHaveBeenCalledWith(CYCLE_ID)
  expect(within(doc).getByRole('img', { name: /조직 A 원재료비 월별 추세/ })).toBeTruthy()
  expect(within(doc).queryByRole('button', { name: /2027년 1월 제출 계획/ })).toBeNull()
  expect(within(table).getByText('△20.3')).toBeTruthy()
  expect(within(table).getByText('하회')).toBeTruthy()
  expect(within(doc).getByText(/검토 중인 제출본이 포함/)).toBeTruthy()
})

test('리포트 본문의 마크다운은 굵게·표로 그리고 기호를 그대로 보이지 않는다', async () => {
  const server = installMockServer()
  localStorage.setItem(MOCK_USER_KEY, 'u-p1')
  const report = await api.createAgentRun({ agent_run_kind: 'ASK', message: buildReportMessage('MONTHLY', '2026-11'), collection_cycle_id: CYCLE_ID })
  server.db.agentRuns = server.db.agentRuns.map((run) => run.agent_run_id === report.agent_run_id
    ? { ...run, agent_run_status: 'SUCCEEDED' as const, agent_run_reply_text: '**한 줄 요약**: 지급수수료가 계획보다 높습니다.\n\n| 계정 | 실적 |\n|---|---:|\n| 지급수수료 | 1,200 |' }
    : run)
  renderApp('/agent?view=report', 'u-p1', server)

  const preview = await screen.findByRole('article', { name: '리포트 미리보기' })
  expect(preview.textContent).not.toContain('**')
  expect(within(preview).getByText('한 줄 요약').tagName).toBe('STRONG')
  expect(within(within(preview).getByRole('table', { name: '' })).getByRole('cell', { name: '1,200' })).toBeTruthy()
})

test('리포트 출처는 업로드한 실제 파일명을 한 번만 보이고 근거 ID 글자는 숨긴다', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const server = renderApp('/agent?view=report')
  const reason = citedReason(server.db, CYCLE_ID)!
  const version = server.db.versions.find((v) => v.document_version_id === reason.document_version_id)!
  const fileName = server.db.files.find((f) => f.file_asset_id === version.file_asset_id)!.file_asset_original_name
  fireEvent.click(makeButton(await openComposer()))
  await screen.findByText(/Agent가 작성하는 중입니다/)
  await finish()

  const sources = await screen.findByRole('region', { name: '답변 출처' })
  expect(await within(sources).findAllByText(fileName)).toHaveLength(1)
  expect(sources.textContent).not.toContain('근거 ID')
  expect(within(sources).getByText('원장 출처 외 3건')).toBeTruthy()
})

test('문서 목차의 출처를 누르면 출처 구역으로 이동해 포커스와 강조를 준다', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  renderApp('/agent?view=report')
  fireEvent.click(makeButton(await openComposer()))
  await screen.findByText(/Agent가 작성하는 중입니다/)
  await finish()
  const sources = await screen.findByRole('region', { name: '답변 출처' })

  fireEvent.click(within(screen.getByRole('navigation', { name: '현재 문서 목차' })).getByRole('button', { name: '출처' }))

  expect(document.activeElement).toBe(sources)
  expect(sources.getAttribute('data-jumped')).toBe('true')
  await act(() => vi.advanceTimersByTimeAsync(2000))
  expect(sources.hasAttribute('data-jumped')).toBe(false)
})
