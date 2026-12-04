import { cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { ApiError } from '../../api/client'
import { addReviewEvent, addVersion, specsOf } from '../../api/mock/db'
import { installMockServer, type MockServer } from '../../api/mock/server'
import { MOCK_USER_KEY } from '../../api/mock/shared'
import { api } from '../../api/endpoints'
import { REVIEW_ACTION, WORKFLOW } from '../../domain/codes'
import { unexplainedGapIds } from '../../domain/reviewStage'
import { renderApp, versionId } from '../../test/app'

afterEach(() => { vi.restoreAllMocks() })

const cell = (address: string) => screen.getByRole('gridcell', { name: new RegExp(`^${address} `) })
const cellBar = () => screen.getByLabelText('셀 해석').textContent
/** 반려 배너의 새 버전 업로드 링크. 안내 문장 안의 "새 버전"이 링크이고, 같은 안내가 두 번 나오지 않는다. */
function uploadLink(): HTMLElement {
  const link = screen.getByRole('link', { name: '새 버전' })
  const banner = link.closest('span')!.textContent!
  // 업로드 안내("…새 버전을 올리세요"·"…새 버전으로 올려야 합니다")는 한 번만 나온다.
  expect(banner.match(/올[리려]/g)).toHaveLength(1)
  return link
}

/** 검토 큐에 넣는다: 조직이 검토를 요청한 것처럼 SUBMIT 사건을 남긴다. 시드 모양과 무관하게 큐 상태를 만든다. */
function submitted(server: MockServer, id: string): string {
  addReviewEvent(server.db, { versionId: id, action: REVIEW_ACTION.SUBMIT, toStatus: WORKFLOW.PENDING, actorId: 'u-a1', at: '2026-11-08T09:00:00Z' })
  return id
}

/** 소명 전으로 둔다: 이 버전의 검토 요청 사건을 지운다. */
function reasonPending(server: MockServer, id: string): string {
  server.db.reviewEvents = server.db.reviewEvents.filter((e) => !(e.document_version_id === id && e.review_event_action === REVIEW_ACTION.SUBMIT))
  return id
}

test('인식 결과는 인식률과 확인 필요 칸을 보이고, 목록을 누르면 그 셀로 간다', async () => {
  const server = installMockServer()
  renderApp(`/versions/${versionId(server, 'led-a', 3)}/recognition`, 'u-a1', server)

  expect(await screen.findByText('95.0%')).toBeTruthy()
  expect(screen.getByText(/확인 필요 3칸은 사람이 봐야 합니다/)).toBeTruthy()
  expect(screen.getByText(/내용상 경고만 있으면 갭 탐지를 계속합니다/)).toBeTruthy()
  expect(screen.getByText(/정상 해석이 안 되는 형식 오류는 제출 파일 전체를 막습니다/)).toBeTruthy()
  expect(screen.getByText(/중복 키 의심은 확인 필요로 알리고 업로드를 계속합니다/)).toBeTruthy()

  fireEvent.click(screen.getByRole('button', { name: /오타로 보이는 값/ }))

  expect(cellBar()).toContain('F4')
  expect(cellBar()).toContain('원본 “3O”')
  expect(cell('F4').getAttribute('aria-label')).toContain('확인 필요')
})

test('인식 결과는 확인할 칸이 없을 때 격자에 넓은 배치를 적용한다', async () => {
  const server = installMockServer()
  const recognition = api.recognition
  vi.spyOn(api, 'recognition').mockImplementation(async (id) => ({ ...await recognition(id), issues: [] }))
  renderApp(`/versions/${versionId(server, 'led-a', 3)}/recognition`, 'u-a1', server)

  const heading = await screen.findByRole('heading', { name: /^확인 필요 칸/ })
  expect(heading.closest('.split')?.classList.contains('split-compact')).toBe(true)
})

test('격자는 읽기 전용이고 방향키로 셀을 옮긴다', async () => {
  const server = installMockServer()
  renderApp(`/versions/${versionId(server, 'led-a', 3)}/recognition`, 'u-a1', server)
  const grid = await screen.findByRole('grid')

  fireEvent.mouseDown(cell('E1'))
  fireEvent.keyDown(cell('E1'), { key: 'ArrowDown' })

  expect(grid.getAttribute('aria-readonly')).toBe('true')
  expect(grid.querySelector('input, textarea, [contenteditable]')).toBeNull()
  expect(cell('E2').getAttribute('aria-selected')).toBe('true')
  expect(cellBar()).toContain('지급수수료')
})

test('시트 탭으로 원본 시트를 바꾼다', async () => {
  const server = installMockServer()
  renderApp(`/versions/${versionId(server, 'led-a', 3)}/recognition`, 'u-a1', server)

  fireEvent.click(await screen.findByRole('tab', { name: '매출 세부(예시)' }))

  expect(cell('B1').textContent).toBe('제품매출')
})

test('원본 열 너비를 쓰고 숨긴 열은 머리글과 키보드 이동에서도 뺀다', async () => {
  const server = installMockServer()
  const id = versionId(server, 'led-a', 3)
  const run = server.db.parseRuns.find((item) => item.document_version_id === id)!
  const sheet = server.db.sheets.find((item) => item.parse_run_id === run.parse_run_id)!
  Object.assign(sheet.version_sheet_layout_snapshot, { column_widths: { A: 56, B: 0, D: 140, E: 0 } })
  renderApp(`/versions/${id}/recognition`, 'u-a1', server)

  const grid = await screen.findByRole('grid')
  const widths = Array.from(grid.querySelectorAll('col'), (column) => column.style.width)
  expect(widths).toHaveLength(5)
  // 숫자 열 앞 글자 열(A)은 원본 너비 대신 가장 긴 글자에 맞춘다(12/4). 숫자 열은 원본 너비 그대로
  expect(Number.parseInt(widths[1])).toBeGreaterThanOrEqual(48)
  expect(Number.parseInt(widths[2])).toBeGreaterThanOrEqual(92)
  expect(widths[3]).toBe('140px')
  expect(within(grid).queryByRole('columnheader', { name: /^B$/ })).toBeNull()
  expect(within(grid).queryByRole('columnheader', { name: /^계정$/ })).toBeNull()
  expect(within(grid).getByRole('columnheader', { name: '2026 실적·추정' }).getAttribute('colspan')).toBe('1')
  expect(within(grid).queryByRole('gridcell', { name: /^B1 / })).toBeNull()
  fireEvent.keyDown(cell('A1'), { key: 'ArrowRight' })
  expect(cell('C1').getAttribute('aria-selected')).toBe('true')
})

test('인식 결과에서 같은 버전의 원본 엑셀을 요청하고 실패 이유를 표시한다', async () => {
  const server = installMockServer()
  const id = versionId(server, 'led-a', 3)
  const source = vi.spyOn(api, 'source').mockRejectedValue(new Error('원본 파일을 찾지 못했습니다.'))
  renderApp(`/versions/${id}/recognition`, 'u-a1', server)

  fireEvent.click(await screen.findByRole('button', { name: '원본 엑셀 내려받기' }))

  expect(source).toHaveBeenCalledWith(id)
  expect((await screen.findByRole('alert')).textContent).toContain('원본 파일을 찾지 못했습니다.')
})

test('조직 담당자가 갭 셀을 끌어서 묶어 소명을 저장하고 검토를 요청한다', async () => {
  const server = installMockServer()
  renderApp(`/versions/${versionId(server, 'led-a', 3)}/gaps`, 'u-a1', server)
  await screen.findByText(/가운데/)
  const grid = screen.getByRole('grid')
  const readWidths = () => Array.from(grid.querySelectorAll('col'), (column) => column.style.width)
  const initialWidths = readWidths()
  expect(cell('E1').getAttribute('aria-label')).toContain('계획 대비 갭, 추정 변경 갭')

  fireEvent.mouseDown(cell('E3'))
  fireEvent.mouseEnter(cell('F3'))
  fireEvent.mouseUp(window)
  expect(screen.getByText('선택 2칸')).toBeTruthy()
  expect(initialWidths.length).toBeGreaterThan(1)
  expect(initialWidths.every((width) => width.endsWith('px'))).toBe(true)
  expect(readWidths()).toEqual(initialWidths)

  fireEvent.change(screen.getByLabelText('소명'), { target: { value: '5월 캠페인을 4월로 앞당김' } })
  fireEvent.click(screen.getByRole('button', { name: '소명 저장(셀 연결)' }))

  expect(await screen.findByText('소명을 저장하고 2칸에 연결했습니다.')).toBeTruthy()
  expect(await screen.findByText('광고선전비 +50')).toBeTruthy()
  expect(cell('F3').getAttribute('aria-label')).toContain('소명 연결')

  // 기준 초과 갭에 소명이 모두 붙어야 요청이 받아들여진다(API-RS-04). 소명 없는 칸이 남지 않아 전체 선택은 꺼진다.
  expect((screen.getByRole('button', { name: '이 시트의 갭 전체 선택' }) as HTMLButtonElement).disabled).toBe(true)
  fireEvent.click(screen.getByRole('button', { name: '검토 요청' }))

  expect(await screen.findByText(/검토 요청 완료/)).toBeTruthy()
  // 검토 요청 뒤에는 조직 소명이 읽기 전용이다.
  expect(screen.queryByRole('button', { name: '소명 저장(셀 연결)' })).toBeNull()
  expect(screen.queryByRole('button', { name: '검토 요청' })).toBeNull()
  expect(screen.getByText(/검토 요청 뒤에는 소명을 고칠 수 없습니다/)).toBeTruthy()
})

test('최신 반려본에서 기존 소명을 나눠 같은 버전으로 재요청한다', async () => {
  const server = installMockServer()
  const id = versionId(server, 'led-a', 3)
  localStorage.setItem(MOCK_USER_KEY, 'u-a1')
  const [untouched] = await api.reasons(id)
  const { gaps } = await api.gaps(id)
  const saved = await api.saveReason(id, {
    reason_revision_content: '여러 칸의 기존 소명', gap_cell_ids: unexplainedGapIds(gaps, await api.reasons(id)),
  })
  submitted(server, id)
  addReviewEvent(server.db, { versionId: id, action: REVIEW_ACTION.REJECT, toStatus: WORKFLOW.REJECTED, actorId: 'u-p1', at: '2026-11-09T09:00:00Z', comment: '소명을 나눠 주세요' })
  const request = vi.spyOn(api, 'requestReview')
  renderApp(`/versions/${id}/gaps`, 'u-a1', server)

  expect(await screen.findByText(/소명을 나눠 주세요/)).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: /여러 칸의 기존 소명/ }))
  fireEvent.click(screen.getByRole('button', { name: '고른 소명 수정' }))
  expect(screen.getByText('선택 2칸')).toBeTruthy()
  fireEvent.mouseDown(cell('E3'), { ctrlKey: true })
  fireEvent.change(screen.getByLabelText('소명'), { target: { value: '기존 소명 보완' } })
  fireEvent.click(screen.getByRole('button', { name: '수정 저장(새 개정)' }))
  await screen.findByRole('button', { name: /기존 소명 보완/ })
  const revised = (await api.reasons(id)).find((view) => view.reason.gap_reason_id === saved.reason.gap_reason_id)!
  expect(revised.links.length).toBeLessThan(saved.links.length)

  fireEvent.click(screen.getByRole('button', { name: '이 시트의 갭 전체 선택' }))
  fireEvent.change(screen.getByLabelText('소명'), { target: { value: '나누어 쓴 추가 소명' } })
  fireEvent.click(screen.getByRole('button', { name: '소명 저장(셀 연결)' }))
  await screen.findByRole('button', { name: /나누어 쓴 추가 소명/ })
  fireEvent.click(screen.getByRole('button', { name: '검토 재요청' }))

  expect(await screen.findByText(/검토 요청 완료/)).toBeTruthy()
  const ids = request.mock.calls[0][1].reason_revision_ids
  expect(ids).toContain(untouched.revisions[0].reason_revision_id)
  expect(ids).toContain(revised.revisions.at(-1)!.reason_revision_id)
  expect(ids).not.toContain(saved.revisions[0].reason_revision_id)
  expect(request.mock.calls[0][0]).toBe(id)
  expect(server.db.versions.find((version) => version.document_version_id === id)?.document_version_workflow_status).toBe(WORKFLOW.PENDING)
  expect(screen.queryByRole('button', { name: '고른 소명 수정' })).toBeNull()
})

