import { readFileSync } from 'node:fs'
import { fireEvent, screen } from '@testing-library/react'
import { expect, test } from 'vitest'
import { addReviewEvent } from '../api/mock/db'
import { installMockServer } from '../api/mock/server'
import { REVIEW_ACTION, WORKFLOW } from '../domain/codes'
import { renderApp, versionId } from '../test/app'

const reviewLink = () => screen.findByRole('link', { name: '상세 보기' })

test('계보에서 소명 전 버전은 경영기획 검토 단추를 강조하지 않는다', async () => {
  const server = installMockServer()
  const id = versionId(server, 'led-a', 3)
  server.db.reviewEvents = server.db.reviewEvents.filter((e) => !(e.document_version_id === id && e.review_event_action === REVIEW_ACTION.SUBMIT))
  renderApp('/ledgers/led-a', 'u-p1', server)

  expect(await screen.findByText(/소명 전입니다/)).toBeTruthy()
  expect((await reviewLink()).className).not.toContain('primary')
})

test('계보에서 검토 요청한 버전은 경영기획 검토 단추를 강조한다', async () => {
  const server = installMockServer()
  addReviewEvent(server.db, { versionId: versionId(server, 'led-a', 3), action: REVIEW_ACTION.SUBMIT, toStatus: WORKFLOW.PENDING, actorId: 'u-a1', at: '2026-11-08T09:00:00Z' })
  renderApp('/ledgers/led-a', 'u-p1', server)

  const link = await reviewLink()
  await screen.findByText(/검토 큐에 있습니다/)
  expect(link.className).toContain('primary')
})

test('계보의 반려 버전은 최신 반려본이면 소명 보완 재요청을, 아니면 새 버전 업로드를 안내한다', async () => {
  const server = installMockServer()
  renderApp('/ledgers/led-b', 'u-b1', server)
  expect(await screen.findByText(/소명을 보완해 검토를 재요청하세요/)).toBeTruthy()
})

test('계보에서 최신이 아닌 반려 버전은 새 버전 업로드만 안내한다', async () => {
  const server = installMockServer()
  renderApp('/ledgers/led-a', 'u-a1', server)
  fireEvent.click(await screen.findByRole('button', { name: /^v2/ }))
  expect(await screen.findByText(/엑셀을 고쳐 새 버전으로 올려야 합니다/)).toBeTruthy()
})

test('다른 조직 원장에 접근해 403이면 새 버전 올리기 링크를 숨긴다', async () => {
  renderApp('/ledgers/led-b', 'u-a1')

  expect(await screen.findByText('볼 수 없는 자료입니다')).toBeTruthy()
  expect(screen.queryByRole('link', { name: '새 버전 올리기' })).toBeNull()
})

test('볼 수 있는 원장을 불러오면 해당 원장으로 가는 새 버전 올리기 링크를 보인다', async () => {
  renderApp('/ledgers/led-a', 'u-a1')

  const upload = await screen.findByRole('link', { name: '새 버전 올리기' })
  expect(upload.getAttribute('href')).toBe('/upload?ledger=led-a')
})

test('주소에 원장이 없으면 승인본이 있는 첫 원장을 연다', async () => {
  const server = installMockServer()
  const unapproved = server.db.ledgers.find((l) => l.current_review_event_id == null)!
  server.db.ledgers = [unapproved, ...server.db.ledgers.filter((l) => l !== unapproved)]
  renderApp('/ledgers', 'u-p1', server)

  const select = await screen.findByRole<HTMLSelectElement>('combobox', { name: '원장' })
  expect(select.value).not.toBe(unapproved.ledger_id)
  expect(server.db.ledgers.find((l) => l.ledger_id === select.value)?.current_review_event_id).not.toBeNull()
})

test('계보 상세는 정보 위계와 간결한 기준 설명, 내려받기·비교 단추 모양과 주 행동을 갖춘다', async () => {
  const server = installMockServer()
  renderApp('/ledgers/led-a', 'u-p1', server)

  const detail = await screen.findByRole('region', { name: 'v3 상세' })
  expect(detail.textContent).toContain('재제출')
  expect(detail.textContent).toContain('직전 달 마감 승인본(없으면 추정 비교 생략)')
  expect(detail.textContent).toContain('연초 승인 계획')
  // 중첩 괄호 장문 설명을 제거한다.
  expect(detail.textContent).not.toContain('연초 계획(연초 승인본, 계획 대비 갭 비교)')
  const download = screen.getByRole('button', { name: '원본 엑셀 내려받기' })
  expect(download.className).toBe('btn')
  expect(download.querySelector('svg')).not.toBeNull()
  const compareButton = screen.getByRole<HTMLButtonElement>('button', { name: '차이 표 보기' })
  expect(compareButton.disabled).toBe(true)

  // 승인본 선택 시 헤더에 현재 반영 표시와 함께 '기준 버전으로 보기'가 주 행동이 된다.
  fireEvent.click(screen.getByRole('button', { name: /^v1/ }))
  const v1Detail = await screen.findByRole('region', { name: 'v1 상세' })
  expect(v1Detail.textContent).toContain('현재 반영')
  const baselineLink = await screen.findByRole('link', { name: '기준 버전으로 보기' })
  expect(baselineLink.className).toContain('primary')
})

