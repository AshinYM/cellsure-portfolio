import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import { api } from '../api/endpoints'
import { installMockServer } from '../api/mock/server'
import { MOCK_USER_KEY } from '../api/mock/shared'
import { GAP_KIND } from '../domain/codes'
import { renderApp, versionId } from '../test/app'

const location = () => screen.getByTestId('location').textContent
const cellBar = () => screen.getByLabelText('셀 해석').textContent

/** ORG-A가 v3의 검토를 요청해 둔 상태로 만든다. */
async function withReviewRequest() {
  const server = installMockServer()
  const id = versionId(server, 'led-a', 3)
  localStorage.setItem(MOCK_USER_KEY, 'u-a1')
  await api.requestReview(id, { reason_revision_ids: [], document_version_row_version: server.db.versions.find((v) => v.document_version_id === id)!.document_version_row_version })
  return server
}

test('경영기획 홈은 계정별 월별 집계를 먼저 보여 주고 금액 기준월을 바꿀 수 있다', async () => {
  renderApp('/')
  const summary = await screen.findByRole('table', { name: '계정별 전사 추정' })
  expect(location()).toBe('/home')
  expect(within(summary).getByRole('columnheader', { name: '추정' })).toBeTruthy()
  expect(within(summary).queryByRole('columnheader', { name: '실적' })).toBeNull()
  expect(within(summary).getAllByRole('rowheader').at(-1)?.textContent).toBe('미확정 계정')
  const month = screen.getByLabelText('금액 기준월')
  fireEvent.change(month, { target: { value: '2026-04-01' } })
  const account = within(summary).getByRole('rowheader', { name: '외주용역비' }).closest('tr')!
  expect(within(account).getByText('640')).toBeTruthy()
  expect(screen.getAllByRole('table')[0]).toBe(summary)
})

test('기준월 화살표는 제공된 월 사이에서만 이동하며 금액을 바로 갱신한다', async () => {
  renderApp('/home')
  const table = await screen.findByRole('table', { name: '계정별 전사 추정' })
  const month = screen.getByLabelText('금액 기준월') as HTMLSelectElement
  const prev = screen.getByRole('button', { name: '이전 기준월' }) as HTMLButtonElement
  const next = screen.getByRole('button', { name: '다음 기준월' }) as HTMLButtonElement
  expect(next.disabled).toBe(true)

  fireEvent.click(prev)
  expect(month.value).toBe(month.options[month.options.length - 2].value)
  fireEvent.click(next)
  expect(month.value).toBe(month.options[month.options.length - 1].value)
  fireEvent.change(month, { target: { value: month.options[0].value } })
  expect(month.value).toBe(month.options[0].value)
  expect(prev.disabled).toBe(true)
  expect(within(table).getByText('640')).toBeTruthy()
})

test('엑셀을 놓을 때 파일 선택을 확인하고 파일이 없는 드롭은 선행 선택을 유지한다', async () => {
  renderApp('/upload?ledger=led-a', 'u-a1')
  const input = await screen.findByLabelText('회신 파일')
  const target = input.closest('label')!
  const file = new File(['가상'], '회신.xlsx')
  fireEvent.dragOver(target, { dataTransfer: { types: ['Files'] } })
  expect(screen.getByText('놓아서 파일 선택')).toBeTruthy()
  fireEvent.drop(target, { dataTransfer: { files: [file] } })
  expect(screen.getByRole('status', { name: '파일 선택' }).textContent).toContain('회신.xlsx')
  fireEvent.drop(target, { dataTransfer: { files: [] } })
  expect(screen.getByRole('status', { name: '파일 선택' }).textContent).toContain('회신.xlsx')
})

test('업무 홈은 계획과 가장 크게 벌어진 칸을 보이고, 누르면 그 칸이 선택된 검토 화면이 열린다', async () => {
  renderApp('/home')

  const top = await screen.findByRole('region', { name: '계획 대비 큰 차이' })
  const first = within(top).getByRole('link', { name: /지급수수료/ })
  const gap = first.closest('tr')!
  expect(gap.textContent).toMatch(/2026-05.*200.*260.*\+60/)
  expect(gap.querySelector<HTMLElement>('.gap-magnitude')?.style.inlineSize).toBe('100%')

  fireEvent.click(first)
  await screen.findByText(/가운데/)
  expect(cellBar()).toContain('F2')
  expect(cellBar()).toContain('계획 200')
})

