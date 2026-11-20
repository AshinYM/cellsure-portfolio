import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { expect, test } from 'vitest'
import { api } from '../api/endpoints'
import { installMockServer } from '../api/mock/server'
import { MOCK_USER_KEY } from '../api/mock/shared'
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

test('경영기획의 업무 홈은 판단할 일과 조직을 기다리는 일을 나눠 보이고, 검토할 것이 없어도 남은 일을 말해 준다', async () => {
  renderApp('/')

  expect(await screen.findByRole('heading', { level: 1, name: '업무 홈' })).toBeTruthy()
  expect(location()).toBe('/home')
  const guide = await screen.findByRole('status', { name: '지금 상황' })
  expect(guide.textContent).toContain('검토를 기다리는 제출은 없습니다')
  expect(guide.textContent).toContain('아직 파일을 내지 않은 조직이 1곳')

  expect(within(screen.getByRole('region', { name: '내가 판단할 일' })).getByText('검토 요청이 들어온 제출이 없습니다.')).toBeTruthy()
  const waiting = screen.getByRole('region', { name: '조직을 기다리는 일' })
  expect(within(waiting).getAllByRole('listitem').map((item) => item.querySelector('b')?.textContent)).toEqual(['소명 작성 중 1곳', '반려 후 새 버전 대기 1곳', '미제출 1곳'])
  expect(within(waiting).getByText(/ORG-A · 소명이 없는 갭 \d칸/)).toBeTruthy()
  expect(within(waiting).getByRole('link', { name: '미제출 조직 보기' }).getAttribute('href')).toBe('/submissions?status=미제출')
})

test('업무 홈은 계획과 가장 크게 벌어진 칸을 보이고, 누르면 그 칸이 선택된 검토 화면이 열린다', async () => {
  renderApp('/home')

  const top = await screen.findByRole('region', { name: '계획 대비 큰 차이' })
  const first = within(top).getAllByRole('link')[0]
  expect(first.textContent).toMatch(/ORG-A · 지급수수료.*2026-05.*\+60/)

  fireEvent.click(first)
  await screen.findByText(/가운데/)
  expect(cellBar()).toContain('F2')
  expect(cellBar()).toContain('계획 200')
})

test('업무 홈은 보고에 쓸 수 있는 숫자가 어디까지 모였는지 알린다', async () => {
  renderApp('/home')

  const report = await screen.findByRole('region', { name: '보고 준비 상태' })
  expect(report.textContent).toContain('1/4곳 승인')
  expect(within(report).getByRole('link', { name: '전사 집계 열기' }).getAttribute('href')).toBe('/aggregates')
})

test('검토 요청이 들어오면 업무 홈 맨 위에 검토하기가 주 동작으로 보인다', async () => {
  renderApp('/home', 'u-p1', await withReviewRequest())

  const mine = await screen.findByRole('region', { name: '내가 판단할 일' })
  expect(screen.getByRole('status', { name: '지금 상황' }).textContent).toContain('검토를 기다리는 제출이 1건')
  const review = within(mine).getByRole('link', { name: 'ORG-A 검토하기' })
  expect(review.className).toContain('primary')
  expect(review.getAttribute('href')).toMatch(/^\/versions\/.+\/gaps$/)
})

test('조직 담당자의 업무 홈은 내 조직의 다음 할 일 하나를 주 동작으로 보인다', async () => {
  renderApp('/home', 'u-a1')

  const mine = await screen.findByRole('region', { name: '내가 할 일' })
  expect(mine.textContent).toMatch(/소명이 없는 갭이 \d칸/)
  expect(within(mine).getByRole('link', { name: '소명 작성' }).className).toContain('primary')
  expect(screen.queryByRole('region', { name: '계획 대비 큰 차이' })).toBeNull()
  expect(screen.queryByRole('region', { name: '보고 준비 상태' })).toBeNull()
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
    expect(progress.textContent).toContain('파일을 보냈고, 서버가 읽고 있습니다')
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

test('처음 온 사람이 업무 홈으로 들어오면 사용 안내부터 보고, 건너뛰면 업무 홈으로 간다', async () => {
  renderApp('/home', 'u-a1', undefined, true)

  expect(await screen.findByRole('heading', { level: 1, name: /엑셀의 숫자가 어디서 왔고/ })).toBeTruthy()
  fireEvent.click(screen.getByRole('link', { name: '건너뛰기' }))

  expect(await screen.findByRole('heading', { level: 1, name: '업무 홈' })).toBeTruthy()
  expect(localStorage.getItem('cellsure.onboarded')).toBe('1')
})

test('처음 온 사람이 업무 링크로 들어오면 사용 안내 뒤에 보려던 화면으로 돌아간다', async () => {
  // Ping 메일의 링크처럼 특정 화면·조건을 가리키는 주소(UI-01)
  renderApp('/submissions?status=rejected', 'u-a1', undefined, true)

  expect(await screen.findByRole('heading', { level: 1, name: /엑셀의 숫자가 어디서 왔고/ })).toBeTruthy()
  fireEvent.click(screen.getByRole('link', { name: '건너뛰기' }))

  expect(await screen.findByRole('heading', { level: 1, name: '제출 현황' })).toBeTruthy()
  expect(screen.getByTestId('location').textContent).toBe('/submissions?status=rejected')
})

test('내 차례가 없으면 빈 목록 대신 남은 일을 알려 준다', async () => {
  renderApp('/submissions?status=mine')

  const empty = await screen.findByRole('status', { name: '안내' })
  expect(empty.textContent).toContain('검토 요청이 들어온 제출이 없습니다')
  expect(empty.textContent).toContain('아직 파일을 내지 않은 조직이 1곳')
  fireEvent.click(within(empty).getByRole('button', { name: '전체 제출 보기' }))
  expect(screen.getAllByRole('rowheader')).toHaveLength(4)
})