test('검토 요청이 REASON_INCOMPLETE로 거부되면 소명이 안 붙은 갭 건수를 보이고 그 칸으로 옮겨 간다', async () => {
  const server = installMockServer()
  const id = reasonPending(server, versionId(server, 'led-a', 3))
  const e3 = server.db.cells.find((c) => c.cell_value_source_cell === 'E3' && server.db.rows.some((r) => r.data_row_id === c.data_row_id && server.db.parseRuns.some((run) => run.parse_run_id === r.parse_run_id && run.document_version_id === id)))!
  const missing = [`gap-x-${e3.cell_value_id}`]
  const gaps = api.gaps
  vi.spyOn(api, 'gaps').mockImplementation(async (versionId) => {
    const view = await gaps(versionId)
    return { ...view, gaps: [...view.gaps, { ...view.gaps[0], gap_cell_id: missing[0], current_cell_value_id: e3.cell_value_id }] }
  })
  vi.spyOn(api, 'requestReview').mockRejectedValue(new ApiError('REASON_INCOMPLETE', '기준 초과 갭 1건의 소명이 누락되었습니다.', 409, missing.map((gap_cell_id) => ({ gap_cell_id }))))
  renderApp(`/versions/${id}/gaps`, 'u-a1', server)

  fireEvent.click(await screen.findByRole('button', { name: '검토 요청' }))

  expect((await screen.findByRole('alert')).textContent).toContain('소명이 안 붙은 칸 1개')
  expect(cellBar()).toContain('E3')
  // 소명을 바로 쓸 수 있게 그 칸을 골라 둔다.
  expect(screen.getByText('선택 1칸')).toBeTruthy()
})

test('소명 전 버전은 경영기획에게 승인·반려 단추와 정리본 편집을 보이지 않고 이유를 알려 준다', async () => {
  const server = installMockServer()
  const id = reasonPending(server, versionId(server, 'led-a', 3))
  renderApp(`/versions/${id}/gaps`, 'u-p1', server)

  expect(await screen.findByText(/소명 전입니다/)).toBeTruthy()
  expect(screen.queryByRole('button', { name: '승인' })).toBeNull()
  expect(screen.queryByRole('button', { name: '반려' })).toBeNull()
  fireEvent.click(within(screen.getByRole('complementary', { name: '상세' })).getByRole('button', { name: /^E1/ }))
  expect(screen.queryByLabelText('소명 정리본')).toBeNull()
})

test('갭 계산이 끝나지 않은 버전은 검토 큐로 안내하지 않고 승인·반려도 막는다', async () => {
  const server = installMockServer()
  const id = reasonPending(server, versionId(server, 'led-a', 3))
  const gaps = api.gaps
  vi.spyOn(api, 'gaps').mockImplementation(async (versionId) => ({ ...(await gaps(versionId)), comparisons: [], gaps: [] }))
  renderApp(`/versions/${id}/gaps`, 'u-p1', server)

  expect(await screen.findByText(/갭 계산이 끝나지 않았습니다/)).toBeTruthy()
  expect(screen.queryByRole('button', { name: '승인' })).toBeNull()
})