test('경영기획 홈은 전사 추정과 계획 대비 갭을 같은 기준월로 바꾼다', async () => {
  renderApp('/home')
  const forecast = await screen.findByRole('table', { name: '계정별 전사 추정' })
  const gaps = await screen.findByRole('table', { name: '계획 대비 큰 차이' })
  expect(within(gaps).getByRole('link', { name: /지급수수료.*2026-05/ })).toBeTruthy()

  fireEvent.change(screen.getByLabelText('금액 기준월'), { target: { value: '2026-04-01' } })

  expect(within(forecast).getByText('640')).toBeTruthy()
  expect(within(gaps).getByRole('link', { name: /외주용역비.*ORG-C.*2026-04/ })).toBeTruthy()
  expect(within(gaps).queryAllByRole('link', { name: /2026-05/ })).toHaveLength(0)

  fireEvent.click(screen.getByRole('link', { name: '전체 갭 분석' }))
  const details = await screen.findByRole('table', { name: '갭 목록' })
  expect((screen.getByLabelText('기준월') as HTMLInputElement).value).toBe('2026-04')
  expect(within(details).queryAllByRole('button', { name: /2026-05/ })).toHaveLength(0)
})

test.each([
  ['미계산', '아직 계산 전'],
  ['일부 계산', '일부 제출본 계산 전'],
  ['계산 완료', '계산 완료 · 기준 초과 갭 0건'],
])('임계 초과 갭이 없을 때 계획 비교 기록으로 %s를 구분한다', async (state, message) => {
  const server = installMockServer()
  const completeVersion = versionId(server, 'led-a', 3)
  const overview = vi.spyOn(api, 'gapAnalysis').mockResolvedValue({ comparisons: [], gaps: [], cells: [], rows: [] })
  const readGaps = api.gaps
  const versions = vi.spyOn(api, 'gaps').mockImplementation(async (id) => {
    const view = await readGaps(id)
    const kind = state === '계산 완료' || (state === '일부 계산' && id === completeVersion) ? GAP_KIND.PLAN : GAP_KIND.ESTIMATE
    return { ...view, gaps: [], comparisons: [{
      gap_comparison_id: `comparison-${id}`,
      cycle_target_id: view.version.cycle_target_id!,
      current_parse_run_id: `run-${id}`,
      baseline_parse_run_id: `baseline-${id}`,
      gap_comparison_comparison_kind: kind,
      gap_comparison_engine_version: 'test',
      gap_comparison_created_at: '2026-05-01T00:00:00Z',
    }] }
  })
  try {
    renderApp('/home', 'u-p1', server)
    expect(await screen.findByText(message)).toBeTruthy()
    expect(screen.queryByText('계산 완료 · 기준 초과 갭 0건') != null).toBe(state === '계산 완료')
  } finally {
    overview.mockRestore()
    versions.mockRestore()
  }
})

test('승인본의 계획·실적·추정은 한 계정에서 비교하고 전사 조정은 별도로 보인다', async () => {
  const aggregates = api.aggregates
  const response = vi.spyOn(api, 'aggregates').mockImplementation(async (id) => ({
    ...await aggregates(id),
    values: [
      { period_month: '2026-05', account_key: '제품매출', value_type: 'PLAN', approved_amount: '100', adjustment_amount: null, total_amount: '100' },
      { period_month: '2026-05', account_key: '제품매출', value_type: 'ACTUAL', approved_amount: '90', adjustment_amount: null, total_amount: '90' },
      { period_month: '2026-05', account_key: '제품매출', value_type: 'ESTIMATE', approved_amount: '110', adjustment_amount: null, total_amount: '110' },
      { period_month: '2026-05', account_key: null, value_type: null, approved_amount: null, adjustment_amount: '-25', total_amount: '-25' },
    ],
  }))
  try {
    renderApp('/home')
    const table = await screen.findByRole('table', { name: '계정별 전사 추정' })
    expect(within(table).getAllByRole('rowheader', { name: '제품매출' })).toHaveLength(1)
    expect(within(table).getAllByRole('cell').map((cell) => cell.textContent)).toEqual(['100', '90', '110'])
    expect(screen.getByText('전사 조정').parentElement?.textContent).toContain('(25)')
  } finally {
    response.mockRestore()
  }
})

