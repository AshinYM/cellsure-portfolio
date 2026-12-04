import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import { ApiError } from '../api/client'
import { api } from '../api/endpoints'
import { addReviewEvent, addVersion, specsOf } from '../api/mock/db'
import { CYCLE_ID } from '../api/mock/seed'
import { installMockServer } from '../api/mock/server'
import { MOCK_USER_KEY } from '../api/mock/shared'
import type { GapCell, Submission } from '../api/schema'
import { SessionProvider } from '../app/session'
import { REVIEW_ACTION, WORKFLOW } from '../domain/codes'
import { renderApp, versionId } from '../test/app'

const rowOf = (name: string) => screen.getByRole('rowheader', { name }).closest('tr')!
const openAssign = async (name: string) => {
  fireEvent.click(await screen.findByRole('button', { name }))
  return screen.findByRole('dialog', { name: `${name} 권한 지정` })
}
const assignSave = (dialog: HTMLElement) => fireEvent.click(within(dialog).getByRole('button', { name: '저장' }))
const select = (label: string | RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } })

test('경영기획은 전체 조직의 제출 현황과 반려 사유를 본다', async () => {
  renderApp('/submissions')

  expect(await screen.findByRole('rowheader', { name: 'ORG-D' })).toBeTruthy()
  expect(within(rowOf('ORG-A')).getByText('소명 필요 · 조직 차례')).toBeTruthy()
  expect(within(rowOf('ORG-D')).getByText('미제출')).toBeTruthy()
  expect(screen.getByText(/반려 사유 · 4월 외주용역비 근거 보완/)).toBeTruthy()

  fireEvent.click(screen.getByRole('button', { name: '승인 1' }))
  expect(screen.queryByRole('rowheader', { name: 'ORG-A' })).toBeNull()
  expect(screen.getByRole('rowheader', { name: 'ORG-C' })).toBeTruthy()
})

test('조직 담당자는 자기 조직 줄과 자기 할 일만 본다', async () => {
  renderApp('/submissions', 'u-a1')

  await screen.findByRole('rowheader', { name: 'ORG-A' })
  expect(screen.queryByRole('group', { name: '내 차례' })).toBeNull()
  expect(screen.queryByRole('rowheader', { name: 'ORG-B' })).toBeNull()
  expect(screen.getByRole('link', { name: '소명 작성' })).toBeTruthy()
  expect(screen.queryByRole('group', { name: '상태로 좁히기' })).toBeNull()
  expect(screen.queryByRole('button', { name: '소명 요청 Ping' })).toBeNull()
  expect(screen.queryByRole('link', { name: '전사 집계' })).toBeNull()
})

test('제출 현황은 비교 조회 실패·비교 전·갭 0건을 구분하고 회차 밖 반영 버전을 표시한다', async () => {
  const server = installMockServer()
  const id = versionId(server, 'led-a', 3)
  const cycleId = server.db.cycles[0].collection_cycle_id
  localStorage.setItem(MOCK_USER_KEY, 'u-p1')
  const [submission] = await api.submissions(cycleId)
  const gapView = await api.gaps(id)
  const submissions = vi.spyOn(api, 'submissions').mockResolvedValue([{ ...submission, gaps: [] }])
  const gaps = vi.spyOn(api, 'gaps').mockResolvedValue({ ...gapView, comparisons: [], gaps: [] })
  try {
    renderApp('/submissions', 'u-p1', server)
    const row = (await screen.findByRole('rowheader', { name: 'ORG-A' })).closest('tr')!
    expect(within(row).getByText('갭 비교 전')).toBeTruthy()
    expect(within(row).queryByRole('link', { name: '검토하기' })).toBeNull()
    const current = new URL(within(row).getByRole('link', { name: '현재 반영 v1' }).getAttribute('href')!, 'http://localhost')
    expect(current.pathname).toBe('/baseline')
    expect(current.searchParams.get('ledger')).toBe('led-a')
    expect(current.searchParams.get('event')).toBe(submission.ledger.current_review_event_id)

    gaps.mockRejectedValueOnce(new ApiError('SERVICE_UNAVAILABLE', '갭 조회 실패', 503))
    fireEvent.click(screen.getByRole('button', { name: '제출 현황 새로 고침' }))
    await screen.findByText(/일부 제출의 갭 비교 상태를 확인하지 못했습니다/)
    expect(within(rowOf('ORG-A')).getByText('갭 비교 확인 필요')).toBeTruthy()
    expect(within(rowOf('ORG-A')).queryByText('갭 비교 전')).toBeNull()
    expect(within(rowOf('ORG-A')).queryByRole('link', { name: '검토하기' })).toBeNull()

    gaps.mockResolvedValue({ ...gapView, gaps: [] })
    fireEvent.click(screen.getByRole('button', { name: '제출 현황 새로 고침' }))
    expect(await screen.findByRole('link', { name: '검토하기' })).toBeTruthy()
    expect(within(rowOf('ORG-A')).getByText('검토 가능 · 경영기획 차례')).toBeTruthy()
  } finally {
    submissions.mockRestore()
    gaps.mockRestore()
  }
})

test('경영기획이 소명이 늦은 조직에 Ping을 보낸다', async () => {
  const server = renderApp('/submissions')
  const before = server.db.notifications.length

  fireEvent.click(await screen.findByRole('button', { name: '소명 요청 Ping' }))
  fireEvent.click(within(screen.getByRole('dialog', { hidden: true })).getByRole('button', { name: 'Ping 보내기', hidden: true }))

  expect(await screen.findByText('ORG-A 책임 정·부 2명에게 Ping 발송을 요청했습니다. 실제 전달은 알림 Agent가 처리합니다.')).toBeTruthy()
  expect(server.db.notifications.length).toBe(before + 2)
})

test('조직 담당자의 최신 반려 행은 소명 작성·수정과 새 버전 올리기를 함께 준다', async () => {
  const server = installMockServer()
  renderApp('/submissions', 'u-b1', server)

  await screen.findByRole('rowheader', { name: 'ORG-B' })
  const row = rowOf('ORG-B')
  expect(within(row).getByText('반려 · 조직 차례')).toBeTruthy()
  expect(within(row).getByRole('link', { name: '소명 작성·수정' }).getAttribute('href')).toBe(`/versions/${versionId(server, 'led-b', 2)}/gaps`)
  expect(within(row).getByRole('link', { name: '새 버전 올리기' })).toBeTruthy()
})

test('소명할 갭이 없는 반려 행은 새 버전 올리기만 준다', async () => {
  const server = installMockServer()
  const { version } = addVersion(server.db, {
    ...specsOf(server.db, versionId(server, 'led-b', 1)),
    ledgerId: 'led-b', cycleTargetId: 'target-led-b', uploaderId: 'u-b1', comment: '', createdAt: '2026-11-09T09:00:00+09:00', fileName: '월별.xlsx', actualThroughMonth: 3,
  })
  addReviewEvent(server.db, { versionId: version.document_version_id, action: REVIEW_ACTION.REJECT, toStatus: WORKFLOW.REJECTED, actorId: 'u-p1', at: '2026-11-10T09:00:00Z', comment: '엑셀 수정 필요' })
  renderApp('/submissions', 'u-b1', server)

  await screen.findByRole('rowheader', { name: 'ORG-B' })
  const row = rowOf('ORG-B')
  expect(within(row).getByText('새 버전을 기다리는 중 · 조직 차례')).toBeTruthy()
  expect(within(row).queryByRole('link', { name: '소명 작성·수정' })).toBeNull()
  expect(within(row).getByRole('link', { name: '새 버전 올리기' })).toBeTruthy()
})

test('경영기획이 직접 올린 파일도 자동 Ping처럼 수동 Ping을 보낼 수 있다', async () => {
  const server = installMockServer()
  const id = versionId(server, 'led-a', 3)
  server.db.versions = server.db.versions.map((v) => (v.document_version_id === id ? { ...v, app_user_id: 'u-p1' } : v))
  renderApp('/submissions', 'u-p1', server)

  const ping = await screen.findByRole('button', { name: '소명 요청 Ping' }) as HTMLButtonElement
  expect(ping.disabled).toBe(false)
  expect(within(rowOf('ORG-A')).queryByText(/본인이 올린 파일은 Ping을 보낼 수 없습니다/)).toBeNull()
})

test('파일을 올리면 새 버전의 인식 결과로 넘어가고, 대체될 버전을 미리 알린다', async () => {
  const server = renderApp('/upload?ledger=led-a', 'u-a1')

  expect(await screen.findByText(/검토 대기 중인/)).toBeTruthy()
  expect(screen.getByText(/소명 전 포함/)).toBeTruthy()
  fireEvent.change(screen.getByLabelText('회신 파일'), { target: { files: [new File(['x'], 'ORG_A_회신_2.xlsx')] } })
  fireEvent.change(screen.getByLabelText('업로드 코멘트'), { target: { value: '재제출' } })
  fireEvent.click(screen.getByRole('button', { name: '업로드' }))

  expect(await screen.findByText(/인식률/)).toBeTruthy()
  const created = server.db.versions.at(-1)!
  expect(screen.getByTestId('location').textContent).toBe(`/versions/${created.document_version_id}/recognition`)
  expect(created).toMatchObject({ document_version_version_no: 4, cycle_target_id: 'target-led-a', document_version_upload_comment: '재제출', document_version_actual_through_month: 11 })
})

test.each(['memo.txt', '월별.xlsb'])('지원하지 않는 파일(%s)은 요청을 보내지 않고 이유를 보인다', async (name) => {
  const server = renderApp('/upload?ledger=led-a', 'u-a1')
  const upload = vi.spyOn(api, 'upload')
  try {
    await screen.findByText(/회차에 제출합니다/)
    const picker = screen.getByLabelText('회신 파일')
    expect(picker.getAttribute('accept')).toBe('.xlsx')
    fireEvent.change(picker, { target: { files: [new File(['x'], name)] } })

    expect(screen.getByText(/\.xlsx 파일만/)).toBeTruthy()
    fireEvent.submit(screen.getByRole<HTMLButtonElement>('button', { name: '업로드' }).form!)
    expect(upload).not.toHaveBeenCalled()
    expect(server.db.versions.filter((v) => v.ledger_id === 'led-a')).toHaveLength(3)
  } finally {
    upload.mockRestore()
  }
})

test('기준선 업로드는 회차 없이 올린다고 알리고, 올린 뒤 안내는 두지 않는다', async () => {
  renderApp('/upload?ledger=led-c', 'u-c1')

  // 12/1 멘토 피드백으로 "올린 뒤에 일어나는 일"(검토 큐 진입·차단 사유 안내)은 뺐다.
  expect(await screen.findByLabelText('원장')).toBeTruthy()
  expect(screen.queryByText(/기준선은 검토 요청 없이 바로 검토 큐에 들어갑니다/)).toBeNull()
})