test('REASON_INCOMPLETE 뒤 소명을 붙인 칸은 빠진 칸 목록에서 사라진다', async () => {
  const server = installMockServer()
  const id = reasonPending(server, versionId(server, 'led-a', 3))
  const view = await (localStorage.setItem(MOCK_USER_KEY, 'u-a1'), api.gaps(id))
  const unlinked = view.gaps.filter((g) => !server.db.links.some((l) => l.gap_cell_id === g.gap_cell_id))
  vi.spyOn(api, 'requestReview').mockRejectedValueOnce(new ApiError('REASON_INCOMPLETE', '누락', 409, unlinked.map((g) => ({ gap_cell_id: g.gap_cell_id }))))
  renderApp(`/versions/${id}/gaps`, 'u-a1', server)

  fireEvent.click(await screen.findByRole('button', { name: '검토 요청' }))
  const missingList = await screen.findByText('미소명 목록 보기')
  expect(missingList.closest('details')?.hasAttribute('open')).toBe(false)
  expect(missingList.closest('.inspector-sticky')).toBeNull()
  fireEvent.click(missingList)
  const list = await screen.findByRole('list', { name: '소명이 안 붙은 칸' })
  const before = within(list).getAllByRole('button').length
  expect(screen.getByText(`선택 ${before}칸`)).toBeTruthy()
  fireEvent.change(screen.getByLabelText('소명'), { target: { value: '남은 칸 일정 조정' } })
  fireEvent.click(screen.getByRole('button', { name: '소명 저장(셀 연결)' }))

  await waitFor(() => expect(screen.queryByRole('list', { name: '소명이 안 붙은 칸' })).toBeNull())
})

test('갭이 아닌 셀은 소명 대상으로 고를 수 없고, Ctrl 클릭과 키보드로 여러 칸을 고른다', async () => {
  const server = installMockServer()
  renderApp(`/versions/${versionId(server, 'led-a', 3)}/gaps`, 'u-a1', server)
  await screen.findByText(/가운데/)

  fireEvent.mouseDown(cell('C1'))
  expect(screen.getByText('선택 0칸')).toBeTruthy()

  fireEvent.mouseDown(cell('E1'))
  fireEvent.mouseUp(window)
  fireEvent.mouseDown(cell('F2'), { ctrlKey: true })
  expect(screen.getByText('선택 2칸')).toBeTruthy()

  fireEvent.keyDown(cell('F2'), { key: ' ' })
  expect(screen.getByText('선택 1칸')).toBeTruthy()

  // 전체 선택은 소명이 없는 기준 초과 칸(E3·F3)만 더한다. 다른 소명에 묶인 F2는 더하지 않는다(D-17).
  fireEvent.click(screen.getByRole('button', { name: '이 시트의 갭 전체 선택' }))
  expect(screen.getByText('선택 3칸')).toBeTruthy()
  expect(cell('F2').getAttribute('aria-selected')).not.toBe('true')

  fireEvent.keyDown(cell('E1'), { key: 'Escape' })
  expect(screen.getByText('선택 0칸')).toBeTruthy()
})

test('소명을 누르면 연결된 셀이 강조된다', async () => {
  const server = installMockServer()
  renderApp(`/versions/${versionId(server, 'led-a', 3)}/gaps`, 'u-a1', server)

  fireEvent.click(await screen.findByRole('button', { name: /수수료율 변경/ }))

  expect(cell('F2').getAttribute('aria-label')).toContain('고른 소명의 셀')
})

test('경영기획이 정리본을 따로 저장하고 파일 전체를 승인한다', async () => {
  const server = installMockServer()
  const id = submitted(server, versionId(server, 'led-a', 3))
  renderApp(`/versions/${id}/gaps`, 'u-p1', server)

  // 오른쪽 상세에는 판단 상자와 소명 목록이 없고, 승인·반려는 격자 위 오른쪽에 있다.
  const inspector = await screen.findByRole('complementary', { name: '상세' })
  expect(within(inspector).queryByRole('region', { name: '판단' })).toBeNull()
  expect(within(inspector).queryByRole('heading', { name: /^소명/ })).toBeNull()
  expect(within(inspector).queryByRole('button', { name: '승인' })).toBeNull()
  expect(within(screen.getByRole('group', { name: '판단' })).getByRole('button', { name: '승인' })).toBeTruthy()

  // 갭 셀을 누르면 그 아래에 연결된 소명이 열리고, 다시 누르면 닫힌다. 소명 카드는 누르는 단추가 아니다.
  const e1 = within(inspector).getByRole('button', { name: /^E1/ })
  fireEvent.click(e1)
  expect(within(inspector).getAllByText(/외주 일정 앞당김/).length).toBeGreaterThan(0)
  expect(within(inspector).queryByRole('button', { name: /외주 일정 앞당김/ })).toBeNull()
  fireEvent.click(e1)
  expect(within(inspector).queryByText(/외주 일정 앞당김/)).toBeNull()
  fireEvent.click(e1)
  fireEvent.change(screen.getByLabelText('소명 정리본'), { target: { value: '일정 조정, 연간 총액 변동 없음' } })
  fireEvent.click(screen.getByRole('button', { name: '정리본 저장' }))
  expect(await screen.findByText(/소명 정리본을 저장했습니다/)).toBeTruthy()

  fireEvent.click(screen.getByRole('button', { name: '승인' }))
  const dialog = screen.getByRole('dialog', { name: '이 버전을 승인합니다', hidden: true })
  expect(dialog.textContent).toContain('v1 → v3')
  fireEvent.click(within(dialog).getByRole('button', { name: '승인', hidden: true }))

  expect(await screen.findByText(/승인했습니다. ORG-A의 현재 반영 버전은 v3입니다/)).toBeTruthy()
  expect(await screen.findByRole('button', { name: '승인 철회' })).toBeTruthy()
  expect(server.db.versions.find((v) => v.document_version_id === id)?.document_version_workflow_status).toBe(WORKFLOW.APPROVED)

  // 승인 뒤에도 저장한 정리본과 원문은 읽을 수 있고, 고치는 칸은 없다.
  expect(screen.getByText('일정 조정, 연간 총액 변동 없음')).toBeTruthy()
  expect(screen.queryByLabelText('소명 정리본')).toBeNull()
  expect(screen.queryByRole('button', { name: '정리본 저장' })).toBeNull()
})

test('반려는 사유를 적어야 하고, 승인은 철회할 수 있다', async () => {
  const server = installMockServer()
  const id = submitted(server, versionId(server, 'led-a', 3))
  renderApp(`/versions/${id}/gaps`, 'u-p1', server)

  fireEvent.click(await screen.findByRole('button', { name: '반려' }))
  const dialog = screen.getByRole('dialog', { name: '이 버전을 반려합니다', hidden: true })
  const confirm = within(dialog).getByRole('button', { name: '반려', hidden: true }) as HTMLButtonElement
  expect(confirm.disabled).toBe(true)
  fireEvent.change(within(dialog).getByLabelText('반려 사유'), { target: { value: '근거 보완' } })
  fireEvent.click(confirm)

  expect(await screen.findByText(/반려했습니다/)).toBeTruthy()
  expect(await screen.findByText(/반려한 버전입니다/)).toBeTruthy()
  expect(screen.getByText(/소명을 보완해 검토를 재요청/)).toBeTruthy()
})

test('마감된 달의 현재 승인을 철회하면 검토 대기로 돌아가고 회차가 다시 열린다', async () => {
  const server = installMockServer()
  const id = versionId(server, 'led-c', 2)
  const approved = server.db.versions.find((version) => version.document_version_id === id)!
  const approval = server.db.reviewEvents.find((event) => event.document_version_id === id && event.review_event_action === REVIEW_ACTION.APPROVE)!
  server.db.cycles[0] = { ...server.db.cycles[0], collection_cycle_status: 'CLOSED' }
  const revoke = vi.spyOn(api, 'revoke')
  renderApp(`/versions/${id}/gaps`, 'u-p2', server)

  fireEvent.click(await screen.findByRole('button', { name: '승인 철회' }))
  const dialog = within(screen.getByRole('dialog', { name: '승인을 철회합니다', hidden: true }))
  expect(dialog.getByText('반영 상태가 승인 전으로 돌아갑니다. 마감된 회차는 다시 열립니다.')).toBeTruthy()
  fireEvent.click(dialog.getByRole('button', { name: '승인 철회', hidden: true }))

  expect(await screen.findByText(/승인을 철회했습니다/)).toBeTruthy()
  expect(revoke).toHaveBeenCalledWith(id, { revoked_review_event_id: approval.review_event_id, document_version_row_version: approved.document_version_row_version })
  expect(server.db.cycles[0].collection_cycle_status).toBe('OPEN')
  expect(server.db.versions.find((version) => version.document_version_id === id)?.document_version_workflow_status).toBe(WORKFLOW.PENDING)
  expect(server.db.ledgers.find((ledger) => ledger.ledger_id === approved.ledger_id)?.current_review_event_id).toBe(approval.previous_approval_review_event_id)
})