test('조직 담당자가 경영기획 승인본을 볼 때 승인자 미표시 대시 없이 승인 시각만 보여 준다', async () => {
  const server = installMockServer()
  renderApp('/ledgers/led-a', 'u-a1', server)

  fireEvent.click(await screen.findByRole('button', { name: /^v1/ }))
  const detail = await screen.findByRole('region', { name: 'v1 상세' })
  expect(detail.textContent).not.toContain('— ·')
  expect(detail.textContent).toContain('현재 반영')
})

test('접근 가능한 원장이 없으면 빈 상태를 표시한다', async () => {
  const server = installMockServer()
  server.db.ledgers = []
  renderApp('/ledgers', 'u-p1', server)

  expect(await screen.findByRole('heading', { name: '볼 수 있는 원장이 없습니다' })).toBeTruthy()
})

test('두 버전 비교에서 차이 있는 행만 보기 필터와 차이 절댓값 정렬을 지원한다', async () => {
  const server = installMockServer()
  const leftId = versionId(server, 'led-a', 1)
  const rightId = versionId(server, 'led-a', 3)
  server.db.versions.find((v) => v.document_version_id === leftId)!.document_version_upload_comment = ''
  renderApp(`/ledgers/led-a/compare?left=${leftId}&right=${rightId}`, 'u-p1', server)

  const table = await screen.findByRole('table')
  const leftSelect = screen.getByRole<HTMLSelectElement>('combobox', { name: '버전 A' })
  expect(leftSelect.selectedOptions[0]?.textContent?.trim()).toBe('v1')

  const onlyChanged = screen.getByRole('checkbox', { name: '차이 있는 행만 보기' })
  expect(onlyChanged).toBeTruthy()
  fireEvent.click(onlyChanged)

  const deltaHeader = screen.getByRole('button', { name: '차이 (천원)' })
  fireEvent.click(deltaHeader)
  expect(deltaHeader.closest('th')?.getAttribute('aria-sort')).toBe('descending')
  expect(table.querySelectorAll('tbody tr').length).toBeGreaterThan(0)
})

test('계보의 버전 상세는 인식 결과와 갭·소명을 상세 보기 하나로 연다', async () => {
  const server = installMockServer()
  const id = versionId(server, 'led-a', 3)
  renderApp('/ledgers/led-a', 'u-p1', server)

  const detail = await reviewLink()
  expect(detail.getAttribute('href')).toBe(`/versions/${id}/gaps`)
  expect(screen.queryByRole('link', { name: '인식 결과 열기' })).toBeNull()
  expect(screen.queryByRole('link', { name: /갭·소명 (검토하기|열기)/ })).toBeNull()
})

test('계보 트리는 화면 아래까지 늘리고 상세는 내용 높이만큼, 트리와 반려·재제출 안내는 넘치면 스크롤한다(12/4 FE 정리)', async () => {
  renderApp('/ledgers', 'u-p1')
  await screen.findByRole('list', { name: '버전 계보(최신순)' })
  expect(document.querySelector('.main')?.classList.contains('fill')).toBe(true)

  const css = readFileSync(`${import.meta.dirname}/../styles/ledgers.css`, 'utf8')
  expect(css).toMatch(/\.main\.fill > \.lineage\s*\{[^}]*flex:\s*1;[^}]*min-height:\s*0;/)
  expect(css).toMatch(/\.lineage > \.timeline\s*\{[^}]*overflow-y:\s*auto;/)
  // 상세 칸은 내용 높이만큼(큰 화면에서 아래 공백 없음), 화면보다 길면 칸 안에서 스크롤
  expect(css).toMatch(/\.lineage > \.version-detail\s*\{[^}]*align-self:\s*start;[^}]*max-height:\s*100%;[^}]*overflow-y:\s*auto;/)
  // 반려 사유·재제출 안내는 최대 높이를 넘으면 그 안에서 스크롤
  expect(css).toMatch(/\.lineage \.version-detail-notice\s*\{[^}]*max-height:\s*[^;]+;[^}]*overflow-y:\s*auto;/)
  // 트리 칸도 오른쪽 상세처럼 흰 카드이고, 고른 버전은 강조색 배경으로 바뀐다
  expect(css).toMatch(/\.lineage > \.timeline\s*\{[^}]*background:\s*var\(--color-background-card\);/)
  expect(css).toMatch(/\.timeline button\[aria-pressed='true'\]\s*\{[^}]*background:\s*var\(--color-accent-muted\);/)
  const responsive = readFileSync(`${import.meta.dirname}/../styles/responsive/layout.css`, 'utf8')
  expect(responsive).toMatch(/\.lineage > \.timeline, \.lineage > \.version-detail\s*\{[^}]*overflow:\s*visible;/)
})

test('원장 선택에는 원장 이름이 조직_연도로 보인다', async () => {
  renderApp('/ledgers', 'u-p1')
  const select = await screen.findByRole('combobox', { name: '원장' })
  expect([...select.querySelectorAll('option')].map((o) => o.textContent)).toContain('ORG-A_2026')
  expect(screen.queryByText(/첨부1/)).toBeNull()
})