test.each(['파일 선택', '드롭'])('%s에서 20MB 초과 회신 파일은 서버로 보내지 않는다', async (method) => {
  renderApp('/upload?ledger=led-a', 'u-a1')
  await screen.findByText(/회차에 제출합니다/)
  const upload = vi.spyOn(api, 'upload')
  try {
    const file = new File(['synthetic'], '월별.xlsx')
    Object.defineProperty(file, 'size', { value: 21 * 1024 * 1024 })
    const picker = screen.getByLabelText('회신 파일')
    if (method === '파일 선택') {
      fireEvent.change(picker, { target: { files: [file] } })
    } else {
      fireEvent.drop(picker.closest('label')!, { dataTransfer: { files: [file] } })
    }

    expect(screen.getByRole('alert').textContent).toContain('20MB 이하만 올릴 수 있습니다')
    const button = screen.getByRole<HTMLButtonElement>('button', { name: '업로드' })
    expect(button.disabled).toBe(true)
    fireEvent.submit(button.form!)
    expect(upload).not.toHaveBeenCalled()

    const limitFile = new File(['synthetic'], '월별.xlsx')
    Object.defineProperty(limitFile, 'size', { value: 20 * 1024 * 1024 })
    fireEvent.change(picker, { target: { files: [limitFile] } })
    expect(screen.queryByText('20MB 이하만 올릴 수 있습니다.')).toBeNull()
    expect(button.disabled).toBe(false)
  } finally {
    upload.mockRestore()
  }
})

test('계정 버튼의 접근성 이름에 화면에 보이는 담당 범위가 들어간다', async () => {
  renderApp('/home')

  expect(await screen.findByRole('button', { name: /경영기획 · 전체 조직/ })).toBeTruthy()
})

test('파일 업로드는 검토 흐름이 있는 첨부1만 보이고 첨부2·3은 고를 수 없다', async () => {
  renderApp('/upload', 'u-a1')

  await screen.findByLabelText('원장')
  expect(screen.getByText('첨부1 매출·OpEx')).toBeTruthy()
  expect(screen.queryByLabelText('첨부2')).toBeNull()
  expect(screen.queryByLabelText('첨부3')).toBeNull()
  expect(screen.queryByRole('radio', { name: /첨부/ })).toBeNull()
  expect(screen.queryByText(/인식 결과까지만 다룹니다/)).toBeNull()
})

test.each(['/home', '/submissions', '/gap-analysis', '/aggregates', '/settings'])('회차가 없으면 %s는 회차별 조회를 보내지 않는다', async (path) => {
  const server = installMockServer()
  server.db.cycles = []
  const fetch = vi.spyOn(globalThis, 'fetch')
  try {
    renderApp(path, 'u-p1', server)

    expect(await screen.findByRole('heading', { name: '등록된 회차가 없습니다' })).toBeTruthy()
    expect(fetch.mock.calls.map(([url]) => String(url))).not.toContainEqual(expect.stringMatching(/\/api\/v1\/(submissions|gap-analysis|aggregates|adjustments|consolidated-aggregates|gap-policies|ping-settings)(?:[/?]|$)/))
  } finally {
    fetch.mockRestore()
  }
})

test('회차에 대상이 없으면 미제출 행 없이 등록을 안내한다', async () => {
  const server = installMockServer()
  server.db.targets = []
  renderApp('/submissions', 'u-p1', server)

  expect(await screen.findByRole('heading', { name: '이 회차의 제출 대상이 없습니다' })).toBeTruthy()
  expect(screen.queryByText('미제출')).toBeNull()
})

test.each([true, false])('연초 기준선은 회차 유무(%s)와 관계없이 제출 대상 없이 올린다', async (hasCycle) => {
  const server = installMockServer()
  if (!hasCycle) {
    server.db.cycles = []
    server.db.targets = []
  }
  const upload = vi.spyOn(api, 'upload')
  try {
    renderApp('/upload?ledger=led-d', 'u-p1', server)
    await screen.findByText(/회차 없이 올립니다/)
    fireEvent.change(screen.getByLabelText('회신 파일'), { target: { files: [new File(['x'], '기준선.xlsx')] } })
    fireEvent.click(screen.getByRole('button', { name: '업로드' }))

    expect(await screen.findByText(/인식률/)).toBeTruthy()
    expect(upload).toHaveBeenCalledTimes(1)
    expect(upload.mock.calls[0][0].has('cycle_target_id')).toBe(false)
    expect(server.db.versions.at(-1)?.cycle_target_id).toBeNull()
  } finally {
    upload.mockRestore()
  }
})

test('월별 회신은 현재 회차에서 선택한 원장의 제출 대상 ID를 보낸다', async () => {
  const upload = vi.spyOn(api, 'upload')
  try {
    const server = renderApp('/upload?ledger=led-a')
    await screen.findByText(/회차에 제출합니다/)
    select('원장', 'led-b')
    fireEvent.change(screen.getByLabelText('회신 파일'), { target: { files: [new File(['x'], '월별.xlsx')] } })
    fireEvent.click(screen.getByRole('button', { name: '업로드' }))

    expect(await screen.findByText(/인식률/)).toBeTruthy()
    const form = upload.mock.calls[0][0]
    expect(form.get('ledger_id')).toBe('led-b')
    expect(form.get('cycle_target_id')).toBe('target-led-b')
    const submission = (await api.submissions(CYCLE_ID)).find(({ target }) => target.cycle_target_id === 'target-led-b')
    expect(submission?.versions.at(-1)?.document_version_id).toBe(server.db.versions.at(-1)?.document_version_id)
  } finally {
    upload.mockRestore()
  }
})

test('제출 현황 링크의 회차와 제출 대상이 현재 회차가 바뀌어도 유지된다', async () => {
  const server = installMockServer()
  const oldCycle = { ...server.db.cycles[0], collection_cycle_id: 'cycle-old', collection_cycle_collection_month: '2026-10-01' }
  const oldTarget = { ...server.db.targets[0], collection_cycle_id: 'cycle-old', cycle_target_id: 'target-old' }
  server.db.cycles = [oldCycle, ...server.db.cycles]
  server.db.targets = [oldTarget, ...server.db.targets]
  const upload = vi.spyOn(api, 'upload')
  try {
    renderApp('/upload?ledger=led-a&cycle=cycle-old&target=target-old', 'u-a1', server)
    await screen.findByText(/10월 회차에 제출합니다/)
    fireEvent.change(screen.getByLabelText('회신 파일'), { target: { files: [new File(['x'], '월별.xlsx')] } })
    fireEvent.click(screen.getByRole('button', { name: '업로드' }))

    expect(await screen.findByText(/인식률/)).toBeTruthy()
    expect(upload.mock.calls[0][0].get('cycle_target_id')).toBe('target-old')
    expect((await api.submissions('cycle-old'))[0].versions.map((version) => version.document_version_id)).toEqual([server.db.versions.at(-1)?.document_version_id])
  } finally {
    upload.mockRestore()
  }
})

test('전달된 제출 대상이 원장에 없으면 같은 회차의 다른 대상에 올리지 않는다', async () => {
  const upload = vi.spyOn(api, 'upload')
  try {
    renderApp(`/upload?ledger=led-a&cycle=${CYCLE_ID}&target=target-led-b`, 'u-p1')
    expect(await screen.findByText(/선택한 제출 대상을 확인할 수 없습니다/)).toBeTruthy()
    fireEvent.change(screen.getByLabelText('회신 파일'), { target: { files: [new File(['x'], '월별.xlsx')] } })
    fireEvent.submit(screen.getByRole<HTMLButtonElement>('button', { name: '업로드' }).form!)
    expect(upload).not.toHaveBeenCalled()
  } finally {
    upload.mockRestore()
  }
})

test.each([
  [true, /조회할 수 있는 회차가 없어 월별 회신을 올릴 수 없습니다/],
  [false, /회차의 제출 대상에 등록되어 있지 않습니다/],
] as const)('월별 회신을 연결할 수 없으면 이유를 안내하고 막는다 (%s)', async (noCycle, reason) => {
  const server = installMockServer()
  if (noCycle) server.db.cycles = []
  else server.db.targets = server.db.targets.filter((target) => target.ledger_id !== 'led-a')
  const upload = vi.spyOn(api, 'upload')
  try {
    renderApp('/upload?ledger=led-a', 'u-a1', server)
    expect(await screen.findByText(reason)).toBeTruthy()
    fireEvent.change(screen.getByLabelText('회신 파일'), { target: { files: [new File(['x'], '월별.xlsx')] } })
    const button = screen.getByRole<HTMLButtonElement>('button', { name: '업로드' })
    expect(button.disabled).toBe(true)
    fireEvent.submit(button.form!)
    expect(upload).not.toHaveBeenCalled()
  } finally {
    upload.mockRestore()
  }
})

test('업로드 화면은 조직 미배정을 원장 미등록과 구분한다', async () => {
  const server = installMockServer()
  server.db.memberships = server.db.memberships.filter((membership) => membership.app_user_id !== 'u-a1')
  renderApp('/upload', 'u-a1', server)

  expect(await screen.findByRole('heading', { name: '담당 조직이 배정되지 않았습니다' })).toBeTruthy()
})

test.each([
  ['templates', '등록된 양식이 없습니다'],
  ['ledgers', '올릴 수 있는 원장이 없습니다'],
] as const)('업로드 화면은 비어 있는 %s의 등록을 안내한다', async (field, message) => {
  const server = installMockServer()
  server.db[field] = []
  renderApp('/upload', 'u-p1', server)

  expect(await screen.findByRole('heading', { name: message })).toBeTruthy()
})

test('서버에 확정 양식이 없으면 사용자가 다음에 할 일을 안내한다', async () => {
  const upload = vi.spyOn(api, 'upload').mockRejectedValueOnce(new ApiError('DECISION_REQUIRED', '확인을 마친 양식 설정이 없습니다.', 409))
  try {
    renderApp('/upload?ledger=led-d')
    fireEvent.change(await screen.findByLabelText('회신 파일'), { target: { files: [new File(['x'], '기준선.xlsx')] } })
    fireEvent.click(screen.getByRole('button', { name: '업로드' }))

    expect(await screen.findByText(/확정된 양식 설정이 없습니다.*이 양식의 확정을 요청하세요/)).toBeTruthy()
  } finally {
    upload.mockRestore()
  }
})

test('계보는 최신순으로 버전을 보이고 재제출과 현재 반영 버전을 표시한다', async () => {
  renderApp('/ledgers/led-a')

  const timeline = await screen.findByRole('list', { name: '버전 계보(최신순)' })
  const items = within(timeline).getAllByRole('button')
  expect(items.map((item) => item.textContent?.slice(0, 2))).toEqual(['v3', 'v2', 'v1'])
  expect(within(items[0]).getByText('재제출')).toBeTruthy()
  expect(within(items[2]).getByText('현재 반영')).toBeTruthy()

  fireEvent.click(items[1])
  expect(screen.getByText('5월 지급수수료 근거 부족(예시)')).toBeTruthy()

  select('다른 버전과 비교', versionId(installMockServer(), 'led-a', 1))
  expect(screen.getByRole('link', { name: '차이 표 보기' }).getAttribute('href')).toContain('/ledgers/led-a/compare?left=')
})