test.each([
  ['baseline', '계획 기준선의 승인은 철회할 수 없습니다.'],
  ['own', '본인이 올린 파일의 승인은 철회할 수 없습니다.'],
  ['previous', '현재 반영 중인 월별 승인만 철회할 수 있습니다.'],
  ['pending', '같은 원장에 검토 대기 버전이 있어 승인을 철회할 수 없습니다.'],
])('승인 철회 제한 이유를 알려주고 요청을 보내지 않는다: %s', async (blockedBy, message) => {
  const server = installMockServer()
  const { db } = server
  const id = versionId(server, 'led-c', blockedBy === 'baseline' ? 1 : 2)
  if (blockedBy === 'own') db.versions = db.versions.map((version) => version.document_version_id === id ? { ...version, app_user_id: 'u-p2' } : version)
  if (blockedBy === 'previous' || blockedBy === 'pending') {
    const newer = addVersion(db, { ...specsOf(db, id), ledgerId: 'led-c', cycleTargetId: 'target-led-c', uploaderId: 'u-c1', fileName: '수정.xlsx', comment: '', createdAt: '2026-12-01T09:00:00+09:00' }).version
    if (blockedBy === 'previous') addReviewEvent(db, { versionId: newer.document_version_id, action: REVIEW_ACTION.APPROVE, toStatus: WORKFLOW.APPROVED, actorId: 'u-p1', at: '2026-12-02T09:00:00+09:00' })
  }
  const revoke = vi.spyOn(api, 'revoke')
  renderApp(`/versions/${id}/gaps`, 'u-p2', server)

  const button = await screen.findByRole<HTMLButtonElement>('button', { name: '승인 철회' })

  expect(button.disabled).toBe(true)
  expect(screen.getByText(message)).toBeTruthy()
  fireEvent.click(button)
  expect(revoke).not.toHaveBeenCalled()
  expect(screen.queryByRole('dialog', { name: '승인을 철회합니다' })).toBeNull()
})

test('승인 철회에 실패하면 확인창에서 서버가 반환한 사유를 알린다', async () => {
  const server = installMockServer()
  const message = '다른 사람이 먼저 처리했습니다. 새로 고친 뒤 다시 확인하세요.'
  vi.spyOn(api, 'revoke').mockRejectedValueOnce(new ApiError('CONFLICT', message, 409))
  renderApp(`/versions/${versionId(server, 'led-c', 2)}/gaps`, 'u-p2', server)

  fireEvent.click(await screen.findByRole('button', { name: '승인 철회' }))
  const dialog = within(screen.getByRole('dialog', { name: '승인을 철회합니다', hidden: true }))
  fireEvent.click(dialog.getByRole('button', { name: '승인 철회', hidden: true }))

  expect(await dialog.findByRole('alert')).toHaveProperty('textContent', message)
  expect(screen.queryByText(/승인을 철회했습니다/)).toBeNull()
})

test('자기가 올린 파일은 승인·반려 단추가 꺼지고 이유를 알려 준다', async () => {
  const server = installMockServer()
  localStorage.setItem(MOCK_USER_KEY, 'u-p1')
  const form = new FormData()
  form.set('file', new File(['x'], 'ORG_B_회신_예시.xlsx'))
  form.set('ledger_id', 'led-b')
  form.set('template_id', 'tpl-1')
  form.set('cycle_target_id', 'target-led-b')
  const created = await api.upload(form)
  renderApp(`/versions/${submitted(server, created.version.document_version_id)}/gaps`, 'u-p1', server)

  expect(await screen.findByText(/올린 사람은 승인·반려할 수 없습니다/)).toBeTruthy()
  expect((screen.getByRole('button', { name: '승인' }) as HTMLButtonElement).disabled).toBe(true)
  expect((screen.getByRole('button', { name: '반려' }) as HTMLButtonElement).disabled).toBe(true)
})

test.each(['이전 버전', '연초 기준선', '기준 초과 갭 없음'])('%s 반려본은 새 파일 업로드를 안내한다', async (condition) => {
  const server = installMockServer()
  const id = versionId(server, 'led-a', condition === '이전 버전' ? 2 : 3)
  const version = server.db.versions.find((item) => item.document_version_id === id)!
  version.document_version_workflow_status = WORKFLOW.REJECTED
  if (condition === '연초 기준선') version.cycle_target_id = null
  if (condition === '기준 초과 갭 없음') {
    const gaps = api.gaps
    vi.spyOn(api, 'gaps').mockImplementation(async (versionId) => ({
      ...await gaps(versionId), gaps: [],
    }))
  }
  renderApp(`/versions/${id}/gaps`, 'u-a1', server)

  expect(await screen.findByText(/반려된 버전입니다/)).toBeTruthy()
  expect(uploadLink().getAttribute('href')).toBe('/upload?ledger=led-a')
  expect(screen.queryByRole('button', { name: '소명 저장(셀 연결)' })).toBeNull()
  expect(screen.queryByRole('button', { name: '검토 재요청' })).toBeNull()
  expect(screen.queryByRole('button', { name: '고른 소명 수정' })).toBeNull()
})

/** 검토 요청 뒤 반려된 최신 반려본으로 만든다. */
function rejectedAfterSubmit(server: MockServer, id: string): string {
  submitted(server, id)
  addReviewEvent(server.db, { versionId: id, action: REVIEW_ACTION.REJECT, toStatus: WORKFLOW.REJECTED, actorId: 'u-p2', at: '2026-11-09T09:00:00Z', comment: '광고선전비 근거 보완' })
  return id
}

test('최신 반려본은 반려 사유와 두 갈래 안내를 보이고, 소명을 써서 검토를 재요청하면 경영기획 검토 큐로 돌아간다', async () => {
  const server = installMockServer()
  const id = versionId(server, 'led-b', 2)
  renderApp(`/versions/${id}/gaps`, 'u-b1', server)

  expect(await screen.findByText(/반려된 버전입니다/)).toBeTruthy()
  expect(screen.getByText(/4월 외주용역비 근거 보완 후 재제출/)).toBeTruthy()
  expect(screen.getByText(/소명을 보완해 검토를 재요청하세요/)).toBeTruthy()
  expect(uploadLink().getAttribute('href')).toBe('/upload?ledger=led-b')

  fireEvent.click(screen.getByRole('button', { name: '이 시트의 갭 전체 선택' }))
  fireEvent.change(screen.getByLabelText('소명'), { target: { value: '4월 외주 계약 축소' } })
  fireEvent.click(screen.getByRole('button', { name: '소명 저장(셀 연결)' }))
  await screen.findByRole('button', { name: /4월 외주 계약 축소/ })
  fireEvent.click(screen.getByRole('button', { name: '검토 재요청' }))

  expect(await screen.findByText(/검토를 다시 요청했습니다/)).toBeTruthy()
  expect(await screen.findByText(/검토 요청 완료/)).toBeTruthy()
  expect(screen.queryByRole('button', { name: '소명 저장(셀 연결)' })).toBeNull()
  expect(server.db.versions.find((v) => v.document_version_id === id)?.document_version_workflow_status).toBe(WORKFLOW.PENDING)

  cleanup()
  renderApp(`/versions/${id}/gaps`, 'u-p1', server)
  expect(((await screen.findByRole('button', { name: '승인' })) as HTMLButtonElement).disabled).toBe(false)
  expect((screen.getByRole('button', { name: '반려' }) as HTMLButtonElement).disabled).toBe(false)
})