test('검토 요청이 들어오면 검토 대기 목록에서 제출 버전으로 이동할 수 있다', async () => {
  renderApp('/home', 'u-p1', await withReviewRequest())
  const queue = await screen.findByRole('region', { name: '이번 회차 할 일' })
  const review = await within(queue).findByRole('link', { name: 'ORG-A 검토하기' })
  const unsubmitted = within(queue).getByText('ORG-D')
  expect(review.getAttribute('href')).toMatch(/^\/versions\/.+\/gaps$/)
  expect(review.compareDocumentPosition(unsubmitted) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  fireEvent.click(review)
  expect(location()).toBe(review.getAttribute('href'))
})

test('회차 할 일에 제출 진행률과 마감 시각, 미제출 조직을 표시한다', async () => {
  const server = installMockServer()
  server.db.cycles[0].collection_cycle_due_at = '2026-11-30T08:00:00Z'
  renderApp('/home', 'u-p1', server)

  const queue = within(await screen.findByRole('region', { name: '이번 회차 할 일' }))
  expect(await queue.findByText('4곳 중 3곳 제출')).toBeTruthy()
  expect(queue.getByText('11-30 17:00').getAttribute('datetime')).toBe('2026-11-30T08:00:00Z')
  const missing = queue.getByText('ORG-D').closest('li')!
  expect(within(missing).getByText('파일 대기')).toBeTruthy()
})

test('한 조직에 미제출 원장이 여러 개면 조직을 한 번만 표시한다', async () => {
  const server = installMockServer()
  const ledger = server.db.ledgers.find((item) => item.ledger_id === 'led-a')!
  const target = server.db.targets.find((item) => item.ledger_id === ledger.ledger_id)!
  for (const suffix of ['second', 'third']) {
    server.db.ledgers.push({ ...ledger, ledger_id: `led-a-${suffix}` })
    server.db.targets.push({ ...target, ledger_id: `led-a-${suffix}`, cycle_target_id: `target-a-${suffix}` })
  }
  renderApp('/home', 'u-p1', server)

  const queue = within(await screen.findByRole('region', { name: '이번 회차 할 일' }))
  expect(await queue.findByText('4곳 중 2곳 제출')).toBeTruthy()
  expect(queue.getAllByText('ORG-A')).toHaveLength(1)
  expect(within(queue.getByText('ORG-A').closest('li')!).getByText('파일 2건 대기')).toBeTruthy()
})

test('조직 담당자의 업무 홈은 내 조직의 다음 할 일 하나를 주 동작으로 보인다', async () => {
  renderApp('/home', 'u-a1')

  const mine = await screen.findByRole('region', { name: '내가 할 일' })
  expect(mine.textContent).toMatch(/소명이 없는 갭이 \d칸/)
  expect(within(mine).getByRole('link', { name: '소명 작성' }).className).toContain('primary')
  expect(screen.queryByRole('region', { name: '계획 대비 큰 차이' })).toBeNull()
  expect(screen.queryByRole('region', { name: '보고 준비 상태' })).toBeNull()
})

test('조직 담당자의 홈은 자기 제출 파일의 원본 위치와 월별 금액을 보여 준다', async () => {
  renderApp('/home', 'u-a1')
  const table = await screen.findByRole('table', { name: '이번 회차 제출 금액' })
  fireEvent.change(screen.getByLabelText('금액 기준월'), { target: { value: '2026-05-01' } })
  const row = within(table).getAllByRole('rowheader', { name: /지급수수료/ }).find((heading) => heading.textContent?.includes('F2'))?.closest('tr')
  expect(row).toBeTruthy()
  expect(within(row!).getByText('260')).toBeTruthy()
  expect(row!.textContent).toContain('추정')
  expect(screen.queryByRole('table', { name: '계정별 전사 추정' })).toBeNull()
})

test('반려된 조직의 업무 홈은 반려 사유와 새 버전 올리기를 보인다', async () => {
  renderApp('/home', 'u-b1')

  const mine = await screen.findByRole('region', { name: '내가 할 일' })
  expect(mine.textContent).toContain('4월 외주용역비 근거 보완')
  expect(within(mine).getByRole('link', { name: '새 버전 올리기' }).getAttribute('href')).toMatch(/^\/upload\?ledger=led-b&cycle=.+&target=target-led-b$/)
})

test('갭 분석에서 고른 칸은 검토 화면에서도 선택되어 있고, 고른 칸과 조건은 주소에 남는다', async () => {
  const server = renderApp('/gap-analysis')
  const list = await screen.findByRole('table', { name: '갭 목록' })

  fireEvent.click(within(list).getByRole('button', { name: 'ORG-A · 지급수수료 2026-05' }))
  expect(location()).toMatch(/^\/gap-analysis\?gap=/)

  const link = within(screen.getByRole('region', { name: '선택한 갭' })).getByRole('link', { name: '이 칸 검토하기' })
  expect(link.getAttribute('href')).toMatch(new RegExp(`^/versions/${versionId(server, 'led-a', 3)}/gaps\\?sheet=.+&cell=F2$`))
  fireEvent.click(link)

  await screen.findByText(/가운데/)
  expect(cellBar()).toContain('F2')
  expect(cellBar()).toContain('계획 200')
  expect(screen.getByRole('link', { name: '갭 분석으로 돌아가기' })).toBeTruthy()
})

test('주소에 적힌 칸으로 갭 분석을 열면 그 칸이 펼쳐져 있다', async () => {
  renderApp('/gap-analysis?kind=PREVIOUS_VS_CURRENT')
  const list = await screen.findByRole('table', { name: '갭 목록' })

  expect(screen.getByRole('button', { name: '추정 변경' }).getAttribute('aria-pressed')).toBe('true')
  expect(within(list).queryByRole('columnheader', { name: '계획 대비' })).toBeNull()
})

test('검토 화면 주소의 칸이 이 버전에 없으면 아무 칸도 고르지 않고 연다', async () => {
  const server = installMockServer()
  renderApp(`/versions/${versionId(server, 'led-a', 3)}/gaps?sheet=none&cell=ZZ99`, 'u-p1', server)

  await screen.findByText(/가운데/)
  expect(cellBar()).toContain('셀을 고르면')
})

test('업로드하는 동안 서버가 하는 일을 알리고, 끝나면 읽은 결과를 숫자로 알린다', async () => {
  const server = installMockServer()
  // 응답을 붙잡아 두고 처리 중 화면을 확인한 뒤에 놓아준다(시간에 기대지 않는다).
  const mock = globalThis.fetch
  let release = () => {}
  const held = new Promise<void>((resolve) => { release = resolve })
  globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    if (String(input).includes('/uploads')) await held
    return mock(input, init)
  }) as typeof fetch
  try {
    renderApp('/upload?ledger=led-a', 'u-a1', server)
    fireEvent.change(await screen.findByLabelText('회신 파일'), { target: { files: [new File(['x'], 'ORG_A_회신_2.xlsx')] } })
    fireEvent.click(screen.getByRole('button', { name: '업로드' }))

    const progress = await screen.findByRole('status', { name: '업로드 진행' })
    expect(progress.textContent).toContain('파일을 전송하고 처리 결과를 기다리는 중입니다')
    expect(within(progress).getAllByRole('listitem').map((item) => item.textContent)).toEqual(['형식 확인', '숫자 읽기', '계획·승인본과 비교'])

    release()
    expect(await screen.findByText(/v4로 올렸습니다\. \d+칸 가운데 \d+칸을 읽었습니다/)).toBeTruthy()
    // 알림과 화면 이동은 따로 그려진다. 알림이 먼저 보일 수 있으므로 이동을 기다린다.
    await waitFor(() => expect(location()).toBe(`/versions/${server.db.versions.at(-1)!.document_version_id}/recognition`))
  } finally {
    release()
    globalThis.fetch = mock
  }
})

test('첫 사용 안내는 주소를 바꾸지 않고 모달로 열리며 닫아도 업무 링크를 유지한다', async () => {
  renderApp('/submissions?status=rejected', 'u-a1', undefined, true)
  const guide = await screen.findByRole('dialog', { name: '사용 안내' })
  expect(location()).toBe('/submissions?status=rejected')
  fireEvent.click(within(guide).getByRole('button', { name: '닫기' }))
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(await screen.findByRole('heading', { level: 1, name: '제출 현황' })).toBeTruthy()
  expect(location()).toBe('/submissions?status=rejected')
  expect(localStorage.getItem('cellsure.onboarded')).toBe('1')
})

test('내 차례가 없으면 빈 목록 대신 남은 일을 알려 준다', async () => {
  renderApp('/submissions?status=mine')

  const empty = await screen.findByRole('status', { name: '안내' })
  expect(empty.textContent).toContain('검토 요청이 들어온 제출이 없습니다')
  expect(empty.textContent).toContain('아직 파일을 내지 않은 조직이 1곳')
  fireEvent.click(within(empty).getByRole('button', { name: '전체 제출 보기' }))
  expect(screen.getAllByRole('rowheader')).toHaveLength(4)
})