test('원본 파일을 받지 못하면 실패를 알린다', async () => {
  renderApp('/ledgers/led-a')

  fireEvent.click(await screen.findByRole('button', { name: '원본 엑셀 내려받기' }))

  expect(await screen.findByText(/목 서버에는 원본 파일이 없습니다/)).toBeTruthy()
})

test('버전이 없는 원장은 업로드로 안내한다', async () => {
  renderApp('/ledgers/led-d')

  expect(await screen.findByText('이 원장에 버전이 없습니다')).toBeTruthy()
})

test('기준 버전 조회는 승인본만 보이고, 승인본이 없으면 없다고 알린다', async () => {
  renderApp('/baseline?ledger=led-a')

  expect(await screen.findByText(/조회 기준 버전/)).toBeTruthy()
  expect(screen.getByRole('gridcell', { name: /^E1 / }).textContent).toBe('100')

  select('조직', 'org-d')
  expect(await screen.findByText('승인된 버전이 없습니다')).toBeTruthy()
})

test('기준 버전 조회는 격자 위에 고른 시트의 버전 요약(연간 계획·누적 실적·전망)을 둔다', async () => {
  renderApp('/baseline?ledger=led-a')

  const summary = await screen.findByRole('region', { name: '버전 요약' })
  for (const label of ['연간 계획', '누적 실적', '기준월 실적', '연간 전망(실적+추정)']) expect(within(summary).getByRole('group', { name: label })).toBeTruthy()
  expect(within(within(summary).getByRole('group', { name: '연간 계획' })).getByText('760')).toBeTruthy()
  // 목 데이터에는 실적 칸이 없어 누적 실적은 비어 있다고 알린다.
  expect(within(within(summary).getByRole('group', { name: '누적 실적' })).getByText('실적 칸 없음')).toBeTruthy()
})

test('두 버전 비교는 항목·기간별 차이를 표로 보인다', async () => {
  const server = installMockServer()
  renderApp(`/ledgers/led-a/compare?left=${versionId(server, 'led-a', 1)}&right=${versionId(server, 'led-a', 3)}`, 'u-p1', server)

  expect(await screen.findByRole('rowheader', { name: '외주용역비' })).toBeTruthy()
  expect(within(rowOf('외주용역비')).getByText('+20')).toBeTruthy()
  expect(within(rowOf('광고선전비')).getByText('+30')).toBeTruthy()
  expect(screen.getByText(/비교 기준을 바꾸지 않습니다/)).toBeTruthy()

  select('계정', '광고선전비')
  expect(screen.queryByRole('rowheader', { name: '외주용역비' })).toBeNull()

  select('버전 A', versionId(server, 'led-a', 3))
  expect(await screen.findByText('서로 다른 두 버전을 고르세요')).toBeTruthy()
})

test('같은 값의 두 버전은 차이가 없다고 알린다', async () => {
  const server = installMockServer()
  renderApp(`/ledgers/led-a/compare?left=${versionId(server, 'led-a', 2)}&right=${versionId(server, 'led-a', 2)}`, 'u-p1', server)

  expect(await screen.findByText('서로 다른 두 버전을 고르세요')).toBeTruthy()
})

test('전사 집계는 승인분 합계, Contingency, 조정 후 추정을 세 줄로 보인다', async () => {
  renderApp('/aggregates')
  await screen.findByRole('rowheader', { name: 'ORG-A_2026' })

  // 처음에는 가장 많은 조직이 쓰는 계정(외주용역비)이 골라져 있다.
  expect((screen.getByLabelText('계정') as HTMLSelectElement).value).toBe('외주용역비')
  expect(within(rowOf('조직 승인분 합계')).getByText('1,240')).toBeTruthy()
  expect(within(rowOf('전사 조정')).getByText('△25')).toBeTruthy()
  expect(within(rowOf('조정 후 전사 추정')).getByText('1,215')).toBeTruthy()
  expect(within(rowOf('ORG-A_2026')).getByText('새 제출 미승인 — 직전 승인값 사용')).toBeTruthy()
  expect(within(rowOf('ORG-D_2026')).getByText(/승인본 없음/)).toBeTruthy()
  expect(within(rowOf('연결 합산 (내부거래 소거 전)')).getByText('1,360')).toBeTruthy()
})

test('Contingency를 넣으면 집계에 바로 반영된다', async () => {
  renderApp('/aggregates')
  await screen.findByRole('rowheader', { name: 'ORG-A_2026' })
  expect(screen.getAllByText('단위: 천원')[0]).toBeTruthy()
  select('계정', '외주용역비')

  fireEvent.change(screen.getByLabelText('월'), { target: { value: '2026-04' } })
  fireEvent.change(screen.getByLabelText('금액(천원)'), { target: { value: '-40' } })
  fireEvent.change(screen.getByLabelText('근거'), { target: { value: '추가 유보' } })
  fireEvent.click(screen.getByRole('button', { name: 'Contingency 추가' }))

  expect(await screen.findByText(/Contingency를 반영했습니다/)).toBeTruthy()
  await waitFor(() => expect(within(rowOf('조정 후 전사 추정')).getByText('1,200')).toBeTruthy())
  expect(within(rowOf('전사 조정')).getByText('△40')).toBeTruthy()
})

test('Contingency를 저장해 집계를 다시 불러와도 고른 계정이 그대로 남는다', async () => {
  renderApp('/aggregates')
  await screen.findByRole('rowheader', { name: 'ORG-A_2026' })
  select('계정', '광고선전비')

  fireEvent.change(screen.getByLabelText('월'), { target: { value: '2026-04' } })
  fireEvent.change(screen.getByLabelText('금액(천원)'), { target: { value: '-40' } })
  fireEvent.change(screen.getByLabelText('근거'), { target: { value: '추가 유보' } })
  fireEvent.click(screen.getByRole('button', { name: 'Contingency 추가' }))
  await screen.findByText(/Contingency를 반영했습니다/)

  await waitFor(() => expect(within(rowOf('전사 조정')).getByText('△40')).toBeTruthy())
  expect((screen.getByLabelText('계정') as HTMLSelectElement).value).toBe('광고선전비')
})

test('Contingency는 다른 달 값을 빼놓지 않고 현재 항목 전체를 새 개정으로 보낸다', async () => {
  renderApp('/aggregates')
  await screen.findByRole('rowheader', { name: 'ORG-A_2026' })
  const mock = globalThis.fetch
  const sent: unknown[] = []
  globalThis.fetch = ((input: RequestInfo | URL, init?: RequestInit) => {
    if (init?.method === 'POST' && String(input).includes('/adjustments')) sent.push(JSON.parse(String(init.body)))
    return mock(input, init)
  }) as typeof fetch

  fireEvent.change(screen.getByLabelText('월'), { target: { value: '2026-05' } })
  fireEvent.change(screen.getByLabelText('금액(천원)'), { target: { value: '10' } })
  fireEvent.change(screen.getByLabelText('근거'), { target: { value: '5월 유보' } })
  fireEvent.click(screen.getByRole('button', { name: 'Contingency 추가' }))
  await screen.findByText(/Contingency를 반영했습니다/)
  globalThis.fetch = mock

  expect(sent).toEqual([{ items: [
    { adjustment_item_period_month: '2026-04', adjustment_item_amount: '-25', adjustment_item_reason: '(예시) 전사 유보' },
    { adjustment_item_period_month: '2026-05', adjustment_item_amount: '10', adjustment_item_reason: '5월 유보' },
  ] }])
})

test('내보내기에 실패하면 완료처럼 보이지 않고 실패를 알린다', async () => {
  renderApp('/aggregates')

  fireEvent.click(await screen.findByRole('button', { name: '.xlsx 내보내기' }))

  expect(await screen.findByText('내보내지 못했습니다.')).toBeTruthy()
})

test('회차가 없으면 시나리오와 집계를 요청하지 않고 안내를 보여준다', async () => {
  const server = installMockServer()
  server.db.cycles = []
  const scenarios = vi.spyOn(api, 'scenarios')
  const aggregates = vi.spyOn(api, 'aggregates')

  try {
    renderApp('/scenarios', 'u-p1', server)

    expect(await screen.findByText('등록된 회차가 없습니다')).toBeTruthy()
    expect(scenarios).not.toHaveBeenCalled()
    expect(aggregates).not.toHaveBeenCalled()
    expect(screen.queryByRole('link', { name: '전사 집계 열기' })).toBeNull()
  } finally {
    scenarios.mockRestore()
    aggregates.mockRestore()
  }
})

test('현재 상태를 매출 계정의 조직별 월 금액과 합계로 표시한다', async () => {
  renderApp('/scenarios')

  const table = within(await screen.findByRole('table', { name: '현재 조직별 금액' }))
  expect(screen.getByLabelText('비교할 계정')).toHaveProperty('value', '제품매출')
  expect(table.getAllByRole('columnheader').map((cell) => cell.textContent)).toEqual(['조직', '사용 버전', '2026-04', '2026-05'])
  const cells = (name: string) => within(table.getByRole('rowheader', { name }).closest('tr')!).getAllByRole('cell').map((cell) => cell.textContent)
  expect(cells('ORG-A')).toEqual(['v1', '1,000', '1,000'])
  expect(cells('ORG-D')).toEqual(['—', '—', '—'])
  expect(cells('조직 승인분 합계')).toEqual(['', '1,000', '1,000'])

  select('비교할 계정', '외주용역비')
  expect(cells('ORG-A')).toEqual(['v1', '100', '100'])
  expect(cells('조직 승인분 합계')).toEqual(['', '640', '600'])
})

test('매출원가가 있어도 시나리오의 기본 계정은 매출로 고른다', async () => {
  const original = api.aggregates
  const spy = vi.spyOn(api, 'aggregates').mockImplementation(async (id) => {
    const aggregate = await original(id)
    const costs = aggregate.values.filter((value) => value.account_key === '제품매출').map((value) => ({ ...value, account_key: '매출원가' }))
    return { ...aggregate, values: [...aggregate.values, ...costs] }
  })
  try {
    renderApp('/scenarios')

    await screen.findByRole('option', { name: '매출원가' })
    expect(screen.getByLabelText('비교할 계정')).toHaveProperty('value', '제품매출')
  } finally {
    spy.mockRestore()
  }
})

test('저장 시나리오를 하나 고르면 저장 시점의 조직 금액과 사용 버전을 표시한다', async () => {
  renderApp('/scenarios')
  await screen.findByRole('rowheader', { name: 'S1 11-07 시점(예시)' })
  select('비교할 계정', '외주용역비')
  fireEvent.click(screen.getByLabelText('S1 11-07 시점(예시) 비교에 넣기'))

  const table = within(await screen.findByRole('table', { name: 'S1 11-07 시점(예시) 조직별 금액' }))
  const organization = within(table.getByRole('rowheader', { name: 'ORG-C' }).closest('tr')!)
  expect(organization.getAllByRole('cell').map((cell) => cell.textContent)).toEqual(['v1', '300', '300'])
  expect(table.queryByRole('rowheader', { name: 'ORG-D' })).toBeNull()
})