test('최신 반려본에서 기존 소명을 고쳐 셀을 빼고, 뺀 셀로 새 소명을 써서 소명을 나눈다', async () => {
  const server = installMockServer()
  const id = rejectedAfterSubmit(server, versionId(server, 'led-a', 3))
  renderApp(`/versions/${id}/gaps`, 'u-a1', server)
  await screen.findByText(/반려된 버전입니다/)

  fireEvent.click(screen.getByRole('button', { name: /외주 일정 앞당김/ }))
  fireEvent.click(screen.getByRole('button', { name: '고른 소명 수정' }))
  expect((screen.getByLabelText('소명') as HTMLTextAreaElement).value).toBe('외주 일정 앞당김(예시)')
  expect(screen.getByText('선택 1칸')).toBeTruthy()
  fireEvent.mouseDown(cell('E3'), { ctrlKey: true })
  fireEvent.change(screen.getByLabelText('소명'), { target: { value: '외주·광고 일정 앞당김' } })
  fireEvent.click(screen.getByRole('button', { name: '수정 저장(새 개정)' }))

  expect(await screen.findByText(/소명을 고쳐 새 개정으로 저장하고 2칸에 연결했습니다/)).toBeTruthy()
  expect(await screen.findByRole('button', { name: /외주·광고 일정 앞당김/ })).toBeTruthy()

  // 소명 나누기: 고친 소명에서 E3를 빼고, 그 칸으로 새 소명을 쓴다.
  fireEvent.click(screen.getByRole('button', { name: /외주·광고 일정 앞당김/ }))
  fireEvent.click(screen.getByRole('button', { name: '고른 소명 수정' }))
  expect(screen.getByText('선택 2칸')).toBeTruthy()
  fireEvent.mouseDown(cell('E3'), { ctrlKey: true })
  fireEvent.click(screen.getByRole('button', { name: '수정 저장(새 개정)' }))
  await screen.findByText(/1칸에 연결했습니다/)

  fireEvent.mouseDown(cell('E3'))
  fireEvent.mouseUp(window)
  fireEvent.change(screen.getByLabelText('소명'), { target: { value: '광고 일정 앞당김' } })
  fireEvent.click(screen.getByRole('button', { name: '소명 저장(셀 연결)' }))
  expect(await screen.findByText(/소명을 저장하고 1칸에 연결했습니다/)).toBeTruthy()
  await waitFor(() => expect(screen.getAllByRole('button', { name: /광고 일정 앞당김/ })).toHaveLength(2))
})

test('소명 수정 중 전체 선택은 고치는 소명의 칸과 소명 없는 칸만 고른다', async () => {
  const server = installMockServer()
  renderApp(`/versions/${versionId(server, 'led-a', 3)}/gaps`, 'u-a1', server)

  fireEvent.click(await screen.findByRole('button', { name: /외주 일정 앞당김/ }))
  fireEvent.click(screen.getByRole('button', { name: '고른 소명 수정' }))
  fireEvent.click(screen.getByRole('button', { name: '이 시트의 갭 전체 선택' }))

  // E1(고치는 소명) + E3·F3(소명 없음). 다른 소명의 F2는 빠진다.
  expect(screen.getByText('선택 3칸')).toBeTruthy()
  expect(cell('F2').getAttribute('aria-selected')).not.toBe('true')
})

test('소명 수정을 취소하면 새 소명 작성으로 돌아간다', async () => {
  const server = installMockServer()
  renderApp(`/versions/${versionId(server, 'led-a', 3)}/gaps`, 'u-a1', server)

  fireEvent.click(await screen.findByRole('button', { name: /수수료율 변경/ }))
  fireEvent.click(screen.getByRole('button', { name: '고른 소명 수정' }))
  fireEvent.click(screen.getByRole('button', { name: '수정 취소' }))

  expect((screen.getByLabelText('소명') as HTMLTextAreaElement).value).toBe('')
  expect(screen.getByText('선택 0칸')).toBeTruthy()
  expect(screen.getByRole('button', { name: '소명 저장(셀 연결)' })).toBeTruthy()
})

test('검토 재요청이 REASON_INCOMPLETE로 거부되면 반려 상태를 두고 빠진 갭 건수와 첫 칸을 보인다', async () => {
  const server = installMockServer()
  const id = rejectedAfterSubmit(server, versionId(server, 'led-a', 3))
  renderApp(`/versions/${id}/gaps`, 'u-a1', server)

  fireEvent.click(await screen.findByRole('button', { name: '검토 재요청' }))

  // 서버는 갭 3건(E3는 계획 대비·추정 변경이 겹친다)을 돌려주지만 안내는 칸 단위로 센다(AD-07).
  expect(await screen.findByText(/소명이 안 붙은 칸 2개/)).toBeTruthy()
  expect(cellBar()).toContain('E3')
  expect(screen.getByText('선택 2칸')).toBeTruthy()
  expect(server.db.versions.find((v) => v.document_version_id === id)?.document_version_workflow_status).toBe(WORKFLOW.REJECTED)
})

test('최신이 아닌 반려본은 읽기 전용이고 엑셀을 고쳐 새 버전으로 올리라고 안내한다', async () => {
  const server = installMockServer()
  renderApp(`/versions/${versionId(server, 'led-a', 2)}/gaps`, 'u-a1', server)

  expect(await screen.findByText(/반려된 버전입니다/)).toBeTruthy()
  expect(screen.getByText(/더 새 버전이 있어/)).toBeTruthy()
  expect(uploadLink()).toBeTruthy()
  expect(screen.queryByRole('button', { name: '소명 저장(셀 연결)' })).toBeNull()
  expect(screen.queryByRole('button', { name: '검토 재요청' })).toBeNull()
  expect(screen.queryByRole('button', { name: '고른 소명 수정' })).toBeNull()
})

test('소명할 갭이 없는 반려본은 새 버전 업로드만 안내한다', async () => {
  const server = installMockServer()
  const { version } = addVersion(server.db, {
    ...specsOf(server.db, versionId(server, 'led-b', 1)),
    ledgerId: 'led-b', cycleTargetId: 'target-led-b', uploaderId: 'u-b1', comment: '', createdAt: '2026-11-09T09:00:00+09:00', fileName: '월별.xlsx', actualThroughMonth: 3,
  })
  addReviewEvent(server.db, { versionId: version.document_version_id, action: REVIEW_ACTION.REJECT, toStatus: WORKFLOW.REJECTED, actorId: 'u-p1', at: '2026-11-10T09:00:00Z', comment: '엑셀 수정 필요' })
  renderApp(`/versions/${version.document_version_id}/gaps`, 'u-b1', server)

  expect(await screen.findByText(/소명할 기준 초과 갭이 없어/)).toBeTruthy()
  expect(uploadLink()).toBeTruthy()
  expect(screen.queryByRole('button', { name: '검토 재요청' })).toBeNull()
})

test('대체된 버전은 소명 작성·수정 없이 읽기 전용이다', async () => {
  const server = installMockServer()
  const id = versionId(server, 'led-a', 3)
  addVersion(server.db, { ...specsOf(server.db, id), ledgerId: 'led-a', cycleTargetId: 'target-led-a', uploaderId: 'u-a1', comment: '', createdAt: '2026-11-09T09:00:00+09:00', fileName: '월별.xlsx', actualThroughMonth: 3 })
  renderApp(`/versions/${id}/gaps`, 'u-a1', server)

  expect(await screen.findByText(/대체됨/, { selector: 'b' })).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: /외주 일정 앞당김/ }))
  expect(screen.queryByRole('button', { name: '고른 소명 수정' })).toBeNull()
  expect(screen.queryByRole('button', { name: '소명 저장(셀 연결)' })).toBeNull()
})

test('경영기획 화면의 반려 안내는 소명 보완 재요청과 새 버전 업로드를 나눠 적는다', async () => {
  const server = installMockServer()
  renderApp(`/versions/${versionId(server, 'led-b', 2)}/gaps`, 'u-p1', server)
  expect(await screen.findByText(/조직이 소명을 보완해 검토를 재요청하거나/)).toBeTruthy()

  cleanup()
  renderApp(`/versions/${versionId(server, 'led-a', 2)}/gaps`, 'u-p1', server)
  expect(await screen.findByText(/엑셀을 고쳐 새 버전을 올려야/)).toBeTruthy()
})