test('시점이 다른 두 시나리오를 조직별 금액·승인분 합계·Contingency로 비교한다', async () => {
  renderApp('/scenarios')
  await screen.findByRole('rowheader', { name: 'S1 11-07 시점(예시)' })
  select('비교할 계정', '외주용역비')

  fireEvent.click(screen.getByLabelText('S1 11-07 시점(예시) 비교에 넣기'))
  fireEvent.click(screen.getByLabelText('S2 11-08 시점(예시) 비교에 넣기'))

  const table = within(await screen.findByRole('table', { name: '두 시나리오 조직별 비교' }))
  const row = (name: string) => within(table.getByRole('rowheader', { name }).closest('tr')!)
  expect(row('ORG-C').getAllByRole('cell').slice(0, 5).map((cell) => cell.textContent)).toEqual(['v1', 'v2', '300', '340', '+40'])
  expect(row('조직 승인분 합계').getByText('+40')).toBeTruthy()
  expect(row('Contingency').getByText('△5')).toBeTruthy()
  expect(row('조정 후 전사 추정').getByText('+35')).toBeTruthy()
})

test('현재 상태를 시나리오로 저장하고, 같은 이름은 거절한다', async () => {
  renderApp('/scenarios')
  await screen.findByRole('rowheader', { name: 'S1 11-07 시점(예시)' })
  expect(screen.getByText(/금액 단위는 천원입니다/)).toBeTruthy()

  const open = () => fireEvent.click(screen.getByRole('button', { name: '시나리오 저장' }))
  open()
  const dialog = within(screen.getByRole('dialog', { name: '시나리오 저장' }))
  expect(dialog.getByText('2026년 11월 회차')).toBeTruthy()
  const save = dialog.getByRole<HTMLButtonElement>('button', { name: '현재 상태 저장' })
  expect(save.disabled).toBe(true)
  fireEvent.change(dialog.getByRole('textbox', { name: '시나리오 이름' }), { target: { value: ' S3 지금 ' } })
  fireEvent.click(save)
  expect(await screen.findByRole('rowheader', { name: 'S3 지금' })).toBeTruthy()
  expect(await screen.findByRole('table', { name: 'S3 지금 조직별 금액' })).toBeTruthy()
  expect(screen.getByRole<HTMLInputElement>('checkbox', { name: 'S3 지금 비교에 넣기' }).checked).toBe(true)
  expect(screen.queryByRole('dialog')).toBeNull()

  open()
  const again = within(screen.getByRole('dialog', { name: '시나리오 저장' }))
  fireEvent.change(again.getByRole('textbox', { name: '시나리오 이름' }), { target: { value: 'S3 지금' } })
  fireEvent.click(again.getByRole('button', { name: '현재 상태 저장' }))
  expect(await screen.findByText('같은 이름이 있습니다.')).toBeTruthy()
  expect(again.getByRole<HTMLInputElement>('textbox', { name: '시나리오 이름' }).value).toBe('S3 지금')
})

test('전사 집계에서 모달로 저장하면 새 시나리오의 금액을 바로 보여준다', async () => {
  renderApp('/aggregates')
  const open = await screen.findByRole('button', { name: '이 집계를 시나리오로 저장' })
  fireEvent.click(open)
  const dialog = within(screen.getByRole('dialog', { name: '시나리오 저장' }))
  expect(screen.getByRole('heading', { level: 1, name: '전사 집계' })).toBeTruthy()
  fireEvent.change(dialog.getByRole('textbox', { name: '시나리오 이름' }), { target: { value: '11월 마감 전' } })
  fireEvent.click(dialog.getByRole('button', { name: '현재 상태 저장' }))

  const list = await screen.findByRole('region', { name: '저장된 시나리오' })
  expect(within(list).getByRole<HTMLInputElement>('checkbox', { name: '11월 마감 전 비교에 넣기' }).checked).toBe(true)
  expect(await screen.findByRole('table', { name: '11월 마감 전 조직별 금액' })).toBeTruthy()
})

test('갭 분석은 조직 안에서 같은 칸의 두 비교를 한 줄로 묶고 가장 큰 칸을 먼저 펼쳐 둔다', async () => {
  const server = renderApp('/gap-analysis')
  const list = await screen.findByRole('table', { name: '갭 목록' })
  const rows = within(list).getAllByRole('row').filter((row) => row.querySelector('button[aria-pressed]'))

  // ORG-A 4칸 + ORG-B 1칸 + ORG-C 1칸. 한 칸에 계획 대비와 추정 변경이 함께 있어도 한 줄이다.
  expect(rows).toHaveLength(6)
  expect(rows[0].textContent).toMatch(/지급수수료.*2026-05.*260.*\+60.*\+30\.0%.*계획 200/)
  expect(within(rows[0]).getByText('+60').classList.contains('delta-bad')).toBe(true)
  expect(rows[0].querySelector('.delta-bar i')?.getAttribute('data-sentiment')).toBe('bad')
  const orgC = within(list).getByRole('rowgroup', { name: 'ORG-C' })
  expect(orgC.textContent).toMatch(/외주용역비.*340.*\+40.*계획 300.*\+40.*직전 승인본 300/)

  expect(within(screen.getByRole('group', { name: '갭이 있는 칸' })).getByText('6')).toBeTruthy()
  expect(within(screen.getByRole('group', { name: '소명이 없는 칸' })).getByText('4')).toBeTruthy()
  expect(screen.getByRole('group', { name: '가장 큰 차이' }).textContent).toContain('+60천원')

  const detail = screen.getByRole('region', { name: '선택한 갭' })
  expect(detail.textContent).toContain('ORG-A · 지급수수료')
  expect(detail.textContent).toMatch(/계획\s?200/)
  expect(detail.textContent).toMatch(/이번 제출\s?260/)
  expect(detail.textContent).toContain('+60천원')
  expect(within(detail).getAllByText('+60').every((value) => value.classList.contains('delta-bad'))).toBe(true)
  expect(detail.textContent).toContain('추정 변경 갭 없음')
  expect(within(detail).getByText('수수료율 변경(예시)')).toBeTruthy()
  expect(within(detail).getByRole('link', { name: '이 칸 검토하기' }).getAttribute('href')).toContain(`/versions/${versionId(server, 'led-a', 3)}/gaps?sheet=`)
})

test('갭 목록에서 줄을 고르면 그 칸의 두 비교와 사유가 옆에 보이고, 소명이 없으면 없다고 적는다', async () => {
  renderApp('/gap-analysis')
  const list = await screen.findByRole('table', { name: '갭 목록' })

  fireEvent.click(within(list).getByRole('button', { name: 'ORG-B · 외주용역비 2026-04' }))

  const detail = screen.getByRole('region', { name: '선택한 갭' })
  expect(detail.textContent).toMatch(/계획\s?200/)
  expect(detail.textContent).toMatch(/직전 승인본\s?200/)
  expect(detail.textContent).toContain('△15천원')
  expect(detail.textContent).toContain('△7.5%')
  expect(within(detail).getByText('이 칸에 연결된 소명이 없습니다.')).toBeTruthy()
})

test('갭 분석은 비교 종류로 좁히고, 미정 조회용 비교 드롭다운은 숨긴다', async () => {
  renderApp('/gap-analysis')
  await screen.findByRole('table', { name: '갭 목록' })

  fireEvent.click(screen.getByRole('button', { name: '추정 변경' }))
  // 추정 변경 갭이 있는 칸은 ORG-A 2칸, ORG-B 1칸, ORG-C 1칸.
  await waitFor(() => expect(within(screen.getByRole('table', { name: '갭 목록' })).getAllByRole('row').filter((row) => row.querySelector('button[aria-pressed]'))).toHaveLength(4))
  expect(within(screen.getByRole('table', { name: '갭 목록' })).queryByRole('columnheader', { name: '계획 대비' })).toBeNull()

  // 전월·전분기·전년 대비는 BE 계산 규칙이 정해지지 않아(409 DECISION_REQUIRED) 드롭다운을 숨긴다(G-30).
  expect(screen.queryByLabelText('조회용 비교')).toBeNull()
})

test('사유 모아 보기는 사유마다 어느 갭에 붙었는지 금액과 함께 적는다', async () => {
  renderApp('/gap-analysis?view=reasons')

  const reasons = await screen.findByRole('table', { name: '사유 모아 보기' })
  const row = within(reasons).getByText('수수료율 변경(예시)').closest('tr')!
  expect(row.textContent).toContain('지급수수료 2026-05 +60')
  expect(within(row).getByText('+60').classList.contains('delta-bad')).toBe(true)
  expect(row.textContent).toContain('ORG-A v3')
})

test('갭 기준은 다음 회차부터 적용되도록 저장하고 잘못된 값은 막는다', async () => {
  const server = renderApp('/settings')
  const rate = await screen.findByLabelText('다음 회차부터 — 증감률(%)')

  fireEvent.change(rate, { target: { value: '-3' } })
  expect(screen.getByText('0보다 큰 숫자로 적으세요.')).toBeTruthy()
  expect((screen.getByRole('button', { name: '갭 기준 저장' }) as HTMLButtonElement).disabled).toBe(true)

  fireEvent.change(rate, { target: { value: '10' } })
  fireEvent.click(screen.getByRole('button', { name: '갭 기준 저장' }))

  expect(await screen.findByText(/다음 회차부터 적용됩니다/)).toBeTruthy()
  // 화면은 %로 받고 API에는 비율로 보낸다(10% → 0.1, API-GP-03).
  expect(server.db.policies.at(-1)?.gap_policy_rate_threshold).toBe('0.1')
  expect(server.db.policies[0].gap_policy_rate_threshold).toBeNull()
})

test('설정은 저장된 비율 기준을 %로, 금액 기준을 천원 단위로 보인다', async () => {
  const server = installMockServer()
  server.db.policies[0] = { ...server.db.policies[0], gap_policy_rate_threshold: '0.05', gap_policy_amount_threshold: '20000' }
  renderApp('/settings', 'u-p1', server)

  const current = within(await screen.findByRole('table', { name: '현재 갭 기준' }))
  expect(current.getAllByRole('rowheader').map((header) => header.textContent)).toEqual(['현재 회차', '증감률 기준', '금액 기준(천원)'])
  expect(current.getAllByRole('cell').map((cell) => cell.textContent)).toEqual(['2026년 11월', '5%', '20,000'])
  expect(screen.getByLabelText('다음 회차부터 — 금액(천원)')).toBeTruthy()
})

test('조직별 수신자는 미배정과 수신 꺼짐을 구분하고 조직 검색과 수신자 없음 필터를 제공한다', async () => {
  const server = installMockServer()
  server.db.memberships = server.db.memberships.filter((m) => m.organization_id !== 'org-d')
  renderApp('/settings?view=recipients', 'u-p1', server)

  const table = within(await screen.findByRole('table', { name: '조직별 Ping 수신자' }))
  const orgD = table.getByRole('rowheader', { name: /^ORG-D/ }).closest('tr')!
  expect(within(orgD).getAllByText('담당자 미지정')).toHaveLength(2)
  expect(within(orgD).queryByRole('checkbox')).toBeNull()

  fireEvent.click(table.getByRole('checkbox', { name: /담당자B1 Ping 수신/ }))
  fireEvent.click(table.getByRole('checkbox', { name: /담당자B2 Ping 수신/ }))

  const orgB = table.getByRole('rowheader', { name: /^ORG-B/ }).closest('tr')!
  expect(within(orgB).getByText('수신자 없음')).toBeTruthy()
  expect(within(orgB).getAllByRole('checkbox', { checked: false })).toHaveLength(2)
  expect(screen.getByText(/조직마다 한 명 이상 체크해야 저장할 수 있습니다/)).toBeTruthy()
  expect((screen.getByRole('button', { name: '수신자 저장' }) as HTMLButtonElement).disabled).toBe(true)

  fireEvent.click(screen.getByRole('button', { name: /수신자 없음/ }))
  expect(table.queryByRole('rowheader', { name: /^ORG-A/ })).toBeNull()
  fireEvent.change(screen.getByRole('searchbox', { name: '조직 검색' }), { target: { value: 'org-b' } })
  expect(table.getAllByRole('rowheader')).toHaveLength(1)
  expect(table.getByRole('rowheader', { name: /^ORG-B/ })).toBeTruthy()
})

test('변경 이력은 최신순 10건씩 보여주고 한국 날짜로 필터링한다', async () => {
  const server = installMockServer()
  const assignment = server.db.auditEvents[0]
  server.db.auditEvents = [
    ...Array.from({ length: 11 }, (_, day) => ({
      ...assignment,
      audit_event_id: `assignment-${day}`,
      audit_event_occurred_at: `2026-09-${String(day + 1).padStart(2, '0')}T15:00:00Z`,
    })),
  ]
  renderApp('/settings?view=history', 'u-p1', server)

  const table = within(await screen.findByRole('table', { name: '변경 이력' }))
  expect(table.getAllByRole('row')).toHaveLength(11)
  expect(table.getAllByRole('row')[1].textContent).toContain('2026-09-12 00:00')
  expect(table.getAllByRole('row')[1].textContent).toContain('담당자B1')
  fireEvent.click(screen.getByRole('button', { name: '다음' }))
  expect(table.getAllByRole('row')).toHaveLength(2)
  expect(table.getByText('2026-09-02 00:00')).toBeTruthy()

  fireEvent.change(screen.getByLabelText('시작일'), { target: { value: '2026-09-12' } })
  fireEvent.change(screen.getByLabelText('종료일'), { target: { value: '2026-09-12' } })
  expect(table.getAllByRole('row')).toHaveLength(2)
  expect(table.getByText('2026-09-12 00:00')).toBeTruthy()
})

test('조직별 수신자는 조직이 10곳을 넘어도 페이지를 나누지 않고 한 표에서 스크롤로 모두 본다', async () => {
  const server = installMockServer()
  const extra = Array.from({ length: 11 }, (_, i) => ({ ...server.db.orgs[0], organization_id: `org-x${i}`, organization_name: `ORG-X${i}` }))
  server.db.orgs.push(...extra)
  const originalSubmissions = api.submissions
  const submissions = vi.spyOn(api, 'submissions').mockImplementation(async (cycleId) => {
    const base = await originalSubmissions(cycleId)
    return [...base, ...extra.map((org) => ({ ...base[0], ledger: { ...base[0].ledger, organization_id: org.organization_id } }))]
  })
  try {
    renderApp('/settings?view=recipients', 'u-p1', server)

    const table = within(await screen.findByRole('table', { name: '조직별 Ping 수신자' }))
    await waitFor(() => expect(table.getAllByRole('rowheader')).toHaveLength(15))
    expect(screen.queryByRole('button', { name: '다음' })).toBeNull()
  } finally {
    submissions.mockRestore()
  }
})

test('조직별 수신자 표는 스크롤 영역 안에 있다', async () => {
  renderApp('/settings?view=recipients', 'u-p1')

  const table = await screen.findByRole('table', { name: '조직별 Ping 수신자' })
  expect(table.parentElement?.classList.contains('settings-recipient-wrap')).toBe(true)
})

test('변경 이력 기간은 한 줄 그룹으로 시작일 ~ 종료일을 보이고 빈 칸에는 각 이름을 적는다', async () => {
  renderApp('/settings?view=history', 'u-p1')

  const period = await screen.findByRole('group', { name: '기간' })
  expect(within(period).getByLabelText('시작일')).toBeTruthy()
  expect(within(period).getByLabelText('종료일')).toBeTruthy()
  expect(period.textContent).toContain('~')
  expect(within(period).getAllByText(/^(시작일|종료일)$/).map((node) => node.textContent)).toEqual(['시작일', '종료일'])
  expect(screen.queryByText('날짜 선택')).toBeNull()

  fireEvent.change(within(period).getByLabelText('시작일'), { target: { value: '2026-09-12' } })
  expect(within(period).getByRole('button', { name: '기간 초기화' })).toBeTruthy()
})

test('리마인드 칸을 비우면 그 키를 보내지 않아 그 리마인드를 끈다', async () => {
  const server = renderApp('/settings')

  fireEvent.change(await screen.findByLabelText('정산 마감 전(일)'), { target: { value: '' } })
  fireEvent.click(screen.getByRole('button', { name: '리마인드 저장' }))

  expect(await screen.findByText('리마인드를 저장했습니다.')).toBeTruthy()
  expect(server.db.policies.at(-1)?.gap_policy_ping_rules).toEqual({ remind_after_days: 5 })
  await waitFor(() => {
    const schedule = within(screen.getByRole('table', { name: '현재 리마인드 일정' }))
    expect(schedule.getAllByRole('cell').map((cell) => cell.textContent)).toEqual(['2026년 11월', '5일', '꺼짐'])
  })
})

test('리마인드 일수는 쉼표로 여러 개를 저장하고 다시 불러와 보인다(CELL-206)', async () => {
  const server = renderApp('/settings')

  fireEvent.change(await screen.findByLabelText('Ping 이후(일)'), { target: { value: '7, 3' } })
  fireEvent.change(screen.getByLabelText('정산 마감 전(일)'), { target: { value: '5' } })
  fireEvent.click(screen.getByRole('button', { name: '리마인드 저장' }))

  expect(await screen.findByText('리마인드를 저장했습니다.')).toBeTruthy()
  // 여러 개는 목록으로, 하나는 기존처럼 정수로 보낸다.
  expect(server.db.policies.at(-1)?.gap_policy_ping_rules).toEqual({ remind_after_days: [3, 7], remind_before_due_days: 5 })
  await waitFor(() => expect((screen.getByLabelText('Ping 이후(일)') as HTMLInputElement).value).toBe('3, 7'))
  await waitFor(() => {
    const schedule = within(screen.getByRole('table', { name: '현재 리마인드 일정' }))
    expect(schedule.getAllByRole('cell').map((cell) => cell.textContent)).toEqual(['2026년 11월', '3일·7일', '5일'])
  })
})

test('서버에 목록으로 저장된 리마인드 일수를 입력란과 현재 값에 보인다', async () => {
  const server = renderApp('/settings')
  server.db.policies = server.db.policies.map((p) => ({ ...p, gap_policy_ping_rules: { remind_after_days: [2, 4], remind_before_due_days: [1, 3, 10] } }))

  const schedule = within(await screen.findByRole('table', { name: '현재 리마인드 일정' }))
  expect(schedule.getAllByRole('rowheader').map((header) => header.textContent)).toEqual(['현재 회차', 'Ping 이후', '정산 마감 전'])
  expect(schedule.getAllByRole('cell').map((cell) => cell.textContent)).toEqual(['2026년 11월', '2일·4일', '1일·3일·10일'])
  expect((screen.getByLabelText('정산 마감 전(일)') as HTMLInputElement).value).toBe('1, 3, 10')
})

test('리마인드 일수는 0~60 정수를 중복 없이 7개까지만 저장할 수 있다', async () => {
  renderApp('/settings')
  const input = await screen.findByLabelText('Ping 이후(일)')
  const save = screen.getByRole('button', { name: '리마인드 저장' }) as HTMLButtonElement
  const saveEnabled = (value: string) => { fireEvent.change(input, { target: { value } }); return !save.disabled }

  expect(saveEnabled('1.5')).toBe(false)
  expect(saveEnabled('3, 3')).toBe(false)
  expect(saveEnabled('61')).toBe(false)
  expect(saveEnabled('1,2,3,4,5,6,7,8')).toBe(false)
  expect(screen.getByRole('alert').textContent).toContain('7개')
  expect(saveEnabled('0')).toBe(true)
  expect(saveEnabled('1,2,3,4,5,6,7')).toBe(true)
  expect(saveEnabled('')).toBe(true)
})

test('갭 기준은 두 칸을 모두 비우면 저장할 수 없다', async () => {
  renderApp('/settings')
  const save = await screen.findByRole('button', { name: '갭 기준 저장' }) as HTMLButtonElement
  expect(save.disabled).toBe(true)
  fireEvent.change(screen.getByLabelText('다음 회차부터 — 금액(천원)'), { target: { value: '100' } })
  expect(save.disabled).toBe(false)
})

test('검증 결과는 비율을 분자·분모와 함께 보인다', async () => {
  renderApp('/validation')

  expect(await screen.findByRole('rowheader', { name: '인식률' })).toBeTruthy()
  expect(within(rowOf('인식률')).getByText('96.0%')).toBeTruthy()
  expect(within(rowOf('인식률')).getByText('480')).toBeTruthy()
  expect(within(rowOf('인식률')).getByText('측정')).toBeTruthy()
})

test('검증 결과는 사례 없음·미측정을 비율과 구분해 상태와 설명으로 보인다', async () => {
  renderApp('/validation')

  const row = rowOf(await screen.findByRole('rowheader', { name: '음수 변환 정확도' }).then((el) => el.textContent!))
  expect(within(row).getByText('사례 없음')).toBeTruthy()
  expect(within(row).getByText('이 세트에는 음수 표기 칸이 없습니다.')).toBeTruthy()
})