test('경영기획이 직접 올린 파일은 그 사람이 소명 정리본을 저장할 수 없고 이유를 보인다', async () => {
  const server = installMockServer()
  const id = submitted(server, versionId(server, 'led-a', 3))
  server.db.versions = server.db.versions.map((v) => (v.document_version_id === id ? { ...v, app_user_id: 'u-p1' } : v))
  renderApp(`/versions/${id}/gaps`, 'u-p1', server)

  fireEvent.click(within(await screen.findByRole('complementary', { name: '상세' })).getByRole('button', { name: /^E1/ }))

  expect((screen.getByRole('button', { name: '정리본 저장' }) as HTMLButtonElement).disabled).toBe(true)
  expect(screen.getByText(/올린 사람의 소명 정리는 지원하지 않습니다/)).toBeTruthy()
})

test('다른 조직의 버전은 권한 없음으로 보인다', async () => {
  const server = installMockServer()
  renderApp(`/versions/${versionId(server, 'led-b', 2)}/recognition`, 'u-a1', server)

  expect(await screen.findByText('볼 수 없는 자료입니다')).toBeTruthy()
})

test('탭 주소가 틀리면 인식 결과로 보낸다', async () => {
  const server = installMockServer()
  const id = versionId(server, 'led-a', 1)
  renderApp(`/versions/${id}`, 'u-p1', server)

  await screen.findByText(/인식률/)
  expect(screen.getByTestId('location').textContent).toBe(`/versions/${id}/recognition`)
})

test('갭 셀을 고르면 계획 값과 고정 승인본 값을 이 버전 값 옆에 보인다', async () => {
  const server = installMockServer()
  renderApp(`/versions/${versionId(server, 'led-a', 3)}/gaps`, 'u-p1', server)
  await screen.findByText(/가운데/)

  fireEvent.mouseDown(cell('E1'))
  expect(cellBar()).toContain('계획 100')
  expect(cellBar()).toContain('고정 승인 v1 100')
  expect(cellBar()).toContain('정규 값 120')

  // 5월 지급수수료는 계획과만 다르다. 승인본과는 같아 추정 변경 갭이 없다.
  fireEvent.mouseDown(cell('F2'))
  expect(cellBar()).toContain('계획 200')
  expect(cellBar()).toContain('고정 승인 v1 대비 갭 없음')

  fireEvent.mouseDown(cell('C1'))
  expect(cellBar()).not.toContain('고정 승인')
})

test('고른 소명의 셀은 글자 표식(◆) 대신 테두리 강조(hl)와 접근성 라벨로 구분한다', async () => {
  const server = installMockServer()
  renderApp(`/versions/${versionId(server, 'led-a', 3)}/gaps`, 'u-a1', server)

  fireEvent.click(await screen.findByRole('button', { name: /수수료율 변경/ }))

  expect(cell('F2').classList.contains('hl')).toBe(true)
  expect(cell('F2').classList.contains('linked')).toBe(true)
  expect(cell('F2').textContent).not.toContain('◆')
  expect(cell('F2').textContent).not.toContain('소')
  expect(cell('E1').classList.contains('hl')).toBe(false)
})

test('갭 칸에 마우스를 올리면 엑셀 메모 상자에 갭 종류·비교 금액·소명 첫 줄을 보인다', async () => {
  const server = installMockServer()
  renderApp(`/versions/${versionId(server, 'led-a', 3)}/gaps`, 'u-a1', server)
  await screen.findByText(/가운데/)

  // 미소명 갭(계획 대비 + 추정 변경)
  fireEvent.mouseEnter(cell('E1'))
  const unexplained = screen.getByRole('tooltip')
  expect(unexplained.textContent).toContain('계획 대비 갭')
  expect(unexplained.textContent).toContain('추정 변경 갭')
  expect(unexplained.textContent).toContain('계획 100')
  expect(unexplained.textContent).toContain('+20')

  // 소명이 연결된 갭
  fireEvent.mouseEnter(cell('F2'))
  const explained = screen.getByRole('tooltip')
  expect(explained.textContent).toContain('계획 대비 갭')
  expect(explained.textContent).toContain('계획 200')
  expect(explained.textContent).toContain('수수료율 변경')
})

test('탭을 바꿔도 보던 셀과 시트가 유지된다', async () => {
  const server = installMockServer()
  renderApp(`/versions/${versionId(server, 'led-a', 3)}/recognition`, 'u-a1', server)
  await screen.findByRole('grid')

  fireEvent.mouseDown(cell('E2'))
  fireEvent.click(screen.getByRole('link', { name: '갭·소명' }))

  await screen.findByText(/가운데/)
  expect(cellBar()).toContain('E2')
})

test('이번 버전에서 없어진 줄의 갭도 목록에서 골라 소명을 연결한다', async () => {
  const server = installMockServer()
  const gaps = api.gaps
  // 목 서버는 없어진 줄의 갭을 만들지 않아, 기준 셀만 있는 갭을 응답에 붙인다.
  vi.spyOn(api, 'gaps').mockImplementation(async (id) => {
    const view = await gaps(id)
    return { ...view, gaps: [...view.gaps, { ...view.gaps[0], gap_cell_id: 'gap-removed', current_cell_value_id: null, gap_cell_change_kind: 'REMOVED', gap_cell_delta_value: '-100' }] }
  })
  const saveReason = vi.spyOn(api, 'saveReason').mockResolvedValue({} as never)
  renderApp(`/versions/${versionId(server, 'led-a', 3)}/gaps`, 'u-a1', server)

  const removed = await screen.findByRole('button', { name: /^삭제/ })
  expect(removed.getAttribute('aria-disabled')).not.toBe('true')
  fireEvent.click(removed)

  expect(removed.getAttribute('aria-pressed')).toBe('true')
  expect(screen.getByText('선택 1칸')).toBeTruthy()

  fireEvent.change(screen.getByLabelText('소명'), { target: { value: '해당 사업을 접어 줄을 지움' } })
  fireEvent.click(screen.getByRole('button', { name: '소명 저장(셀 연결)' }))

  expect(await screen.findByText('소명을 저장하고 1칸에 연결했습니다.')).toBeTruthy()
  expect(saveReason.mock.calls[0][1].gap_cell_ids).toEqual(['gap-removed'])
})

test('검토하는 경영기획에게 없어진 줄의 갭은 옮겨 갈 칸이 없어 눌리지 않는다', async () => {
  const server = installMockServer()
  const gaps = api.gaps
  vi.spyOn(api, 'gaps').mockImplementation(async (id) => {
    const view = await gaps(id)
    return { ...view, gaps: [...view.gaps, { ...view.gaps[0], gap_cell_id: 'gap-removed', current_cell_value_id: null, gap_cell_change_kind: 'REMOVED', gap_cell_delta_value: '-100' }] }
  })
  renderApp(`/versions/${versionId(server, 'led-a', 3)}/gaps`, 'u-p1', server)

  expect((await screen.findByRole('button', { name: /^삭제/ })).getAttribute('aria-disabled')).toBe('true')
})