test('검증 결과는 측정한 파일별로 묶고 그 안에서 최신 측정부터 이력으로 보인다', async () => {
  const server = installMockServer()
  const [first] = server.db.metrics
  server.db.metrics = [
    ...server.db.metrics,
    { ...first, ratio: '0.9', numerator: 450, measured_at: '2026-11-01T02:00:00Z' },
    { ...first, dataset_id: '합성 세트 S2', document_version_id: null, measured_at: '2026-11-02T02:00:00Z' },
  ]
  renderApp('/validation', 'u-p1', server)

  const s1 = await screen.findByRole('region', { name: '합성 세트 S1' })
  expect(within(s1).getByRole('link', { name: '측정한 파일 열기' }).getAttribute('href')).toBe(`/versions/${first.document_version_id}/recognition`)
  const history = within(s1).getAllByRole('rowheader', { name: '인식률' }).map((cell) => cell.closest('tr')!)
  expect(history).toHaveLength(2)
  expect(within(history[0]).getByText('96.0%')).toBeTruthy()
  expect(within(history[1]).getByText('90.0%')).toBeTruthy()

  const s2 = screen.getByRole('region', { name: '합성 세트 S2' })
  expect(within(s2).getByText('파일 미연결')).toBeTruthy()
})

test('조직 담당자가 경영기획 화면 주소로 들어오면 막는다', async () => {
  renderApp('/aggregates', 'u-a1')

  expect(await screen.findByText('볼 수 없는 화면입니다')).toBeTruthy()
})

test('없는 주소는 없는 화면이라고 알린다', async () => {
  renderApp('/nowhere')
  expect(await screen.findByText('없는 화면입니다')).toBeTruthy()
})

test('로그인하지 않았으면 로그인 화면을 보인다', async () => {
  renderApp('/', 'nobody')

  expect(await screen.findByText('로그인이 필요합니다')).toBeTruthy()
})

test('Google로 로그인은 백엔드의 로그인 시작 주소로 간다', async () => {
  installMockServer()
  localStorage.setItem(MOCK_USER_KEY, 'nobody')
  render(<SessionProvider><p>업무 화면</p></SessionProvider>)

  expect((await screen.findByRole('link', { name: 'Google로 로그인' })).getAttribute('href')).toBe('/api/v1/auth/google?return_to=%2F')
  expect(screen.queryByLabelText('목 사용자 전환')).toBeNull()
})

test('화면 테마를 바꾸면 저장되고 문서에 적용된다', async () => {
  renderApp('/validation')

  fireEvent.click(await screen.findByRole('button', { name: '다크' }))
  expect(document.documentElement.dataset.theme).toBe('dark')
  expect(localStorage.getItem('cellsure.theme')).toBe('dark')

  fireEvent.click(screen.getByRole('button', { name: '시스템 설정' }))
  expect(document.documentElement.dataset.theme).toBeUndefined()
  expect(localStorage.getItem('cellsure.theme')).toBeNull()
})

test('제출 현황을 조직, 소명 단계, 검색어로 좁히고 책임 정·부를 함께 본다', async () => {
  renderApp('/submissions')
  await screen.findByRole('rowheader', { name: /ORG-D/ })
  expect(within(rowOf('ORG-A')).getByText('정 담당자A1 · 부 담당자A2')).toBeTruthy()

  select('조직', 'org-b')
  expect(screen.queryByRole('rowheader', { name: /ORG-A/ })).toBeNull()
  expect(screen.getByRole('rowheader', { name: /ORG-B/ })).toBeTruthy()

  select('조직', '')
  select('소명', '소명 전')
  expect(screen.getAllByRole('rowheader').map((row) => row.textContent?.slice(0, 5))).toEqual(['ORG-A'])

  select('소명', '')
  fireEvent.change(screen.getByLabelText('검색'), { target: { value: '담당자c' } })
  expect(screen.getAllByRole('rowheader').map((row) => row.textContent?.slice(0, 5))).toEqual(['ORG-C'])

  fireEvent.change(screen.getByLabelText('검색'), { target: { value: '없는 조직' } })
  expect(screen.getByText('조건에 맞는 제출이 없습니다')).toBeTruthy()
})

test('원장별 누계는 이번 회차 승인과 사용한 버전을 근거 열에 표시한다', async () => {
  renderApp('/aggregates')
  const ledgers = within(await screen.findByRole('table', { name: '원장별 누계' }))
  const ledger = ledgers.getByRole('rowheader', { name: 'ORG-C_2026' })

  expect(within(ledger.closest('tr')!).getByText('이번 회차 승인')).toBeTruthy()
  expect(ledgers.getByRole('columnheader', { name: '반영 근거' })).toBeTruthy()
})

test('사용자 권한 모달은 대상과 저장을 함께 보여주고 한 조직을 중복 배정하지 않는다', async () => {
  const server = installMockServer()
  server.db.memberships = server.db.memberships.filter((member) => member.organization_id !== 'org-d')
  renderApp('/users', 'u-p1', server)
  const dialog = await openAssign('신규 사용자1')
  const scope = within(dialog)
  expect(scope.getByRole('heading', { name: '신규 사용자1 권한 지정' })).toBeTruthy()
  expect(scope.queryByRole('button', { name: '다음' })).toBeNull()

  fireEvent.click(scope.getByRole('radio', { name: '조직 담당자' }))
  const org = scope.getByRole('radio', { name: 'ORG-D' })
  fireEvent.click(org)
  fireEvent.click(org)
  fireEvent.click(org)
  const responsibility = within(scope.getByRole('radiogroup', { name: 'ORG-D 책임 구분' }))
  fireEvent.click(responsibility.getByRole('radio', { name: '부' }))
  expect((responsibility.getByRole('radio', { name: '정' }) as HTMLInputElement).checked).toBe(false)
  assignSave(dialog)

  expect(await screen.findByText('신규 사용자1의 역할과 담당 조직을 저장했습니다.')).toBeTruthy()
  expect(server.db.memberships.filter((member) => member.app_user_id === 'u-n1')).toEqual([
    expect.objectContaining({ organization_id: 'org-d', organization_member_responsibility: 'BACKUP' }),
  ])
})

test('경영기획이 역할 미지정 사용자에게 역할과 담당 조직을 지정한다', async () => {
  const server = installMockServer()
  server.db.memberships = server.db.memberships.filter((member) => member.app_user_id !== 'u-d2')
  renderApp('/users', 'u-p1', server)

  const newUser = await screen.findByRole('button', { name: '신규 사용자1' })
  expect(screen.getAllByRole('rowheader')[0].contains(newUser)).toBe(true)
  const dialog = await openAssign('신규 사용자1')
  fireEvent.click(within(dialog).getByRole('radio', { name: '조직 담당자' }))
  fireEvent.click(within(dialog).getByRole('radio', { name: 'ORG-D' }))
  fireEvent.click(within(within(dialog).getByRole('radiogroup', { name: 'ORG-D 책임 구분' })).getByRole('radio', { name: '부' }))
  assignSave(dialog)

  expect(await screen.findByText('신규 사용자1의 역할과 담당 조직을 저장했습니다.')).toBeTruthy()
  expect(server.db.users.find((u) => u.app_user_id === 'u-n1')?.app_user_role).toBe('ORG_MEMBER')
  expect(server.db.memberships.find((m) => m.app_user_id === 'u-n1')).toMatchObject({ organization_id: 'org-d', organization_member_responsibility: 'BACKUP' })
  await waitFor(() => expect(within(rowOf('신규 사용자1')).getByText('ORG-D (책임 부)')).toBeTruthy())

  // 다른 화면도 새로 고치지 않고 바뀐 배정을 안다.
  fireEvent.click(screen.getByRole('link', { name: '제출 현황' }))
  expect(await screen.findByText('정 담당자D1 · 부 신규 사용자1')).toBeTruthy()
})

test('사용자 관리에서 담당 조직을 해제하면 목록에서 빠진다', async () => {
  const server = renderApp('/users')

  const released = await openAssign('담당자A2')
  fireEvent.click(within(released).getByRole('radio', { name: '미지정' }))
  assignSave(released)

  expect(await screen.findByText('담당자A2의 역할과 담당 조직을 저장했습니다.')).toBeTruthy()
  expect(server.db.memberships.find((m) => m.app_user_id === 'u-a2')?.organization_member_active).toBe(false)
})

test('배정 변경이 409면 서버 안내를 그대로 표시하고 바꾼 입력을 유지한다', async () => {
  const server = installMockServer()
  server.db.memberships = server.db.memberships.filter((member) => member.app_user_id !== 'u-a2')
  renderApp('/users', 'u-p1', server)
  const message = '변경하면 조직 ‘ORG-A’의 활성 정(PRIMARY) 담당자가 0명이 됩니다. 새 담당자를 먼저 지정해 주세요.'
  const mockFetch = globalThis.fetch
  const conflict = vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
    if (init?.method === 'PUT' && String(input).endsWith('/assignment')) {
      return Promise.resolve(Response.json({ error: { code: 'CONFLICT', message } }, { status: 409 }))
    }
    return mockFetch(input, init)
  })
  try {
    const dialog = await openAssign('담당자A1')
    fireEvent.click(within(within(dialog).getByRole('radiogroup', { name: 'ORG-A 책임 구분' })).getByRole('radio', { name: '부' }))
    assignSave(dialog)

    expect((await within(dialog).findByRole('alert')).textContent).toBe(message)
    expect(within(within(dialog).getByRole('radiogroup', { name: 'ORG-A 책임 구분' })).getByRole<HTMLInputElement>('radio', { name: '부' }).checked).toBe(true)
    expect(within(rowOf('담당자A1')).getByText('ORG-A (책임 정)')).toBeTruthy()
  } finally {
    conflict.mockRestore()
  }
})

test('경영기획이 역할 미지정 사용자를 확인 뒤 삭제한다', async () => {
  const server = renderApp('/users')

  const assigned = await openAssign('담당자A1')
  expect(within(assigned).queryByRole('button', { name: '사용자 삭제' })).toBeNull()
  fireEvent.click(within(assigned).getByRole('button', { name: '취소' }))
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  const dialog = await openAssign('신규 사용자1')
  fireEvent.click(within(dialog).getByRole('button', { name: '사용자 삭제' }))
  fireEvent.click(within(screen.getByRole('dialog', { name: '사용자를 삭제할까요?' })).getByRole('button', { name: '삭제' }))

  expect(await screen.findByText('신규 사용자1을 삭제했습니다.')).toBeTruthy()
  expect(server.db.users.some((u) => u.app_user_id === 'u-n1')).toBe(false)
  await waitFor(() => expect(screen.queryByRole('button', { name: '신규 사용자1' })).toBeNull())
})

test('사용자 삭제가 409면 서버 안내를 그대로 표시한다', async () => {
  renderApp('/users')
  const message = '다른 기록이 이 사용자를 참조해 삭제할 수 없습니다.'
  const mockFetch = globalThis.fetch
  const conflict = vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
    if (init?.method === 'DELETE') return Promise.resolve(Response.json({ error: { code: 'CONFLICT', message } }, { status: 409 }))
    return mockFetch(input, init)
  })
  try {
    const dialog = await openAssign('신규 사용자1')
    fireEvent.click(within(dialog).getByRole('button', { name: '사용자 삭제' }))
    const confirm = screen.getByRole('dialog', { name: '사용자를 삭제할까요?' })
    fireEvent.click(within(confirm).getByRole('button', { name: '삭제' }))

    expect((await within(confirm).findByRole('alert')).textContent).toBe(message)
    expect(screen.getByRole('dialog', { name: '신규 사용자1 권한 지정' })).toBeTruthy()
  } finally {
    conflict.mockRestore()
  }
})