test('갭·소명 목록에서 화면 밖 셀을 고르면 가로·세로 모두 보이도록 스크롤하고, 이미 보이는 셀이면 움직이지 않는다', async () => {
  const server = installMockServer()
  renderApp(`/versions/${versionId(server, 'led-a', 3)}/gaps`, 'u-a1', server)
  const grid = await screen.findByRole('grid')
  const scroller = screen.getByRole('tabpanel')
  const widths = Array.from(grid.querySelectorAll('col'), (col) => Number.parseInt(col.style.width, 10))
  const stickyWidth = widths[0]
  const eIndex = 4 // A(0), B(1), C(2), D(3), E(4), F(5)
  const eLeft = widths.slice(1, eIndex + 1).reduce((sum, w) => sum + w, 0)
  const eWidth = widths[eIndex + 1]
  // 틀 고정된 앞쪽 글자 열은 가로 스크롤에도 남으므로 보이는 영역과 스크롤 위치에서 뺀다.
  const frozenCount = grid.querySelectorAll('thead tr:first-child th.frozen').length
  const frozenWidth = widths.slice(1, frozenCount + 1).reduce((sum, w) => sum + w, 0)
  expect(frozenCount).toBeLessThan(eIndex)

  Object.defineProperty(scroller, 'clientWidth', { value: 600, configurable: true })
  // 엑셀 행 높이(20px) 기준으로 고른 셀이 창 아래로 벗어나는 높이
  Object.defineProperty(scroller, 'clientHeight', { value: 100, configurable: true })
  scroller.scrollLeft = 0
  scroller.scrollTop = 0

  // 갭 셀 목록에서 오른쪽·아래쪽 셀(F3)을 누르면 가로·세로 모두 화면 안으로 들어온다.
  const gapSection = screen.getByRole('heading', { name: /^갭 셀/ }).closest('section')!
  fireEvent.click(within(gapSection).getByRole('button', { name: /^F3/ }))

  const visibleWidth = 600 - stickyWidth - frozenWidth
  const fLeft = eLeft + eWidth
  const fWidth = widths[6]
  expect(scroller.scrollLeft).toBeGreaterThan(0)
  expect(fLeft - frozenWidth).toBeGreaterThanOrEqual(scroller.scrollLeft)
  expect(fLeft + fWidth - frozenWidth).toBeLessThanOrEqual(scroller.scrollLeft + visibleWidth)
  expect(scroller.scrollTop).toBeGreaterThan(0)

  // 이미 가로·세로 모두 완전히 보이는 셀(E3)을 고르면 현재 스크롤 위치를 바꾸지 않는다.
  const keptLeft = eLeft - frozenWidth - 12
  const keptTop = scroller.scrollTop
  scroller.scrollLeft = keptLeft
  fireEvent.click(within(gapSection).getByRole('button', { name: /^E3/ }))

  expect(scroller.scrollLeft).toBe(keptLeft)
  expect(scroller.scrollTop).toBe(keptTop)
})

test('고정 행 머리글에 가려진 셀 선택과 방향키 이동에서도 고정 열 폭을 빼고 가로 스크롤을 맞춘다', async () => {
  const server = installMockServer()
  renderApp(`/versions/${versionId(server, 'led-a', 3)}/gaps`, 'u-a1', server)
  const grid = await screen.findByRole('grid')
  const scroller = screen.getByRole('tabpanel')
  const widths = Array.from(grid.querySelectorAll('col'), (col) => Number.parseInt(col.style.width, 10))
  const stickyWidth = widths[0]
  const eLeft = widths.slice(1, 5).reduce((sum, w) => sum + w, 0)
  const eWidth = widths[5]
  // 틀 고정된 앞쪽 글자 열은 늘 보이므로 스크롤 좌표와 보이는 너비에서 뺀다.
  const frozenCount = grid.querySelectorAll('thead tr:first-child th.frozen').length
  const frozenWidth = widths.slice(1, frozenCount + 1).reduce((sum, w) => sum + w, 0)
  const viewportWidth = 600
  const centered = eLeft - frozenWidth - (viewportWidth - stickyWidth - frozenWidth - eWidth) / 2

  Object.defineProperty(scroller, 'clientWidth', { value: viewportWidth, configurable: true })
  // 표 전체 좌표(stickyWidth + eLeft)보다는 작지만, 고정 열(44px) 뒤로 왼쪽 일부가 가려진 위치
  scroller.scrollLeft = eLeft - frozenWidth + 20

  // 소명 목록을 눌러 연결 셀(E1)로 이동하면 고정 열에 가려지지 않도록 왼쪽으로 당겨 가운데에 둔다.
  fireEvent.click(screen.getByRole('button', { name: /외주 일정 앞당김/ }))
  expect(scroller.scrollLeft).toBeLessThanOrEqual(eLeft - frozenWidth)
  expect(scroller.scrollLeft).toBeCloseTo(centered, 0)

  // 다시 왼쪽 끝으로 두고 방향키(ArrowRight)로 화면 밖 열(E1)에 들어가도 가로 스크롤이 따라간다.
  // 600px 화면에서는 E1이 처음부터 보이므로 그 다음 열(F1)로 옮겨 화면 밖 칸을 따라가는지 본다.
  const fWidth = widths[6]
  const fCentered = eLeft + eWidth - frozenWidth - (viewportWidth - stickyWidth - frozenWidth - fWidth) / 2
  const focus = vi.spyOn(cell('F1'), 'focus')
  scroller.scrollLeft = 0
  fireEvent.mouseDown(cell('E1'))
  fireEvent.keyDown(cell('E1'), { key: 'ArrowRight' })
  expect(scroller.scrollLeft).toBeCloseTo(fCentered, 0)
  expect(focus).toHaveBeenCalledWith({ preventScroll: true })
  expect(document.activeElement?.getAttribute('data-address')).toBe('F1')
})

test('소명 저장 직후 최신 개정으로 검토를 요청하고 수락 뒤 화면을 갱신하는 동안 중복 요청을 막는다', async () => {
  const server = installMockServer()
  const id = versionId(server, 'led-a', 3)
  const originalRequest = api.requestReview
  const request = vi.spyOn(api, 'requestReview')
  renderApp(`/versions/${id}/gaps`, 'u-a1', server)
  await screen.findByText(/가운데/)

  // 마지막 소명을 저장한 직후 reload 응답이 늦더라도, 검토 요청은 최신 reasons를 새로 읽어 보낸다.
  let releaseReload!: () => void
  let releaseSubmitted!: () => void
  const originalRecognition = api.recognition
  const recognitionSpy = vi.spyOn(api, 'recognition')
  fireEvent.mouseDown(cell('E3'))
  fireEvent.mouseEnter(cell('F3'))
  fireEvent.mouseUp(window)
  fireEvent.change(screen.getByLabelText('소명'), { target: { value: '저장 직후 즉시 요청' } })
  // saveReason 이후 reload()의 첫 호출(recognition)을 지연시킨다.
  recognitionSpy.mockImplementationOnce(() => new Promise((resolve) => {
    releaseReload = () => { void originalRecognition(id).then(resolve) }
  }))
  fireEvent.click(screen.getByRole('button', { name: '소명 저장(셀 연결)' }))
  expect(await screen.findByText('소명을 저장하고 2칸에 연결했습니다.')).toBeTruthy()

  // reload 완료 전이라도 검토 요청을 누르면 최신 소명 목록을 서버에서 읽어 409 없이 성공한다.
  request.mockImplementationOnce(async (id, input) => {
    const result = await originalRequest(id, input)
    recognitionSpy.mockImplementationOnce(() => new Promise((resolve) => {
      releaseSubmitted = () => { void originalRecognition(id).then(resolve) }
    }))
    return result
  })
  fireEvent.click(screen.getByRole('button', { name: '검토 요청' }))
  await screen.findByText('검토를 요청했습니다. 제출 현황에서 진행 상태를 볼 수 있습니다.')
  const sentIds = request.mock.calls[0][1].reason_revision_ids
  const serverReasons = await api.reasons(id)
  expect(sentIds).toHaveLength(serverReasons.length)
  const button = screen.getByRole<HTMLButtonElement>('button', { name: /검토 요청|제출 상태 갱신/ })
  expect(button.disabled).toBe(true)
  fireEvent.click(button)
  expect(request).toHaveBeenCalledTimes(1)
  releaseReload()
  releaseSubmitted()
  await screen.findByText(/검토 요청 완료/)
})