test('조직 담당자는 사용자 관리를 볼 수 없다', async () => {
  renderApp('/users', 'u-a1')

  expect(await screen.findByText('볼 수 없는 화면입니다')).toBeTruthy()
  expect(screen.queryByRole('link', { name: '사용자 관리' })).toBeNull()
})

test('운영 환경에서도 조직 담당자가 Agent 화면을 열 수 있다', async () => {
  vi.stubEnv('DEV', false)
  try {
    renderApp('/agent', 'u-a1')
    expect(await screen.findByRole('heading', { name: 'Agent' })).toBeTruthy()
  } finally {
    vi.unstubAllEnvs()
  }
})

test('역할이 지정되지 않은 계정은 대기 안내만 보고 자료를 보지 못한다', async () => {
  renderApp('/submissions', 'u-n1')

  expect(await screen.findByText('역할 지정을 기다리고 있습니다')).toBeTruthy()
  expect(screen.queryByRole('link', { name: '제출 현황' })).toBeNull()
})

test('경영기획은 자기 역할을 바꿀 수 있고 최소 인원 409 거부는 서버 메시지를 보여 준다', async () => {
  const server = renderApp('/users')

  const self = await openAssign('경영기획 담당자1')
  const orgRadio = within(self).getByRole('radio', { name: '조직 담당자' }) as HTMLInputElement
  expect(orgRadio.disabled).toBe(false)
  expect(screen.queryByText(/자기 역할은 스스로 바꿀 수 없습니다/)).toBeNull()

  // 활성 경영기획이 2명뿐이면 자기 역할 변경이 409로 거부되고 서버 메시지를 그대로 보인다.
  fireEvent.click(orgRadio)
  assignSave(self)
  expect((await within(self).findByRole('alert')).textContent).toMatch(/경영기획.*2명/)
  fireEvent.click(within(self).getByRole('button', { name: '취소' }))
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())

  // 다른 경영기획을 추가해 3명이 되면 자기 역할을 조직 담당자로 바꿀 수 있다.
  const other = await openAssign('신규 사용자1')
  fireEvent.click(within(other).getByRole('radio', { name: '경영기획' }))
  assignSave(other)
  expect(await screen.findByText('신규 사용자1의 역할과 담당 조직을 저장했습니다.')).toBeTruthy()

  const again = await openAssign('경영기획 담당자1')
  fireEvent.click(within(again).getByRole('radio', { name: '조직 담당자' }))
  assignSave(again)
  await waitFor(() => expect(server.db.users.find((u) => u.app_user_id === 'u-p1')?.app_user_role).toBe('ORG_MEMBER'))
})

test('조직의 마지막 활성 책임 정을 해제하려 하면 서버 409 메시지를 그대로 보여 준다', async () => {
  renderApp('/users')

  const dialog = await openAssign('담당자A1')
  fireEvent.click(within(dialog).getByRole('radio', { name: '미지정' }))
  assignSave(dialog)

  expect((await within(dialog).findByRole('alert')).textContent).toMatch(/책임 정/)
})

test('조직의 마지막 활성 책임 부는 해제해도 저장된다(부는 필수가 아니다)', async () => {
  renderApp('/users')

  const dialog = await openAssign('담당자A2')
  fireEvent.click(within(dialog).getByRole('radio', { name: '미지정' }))
  assignSave(dialog)

  expect(await screen.findByText('담당자A2의 역할과 담당 조직을 저장했습니다.')).toBeTruthy()
})

test('쓰는 도중 로그인이 풀리면 다시 로그인하라고 알린다', async () => {
  renderApp('/validation')
  await screen.findByRole('rowheader', { name: '인식률' })

  localStorage.setItem('cellsure.mock.user', '')
  fireEvent.click(screen.getByRole('link', { name: /제출 현황/ }))

  expect(await screen.findByText('로그인이 풀렸습니다')).toBeTruthy()
  expect(screen.getByRole('link', { name: '다시 로그인' }).getAttribute('href')).toBe('/api/v1/auth/google')
})

test('처음 온 사람은 사용 안내를 서비스 소개부터 한 단계씩 넘기며 내 역할의 순서와 용어를 읽는다', async () => {
  renderApp('/', 'u-a1', undefined, true)

  expect(await screen.findByRole('heading', { level: 3, name: /엑셀의 숫자가 어디서 왔고/ })).toBeTruthy()
  expect(screen.getByText(/담당자A1님은 조직 담당자입니다. ORG-A의 파일을 올리고 소명을 씁니다/)).toBeTruthy()
  expect(screen.queryByRole('heading', { level: 4, name: '회신 엑셀 올리기' })).toBeNull()
  expect(screen.queryByRole('button', { name: '완료' })).toBeNull()

  fireEvent.click(screen.getByRole('button', { name: '다음' }))
  expect(screen.getByRole('heading', { level: 3, name: /내가 할 일/ })).toBeTruthy()
  expect(screen.getAllByRole('heading', { level: 4 }).map((h) => h.textContent)).toEqual(['회신 엑셀 올리기', '읽힌 숫자 확인하기', '달라진 칸에 소명 쓰기', '검토 요청하기'])
  expect(screen.getByText(/기준 초과 갭이 있으면 소명 전이 됩니다/)).toBeTruthy()
  expect(screen.getByText(/검토 큐로 갑니다/)).toBeTruthy()

  fireEvent.click(screen.getByRole('button', { name: '다음' }))
  expect(screen.getByRole('heading', { level: 3, name: /화면 읽는 법/ })).toBeTruthy()
  expect(screen.getByLabelText('격자 표식')).toBeTruthy()

  fireEvent.click(screen.getByRole('button', { name: '다음' }))
  expect(screen.getByRole('heading', { level: 3, name: '용어' })).toBeTruthy()
  expect(screen.getByText('소명 전').closest('div')?.textContent).toContain('기준 초과 갭')
  expect(screen.getByText('검토 큐').closest('div')?.textContent).toContain('승인·반려')
  expect(screen.getByText('Contingency').closest('div')?.textContent).toContain('전사 조정 금액')
  expect(screen.queryByRole('button', { name: '다음' })).toBeNull()

  const guide = screen.getByRole('dialog', { name: '사용 안내' })
  const [back, done] = within(guide).getAllByRole('button').slice(-2)
  expect(back.textContent).toBe('이전')
  expect(done.className).toContain('primary')
  fireEvent.click(done)
  expect(await screen.findByRole('heading', { level: 1, name: '업무 홈' })).toBeTruthy()
  expect(localStorage.getItem('cellsure.onboarded')).toBe('1')
})

test('사용 안내는 이전 단계로 돌아가고, 단계 표시를 눌러 바로 건너간다', async () => {
  renderApp('/welcome')
  await screen.findByRole('heading', { level: 3, name: /엑셀의 숫자가 어디서 왔고/ })
  expect(screen.queryByRole('button', { name: '이전' })).toBeNull()

  fireEvent.click(screen.getByRole('button', { name: '다음' }))
  fireEvent.click(screen.getByRole('button', { name: '이전' }))
  expect(screen.getByRole('heading', { level: 3, name: /엑셀의 숫자가 어디서 왔고/ })).toBeTruthy()

  fireEvent.click(within(screen.getByRole('list', { name: '사용 안내 단계' })).getByRole('button', { name: /용어/ }))
  expect(screen.getByRole('heading', { level: 3, name: '용어' })).toBeTruthy()
})

test('경영기획의 사용 안내는 검토와 전사 집계 순서를 보인다', async () => {
  renderApp('/welcome')
  await screen.findByRole('heading', { level: 3, name: /엑셀의 숫자가 어디서 왔고/ })

  fireEvent.click(screen.getByRole('button', { name: '다음' }))

  expect(screen.getByRole('heading', { level: 4, name: '갭과 소명 검토하기' })).toBeTruthy()
  expect(screen.getByText(/검토 큐에 들어온 제출과 소명 전인 조직/)).toBeTruthy()
  expect(screen.getByRole('link', { name: '전사 집계 열기 →' }).getAttribute('href')).toBe('/aggregates')
})

test('공통 상단 바는 경로와 회차 배지를 숨기고 전사 집계 본문은 누계 기준월을 표시한다', async () => {
  renderApp('/aggregates')
  await screen.findByRole('rowheader', { name: 'ORG-A_2026' })

  const link = screen.getByRole('link', { name: '전사 집계', description: '승인분 합계와 Contingency' })
  expect(link.getAttribute('aria-current')).toBe('page')
  const topBar = screen.getByRole('banner')
  expect(topBar.textContent).not.toContain('경영기획/전사 집계')
  expect(topBar.textContent).not.toContain('2026년 11월 회차')
  expect(within(topBar).getByRole('button', { name: '사용 안내' })).toBeTruthy()
  expect(screen.getByRole('combobox', { name: '누계 기준월' })).toHaveProperty('value', '11')
  expect(screen.getByRole('heading', { level: 1, name: '전사 집계' }).closest('.page-head')!.textContent).toBe('전사 집계')
})

test('경영기획 제출 현황의 검토와 반려 필터는 상태가 바뀌어도 유지된다', async () => {
  const server = installMockServer()
  addReviewEvent(server.db, { versionId: versionId(server, 'led-a', 3), action: REVIEW_ACTION.SUBMIT, toStatus: WORKFLOW.PENDING, actorId: 'u-a1', at: '2026-11-08T12:00:00+09:00' })
  const rejected = server.db.versions.findLast((version) => version.ledger_id === 'led-b')!
  addReviewEvent(server.db, { versionId: rejected.document_version_id, action: REVIEW_ACTION.APPROVE, toStatus: WORKFLOW.APPROVED, actorId: 'u-p1', at: '2026-11-08T12:01:00+09:00' })
  server.db.targets = [...server.db.targets].reverse()
  renderApp('/submissions', 'u-p1', server)

  const filters = await screen.findByRole('group', { name: '상태로 좁히기' })
  expect(within(filters).getAllByRole('button').slice(0, 4).map((button) => button.textContent))
    .toEqual(['전체 4', '검토 1', '반려 0', '미제출 1'])
  expect(within(filters).queryByRole('button', { name: /내 차례|검토 가능/ })).toBeNull()
  expect(screen.queryByRole('group', { name: '소명 연결' })).toBeNull()
  expect(within(rowOf('ORG-A')).getByText('검토 요청됨 · 경영기획 차례')).toBeTruthy()
  expect(screen.getAllByRole('rowheader')[0].textContent).toBe('ORG-A')
  // 표 안의 내 차례 단추는 옅은 채움이다. 진한 채움은 화면의 주 동작 하나에만 쓴다.
  expect(within(rowOf('ORG-A')).getByRole('link', { name: '검토하기' }).className).toContain('tonal')
  fireEvent.click(screen.getByRole('button', { name: '검토 1' }))
  expect(screen.getAllByRole('rowheader').map((row) => row.textContent)).toEqual(['ORG-A'])

  addReviewEvent(server.db, { versionId: versionId(server, 'led-a', 3), action: REVIEW_ACTION.REJECT, toStatus: WORKFLOW.REJECTED, actorId: 'u-p1', at: '2026-11-08T13:00:00+09:00', comment: '시험 반려' })
  fireEvent.click(screen.getByRole('button', { name: '제출 현황 새로 고침' }))
  expect(await screen.findByRole('button', { name: '검토 0', pressed: true })).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: '반려 1' }))
  expect(screen.getAllByRole('rowheader').map((row) => row.textContent)).toEqual(['ORG-A'])
  expect(within(rowOf('ORG-A')).getByText('반려 · 조직 차례')).toBeTruthy()
})