test('소명이 한 칸도 없으면 검토 요청을 비활성화하고 미소명 칸 수와 이동 단추를 안내한다', async () => {
  const server = installMockServer()
  const id = versionId(server, 'led-a', 3)
  server.db.reasons = server.db.reasons.filter((r) => r.document_version_id !== id)
  server.db.links = []
  renderApp(`/versions/${id}/gaps`, 'u-a1', server)

  const button = await screen.findByRole<HTMLButtonElement>('button', { name: '검토 요청' })
  expect(button.disabled).toBe(true)
  expect(screen.getByText(/미소명 4칸/)).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: '미소명 칸으로 이동' }))
  expect(screen.getByText('선택 1칸')).toBeTruthy()
})

test('검토·승인과 갭·소명 화면은 첫 진입 시 첫 미소명 갭으로 자동 이동하고 판단은 격자 위에 둔다', async () => {
  const server = installMockServer()
  const id = submitted(server, versionId(server, 'led-a', 3))
  renderApp(`/versions/${id}/gaps`, 'u-p1', server)

  // 첫 미소명 갭(E3)으로 자동 이동한다.
  await waitFor(() => expect(cellBar()).toContain('E3'))
  // 요약은 결론 한 줄과 내역 한 줄로 나눠 읽는다. 내역에 두 기준 중복 안내와 비교 기준 버전이 있다.
  const summary = screen.getByText(/^소명 대상 갭/).closest('p') as HTMLElement
  expect(summary.textContent).toMatch(/^소명 대상 갭 \d+칸 가운데 \d+칸에 소명이 연결됐습니다\.$/)
  const detail = screen.getByText(/두 기준은 같은 칸에 중복 집계될 수 있음/).closest('p') as HTMLElement
  expect(detail).not.toBe(summary)
  expect(detail.textContent).toMatch(/계획 대비 \d+칸 · 추정 변경 \d+칸 · 비교 기준 v\d+/)
  // 판단(승인·반려)은 격자 위 오른쪽에 있어 갭 셀 목록보다 앞에 온다.
  const decision = screen.getByRole('group', { name: '판단' })
  const gapHeading = screen.getByRole('heading', { name: /^갭 셀/ })
  expect(decision.compareDocumentPosition(gapHeading) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
})

test.each([
  [0, null, false, '산출 불가'],
  [2064, '0.0000', true, '산출 불가(데이터 확인 필요)'],
  [2064, '0.0000', false, '0.0%'],
] as const)('인식률 후보 %i칸, 비율 %s, 미등록 조직 여부 %s의 결과는 %s다', async (candidateCount, rate, missingOrganization, expected) => {
  const server = installMockServer()
  const id = versionId(server, 'led-a', 3)
  localStorage.setItem(MOCK_USER_KEY, 'u-a1')
  const recognition = await api.recognition(id)
  vi.spyOn(api, 'recognition').mockResolvedValue({
    ...recognition,
    parse_run: { ...recognition.parse_run, parse_run_candidate_cell_count: candidateCount, parse_run_recognized_cell_count: 0 },
    recognition_rate: rate,
    issues: missingOrganization ? [{ ...recognition.issues[0], parse_issue_issue_type: 'ORGANIZATION_NOT_FOUND' }] : recognition.issues,
  })
  renderApp(`/versions/${id}/recognition`, 'u-a1', server)

  expect(await screen.findByText(expected)).toBeTruthy()
  if (candidateCount > 0) expect(screen.getByText(/확정 0 \/ 후보 2,064칸/)).toBeTruthy()
})

test('인식 결과 머리는 원장·버전을 구분해 보이고 값마다 이름표를 붙인다', async () => {
  const server = installMockServer()
  renderApp(`/versions/${versionId(server, 'led-a', 3)}/recognition`, 'u-a1', server)

  const title = await screen.findByRole('heading', { level: 1 })
  expect(title.textContent).toMatch(/ · v3$/)
  const context = screen.getByLabelText('버전 정보')
  for (const name of ['파일', '올린 사람', '올린 시각', '비교 기준', '현재 반영']) expect(within(context).getByText(name)).toBeTruthy()
})

test('인식 결과 위쪽에는 검토·승인 열기 버튼 없이 탭으로 이동하고 아래 다음 단계 칸도 두지 않는다', async () => {
  const server = installMockServer()
  const id = versionId(server, 'led-a', 3)
  renderApp(`/versions/${id}/recognition`, 'u-p1', server)

  const reviewTab = await screen.findByRole('link', { name: '검토·승인' })
  expect(reviewTab.getAttribute('href')).toBe(`/versions/${id}/gaps`)
  const toolbar = screen.getAllByRole('link', { name: '원장·버전 계보' }).map((link) => link.closest('.page-toolbar')).find(Boolean) as HTMLElement
  expect(within(toolbar).queryByRole('link', { name: /열기$/ })).toBeNull()
  expect(screen.queryByRole('heading', { name: '다음 단계' })).toBeNull()
  expect(screen.queryByRole('link', { name: /으로$/ })).toBeNull()
})

test('확인 필요 칸 목록은 시트별로 나누고 셀 주소와 쉼표 숫자를 보인다', async () => {
  const server = installMockServer()
  const recognition = api.recognition
  vi.spyOn(api, 'recognition').mockImplementation(async (id) => {
    const data = await recognition(id)
    const [first, ...rest] = data.issues
    return { ...data, issues: [{ ...first, parse_issue_detail: { message: '합계 불일치 278592 → 270478' } }, ...rest] }
  })
  renderApp(`/versions/${versionId(server, 'led-a', 3)}/recognition`, 'u-a1', server)

  expect(await screen.findByText(/278,592 → 270,478/)).toBeTruthy()
  const list = screen.getByRole('region', { name: '확인 필요 칸' })
  expect(within(list).getAllByRole('group').length).toBeGreaterThan(0)
  expect(within(list).getAllByText(/^셀 /).length).toBeGreaterThan(0)
})

test('쉼표 넣기는 네 자리 이상 정수만 바꾸고 셀 주소와 소수는 그대로 둔다', async () => {
  const { withThousands } = await import('./RecognitionPanel')
  expect(withThousands('T11 합계 278592 → -270478, 비율 0.12345')).toBe('T11 합계 278,592 → -270,478, 비율 0.12345')
  expect(withThousands('머리글 2026-01, 지정 2026-03')).toBe('머리글 2026-01, 지정 2026-03')
  expect(withThousands('값이 12345.')).toBe('값이 12,345.')
})

test('검토·승인 격자는 끌기·Shift로 범위를 고르지 않고 평균·개수·합계를 보이지 않는다', async () => {
  const server = installMockServer()
  renderApp(`/versions/${submitted(server, versionId(server, 'led-a', 3))}/gaps`, 'u-p1', server)

  await screen.findByRole('grid')
  fireEvent.mouseDown(cell('F4'))
  fireEvent.mouseEnter(cell('F5'))
  fireEvent.mouseUp(window)
  fireEvent.keyDown(cell('F4'), { key: 'ArrowDown', shiftKey: true })

  expect(screen.queryByText(/^평균 /)).toBeNull()
  expect(screen.queryByText(/^개수 /)).toBeNull()
  expect(screen.queryByLabelText('상태 표시줄')?.textContent ?? '').not.toMatch(/합계/)
  expect(screen.getByRole('grid').getAttribute('aria-multiselectable')).toBeNull()
})

test('인식 결과 안내는 인식률 문장과 처리 규칙을 줄마다 나눠 보인다', async () => {
  const server = installMockServer()
  renderApp(`/versions/${versionId(server, 'led-a', 3)}/recognition`, 'u-a1', server)

  const rules = await screen.findByRole('list', { name: '확인 필요 처리 규칙' })
  expect(within(rules).getAllByRole('listitem').map((item) => item.textContent)).toEqual([
    '내용상 경고만 있으면 갭 탐지를 계속합니다.',
    '정상 해석이 안 되는 형식 오류는 제출 파일 전체를 막습니다.',
    '중복 키 의심은 확인 필요로 알리고 업로드를 계속합니다.',
    '원본이 틀렸다면 엑셀을 고쳐 새 버전으로 올리세요.',
  ])
  expect(screen.getByText(/확인 필요 3칸은 사람이 봐야 합니다/).closest('ul')).toBeNull()
})