test('화면 찾기를 제거하고 상단의 사용 안내 단추에서 모달을 다시 연다', async () => {
  renderApp('/validation')
  const banner = await screen.findByRole('banner')
  expect(within(banner).queryByRole('button', { name: /화면 찾기/ })).toBeNull()
  fireEvent.click(within(banner).getByRole('button', { name: '사용 안내' }))
  const guide = await screen.findByRole('dialog', { name: '사용 안내' })
  expect(screen.getByTestId('location').textContent).toBe('/validation')
  fireEvent.click(within(guide).getByRole('button', { name: '닫기' }))
  expect(screen.queryByRole('dialog')).toBeNull()
})

test('전사 집계는 월마다 어느 조직이 얼마를 차지하는지 구성 막대로도 보인다', async () => {
  renderApp('/aggregates')
  const detail = await screen.findByRole('button', { name: '전사 월별 상세' })
  expect(screen.queryByRole('img', { name: /^2026-04 조직별 구성/ })).toBeNull()
  fireEvent.click(detail)

  expect(screen.getByRole('img', { name: '2026-04 조직별 구성: ORG-A 100, ORG-B 200, ORG-C 340' })).toBeTruthy()
  expect(screen.getByText(/집계 반영 원장 3\/4건/)).toBeTruthy()
  const company = screen.getByRole('heading', { name: '전사 누계' })
  const orgs = screen.getByRole('heading', { name: '조직별 누계' })
  expect(company.compareDocumentPosition(orgs) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
})

test('제출 현황은 소명 전과 검토 큐(요청됨·기준 초과 갭 0건)에 따라 표시와 동작, Ping 노출을 나눈다', async () => {
  const server = installMockServer()
  const makeGap = (id: string, cellId: string, exceeds: boolean): GapCell => ({
    gap_cell_id: id, gap_comparison_id: 'cmp-1', baseline_cell_value_id: 'base-1', current_cell_value_id: cellId,
    gap_cell_match_key: id, gap_cell_change_kind: 'CHANGED', gap_cell_delta_value: '10', gap_cell_delta_rate: '0.1', gap_cell_exceeds_threshold: exceeds,
  })
  const makePending = (index: number, options: { gaps: GapCell[]; linkedGapIds?: string[]; requested?: boolean }): Submission => {
    const target = server.db.targets[index]
    const ledger = server.db.ledgers.find((l) => l.ledger_id === target.ledger_id)!
    const versionIdValue = `ver-stage-${index}`
    return {
      target,
      ledger,
      versions: [{
        document_version_id: versionIdValue, ledger_id: ledger.ledger_id, file_asset_id: 'file-1', cycle_target_id: target.cycle_target_id,
        document_version_version_no: 2, comparison_baseline_review_event_id: null, document_version_upload_comment: '', document_version_actual_through_month: 8,
        document_version_workflow_status: WORKFLOW.PENDING, app_user_id: 'u-a1', document_version_created_at: '2026-11-08T09:00:00+09:00',
        previous_document_version_id: null, superseded_by_document_version_id: null, plan_baseline_review_event_id: null,
        document_version_updated_at: '2026-11-08T09:00:00+09:00', document_version_row_version: 1,
      }],
      review_events: options.requested ? [{
        review_event_id: `ev-${index}`, document_version_id: versionIdValue, parse_run_id: null, review_event_action: REVIEW_ACTION.SUBMIT,
        review_event_from_status: WORKFLOW.PENDING, review_event_to_status: WORKFLOW.PENDING, previous_approval_review_event_id: null,
        revoked_review_event_id: null, review_event_review_comment: null, app_user_id: 'u-a1', review_event_acted_at: '2026-11-08T10:00:00+09:00',
      }] : [],
      reasons: (options.linkedGapIds?.length ?? 0) > 0 ? [{
        reason: { gap_reason_id: `r-${index}`, document_version_id: versionIdValue, app_user_id: 'u-a1', gap_reason_created_at: '2026-11-08T09:30:00+09:00' },
        revisions: [],
        links: options.linkedGapIds!.map((gap_cell_id, i) => ({ reason_gap_id: `rg-${index}-${i}`, reason_revision_id: `rr-${index}`, gap_cell_id })),
        account_amounts: [],
      }] : [],
      gaps: options.gaps,
      notifications: [],
    }
  }
  const rows = [
    // ORG-A: 소명 전 + 기준 초과 갭 미연결 1건 → Ping 노출
    makePending(0, { gaps: [makeGap('g-a1', 'c-a1', true)] }),
    // ORG-B: 소명 전 + 기준 초과 갭은 연결됨, 기준 미만 갭만 미연결 → Ping 숨김(exceedingCells 기준)
    makePending(1, { gaps: [makeGap('g-b1', 'c-b1', true), makeGap('g-b2', 'c-b2', false)], linkedGapIds: ['g-b1'] }),
    // ORG-C: 검토 큐(검토 요청됨)
    makePending(2, { gaps: [makeGap('g-c1', 'c-c1', true)], linkedGapIds: ['g-c1'], requested: true }),
    // ORG-D: 검토 큐(기준 초과 갭 0건 — 요청 없이 바로 큐 진입)
    makePending(3, { gaps: [makeGap('g-d1', 'c-d1', false)] }),
  ]
  const spy = vi.spyOn(api, 'submissions').mockResolvedValue(rows)
  try {
    const view = renderApp('/submissions', 'u-p1', server)
    await screen.findByRole('rowheader', { name: 'ORG-A' })

    expect(within(rowOf('ORG-A')).getByText('소명 필요 · 조직 차례')).toBeTruthy()
    expect(within(rowOf('ORG-A')).getByRole('link', { name: '갭·소명 보기' })).toBeTruthy()
    expect(within(rowOf('ORG-A')).getByRole('button', { name: '소명 요청 Ping' })).toBeTruthy()

    expect(within(rowOf('ORG-B')).getByText('소명 필요 · 조직 차례')).toBeTruthy()
    expect(within(rowOf('ORG-B')).getByRole('link', { name: '갭·소명 보기' })).toBeTruthy()
    expect(within(rowOf('ORG-B')).queryByRole('button', { name: '소명 요청 Ping' })).toBeNull()

    expect(within(rowOf('ORG-C')).getByText('검토 요청됨 · 경영기획 차례')).toBeTruthy()
    expect(within(rowOf('ORG-C')).getByRole('link', { name: '검토하기' }).className).toContain('tonal')

    expect(within(rowOf('ORG-D')).getByText('검토 가능 · 경영기획 차례')).toBeTruthy()
    expect(within(rowOf('ORG-D')).getByRole('link', { name: '검토하기' }).className).toContain('tonal')

    select('소명', '검토 큐')
    expect(screen.getAllByRole('rowheader').map((r) => r.textContent)).toEqual(['ORG-C', 'ORG-D'])

    select('소명', '소명 전')
    expect(screen.getAllByRole('rowheader').map((r) => r.textContent)).toEqual(['ORG-A', 'ORG-B'])

    // 조직 담당자 시점: 소명 전이면 소명 작성(tonal), 검토 큐면 갭·소명 보기(일반 btn)
    document.body.innerHTML = ''
    spy.mockResolvedValueOnce([rows[0]])
    renderApp('/submissions', 'u-a1', view)
    const writeLink = await screen.findByRole('link', { name: '소명 작성' })
    expect(writeLink.className).toContain('tonal')

    document.body.innerHTML = ''
    spy.mockResolvedValueOnce([rows[3]])
    renderApp('/submissions', 'u-d1', view)
    const openLink = await screen.findByRole('link', { name: '갭·소명 보기' })
    expect(openLink.className).not.toContain('tonal')
  } finally {
    spy.mockRestore()
  }
})

test('승인본 내보내기는 고른 승인본 하나만 보낸다(여러 건은 BE가 D-07 결정 전까지 받지 않는다)', async () => {
  const server = installMockServer()
  const exportXlsx = vi.spyOn(api, 'exportXlsx').mockResolvedValue(new Blob(['x']))
  const create = vi.fn(() => 'blob:x')
  Object.assign(URL, { createObjectURL: create, revokeObjectURL: vi.fn() })
  try {
    renderApp('/aggregates', 'u-p1', server)
    const choice = await screen.findByRole('combobox', { name: '내보낼 승인본' })
    const options = within(choice).getAllByRole('option')
    expect(options.length).toBeGreaterThan(1)

    fireEvent.change(choice, { target: { value: options[1].getAttribute('value') } })
    fireEvent.click(screen.getByRole('button', { name: '.xlsx 내보내기' }))

    await waitFor(() => expect(exportXlsx).toHaveBeenCalledWith({ review_event_ids: [options[1].getAttribute('value')] }))
  } finally {
    exportXlsx.mockRestore()
  }
})

test('연결 합산은 연결 응답의 계정으로 따로 골라 금액을 보인다(전사 집계 계정과 키가 달라도)', async () => {
  const server = installMockServer()
  const original = api.consolidated
  const spy = vi.spyOn(api, 'consolidated').mockImplementation(async (cycleId) => {
    const data = await original(cycleId)
    return { ...data, values: data.values.map((v) => ({ ...v, account_key: v.account_key == null ? null : `연결-${v.account_key}` })) }
  })
  try {
    renderApp('/aggregates', 'u-p1', server)
    const section = (await screen.findByRole('heading', { name: '연결 합산' })).closest('section')!
    const choice = within(section).getByRole('combobox', { name: '연결 계정' })
    expect((choice as HTMLSelectElement).value).toMatch(/^연결-/)
    const total = within(section).getByText('연결 합산 (내부거래 소거 전)').closest('tr')!
    expect([...total.querySelectorAll('td')].some((td) => td.textContent !== '' && td.textContent !== '—')).toBe(true)
  } finally {
    spy.mockRestore()
  }
})
