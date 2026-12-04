import { readFileSync } from 'node:fs'
import { fireEvent, screen, within } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import { ApiError } from '../api/client'
import { api } from '../api/endpoints'
import { gapsOf } from '../api/mock/engine'
import { installMockServer } from '../api/mock/server'
import { REASON_KIND, REVIEW_ACTION } from '../domain/codes'
import { renderApp, versionId } from '../test/app'

test('필터를 조직→원장→기준 순서로 배치하고, 조직 전환 시 해당 원장으로 조회한다', async () => {
  const server = installMockServer()
  const approved = server.db.ledgers.find((ledger) => ledger.ledger_id === 'led-a')!
  const unapproved = server.db.ledgers.find((ledger) => ledger.ledger_id === 'led-d')!
  server.db.ledgers = [unapproved, approved]
  const baseline = vi.spyOn(api, 'baseline')
  try {
    renderApp('/baseline', 'u-p1', server)
    expect(await screen.findByText(/조회 기준 버전/)).toBeTruthy()
    expect(baseline.mock.calls).toEqual([['led-a', undefined]])

    const combos = screen.getAllByRole<HTMLSelectElement>('combobox')
    expect(combos.map((el) => el.labels?.[0]?.textContent?.replace(el.textContent ?? '', '').trim())).toEqual(['조직', '원장', '기준'])
    expect(combos[0].value).toBe('org-a')
    expect(combos[1].value).toBe('led-a')

    fireEvent.change(screen.getByRole('combobox', { name: '조직' }), { target: { value: 'org-d' } })
    expect(await screen.findByText('승인된 버전이 없습니다')).toBeTruthy()
    expect(screen.getByRole<HTMLSelectElement>('combobox', { name: '원장' }).value).toBe('led-d')
  } finally {
    baseline.mockRestore()
  }
})

test('조직 담당자는 접근 가능한 조직만 보고, event 쿼리 딥링크는 조직·원장·기준을 모두 유지한다', async () => {
  const server = installMockServer()
  const v1Id = versionId(server, 'led-c', 1)
  const v1Approval = server.db.reviewEvents.find((e) => e.document_version_id === v1Id && e.review_event_action === REVIEW_ACTION.APPROVE)!
  renderApp(`/baseline?ledger=led-c&event=${v1Approval.review_event_id}`, 'u-c1', server)

  const lede = await screen.findByText(/조회 기준 버전/)
  expect(lede.textContent).toContain('v1')
  const orgSelect = screen.getByRole<HTMLSelectElement>('combobox', { name: '조직' })
  expect([...orgSelect.options].map((option) => option.value)).toEqual(['org-c'])
  expect(screen.getByRole<HTMLSelectElement>('combobox', { name: '원장' }).value).toBe('led-c')
  expect(screen.getByRole<HTMLSelectElement>('combobox', { name: '기준' }).value).toBe(v1Approval.review_event_id)
})

test('승인자 이름을 모를 때는 빈 대시 없이 승인 시각만 표시하고 금액에는 천 단위 쉼표를 붙인다', async () => {
  const server = installMockServer()
  const cell = server.db.cells.find((c) => c.cell_value_source_cell === 'E1')!
  cell.cell_value_recognition_status = 'NEEDS_REVIEW'
  cell.cell_value_normalized_value = '3418200'
  cell.cell_value_raw_value = '3418200'
  renderApp('/baseline?ledger=led-a', 'u-a1', server)

  const context = (await screen.findByText(/조회 기준 버전/)).closest('p')!
  expect(context.textContent).not.toContain('— 승인')
  expect(context.textContent).toMatch(/\d{2}-\d{2} \d{2}:\d{2} 승인$/)
  expect(screen.getByRole('gridcell', { name: /^E1 / }).textContent).toBe('3,418,200')
})

test('승인본이 있지만 격자를 가져오지 못하면 오류를 표시한다', async () => {
  const grid = vi.spyOn(api, 'grid').mockRejectedValueOnce(new ApiError('NOT_FOUND', '승인본의 격자를 찾을 수 없습니다.', 404))
  try {
    renderApp('/baseline?ledger=led-a')

    expect((await screen.findByRole('alert')).textContent).toContain('승인본의 격자를 찾을 수 없습니다.')
    expect(screen.queryByText('승인된 버전이 없습니다')).toBeNull()
  } finally {
    grid.mockRestore()
  }
})

test('원본 엑셀 내려받기를 기준 선택/격자 영역에 두고 선택 전 준비 문구 없이 범위 합계·접근성을 유지한다', async () => {
  const server = installMockServer()
  renderApp('/baseline?ledger=led-a', 'u-p1', server)

  await screen.findByText(/조회 기준 버전/)
  const download = screen.getByRole('button', { name: '원본 엑셀 내려받기' })
  expect(download.className).toContain('primary')
  expect(download.closest('.page-head')).toBeNull()
  expect(download.closest('.baseline-filters')).not.toBeNull()

  const outlookCard = screen.getByRole('group', { name: '연간 전망(실적+추정)' })
  expect(outlookCard.getAttribute('data-tone')).toBeNull()
  expect(screen.queryByRole('button', { name: '기준 버전 설명 보기' })).toBeNull()

  // 선택 전 상태 표시줄에 '준비' 문구가 없다.
  const statusBar = screen.getByRole('status', { name: '상태 표시줄' })
  expect(within(statusBar).queryByText('준비')).toBeNull()

  // 두 칸 이상 선택 시 평균·개수·합계는 그대로 표시된다.
  const cellC1 = screen.getByRole('gridcell', { name: /^C1 / })
  fireEvent.mouseDown(cellC1)
  fireEvent.keyDown(cellC1, { key: 'ArrowRight', shiftKey: true })
  expect(within(statusBar).getByText(/평균/)).toBeTruthy()
  expect(within(statusBar).getByText(/개수 2/)).toBeTruthy()
  expect(within(statusBar).getByText(/합계/)).toBeTruthy()
})

test('기존 승인 버전의 소명 요약을 API 근거 값으로 표시하고 소명 조회 실패 시에도 격자를 유지한다', async () => {
  const server = installMockServer()
  const v2Id = versionId(server, 'led-c', 2)
  const v2 = server.db.versions.find((v) => v.document_version_id === v2Id)!
  const gap = gapsOf(server.db, v2).gaps[0]!
  server.db.reasons = [
    ...server.db.reasons,
    { gap_reason_id: 'reason-c-v2', document_version_id: v2Id, app_user_id: 'u-c1', gap_reason_created_at: '2026-11-08T10:00:00+09:00' },
  ]
  server.db.revisions = [
    ...server.db.revisions,
    {
      reason_revision_id: 'rr-c-orig', gap_reason_id: 'reason-c-v2', reason_revision_revision_no: 1,
      reason_revision_reason_kind: REASON_KIND.ORIGINAL, based_on_reason_revision_id: null,
      reason_revision_content: '4월 외주 일정 앞당김(원문)', app_user_id: 'u-c1',
      reason_revision_written_at: '2026-11-08T10:00:00+09:00', reason_revision_submitted_at: '2026-11-08T11:00:00+09:00',
      reason_revision_updated_at: '2026-11-08T11:00:00+09:00', reason_revision_row_version: 1,
    },
    {
      reason_revision_id: 'rr-c-plan', gap_reason_id: 'reason-c-v2', reason_revision_revision_no: 2,
      reason_revision_reason_kind: REASON_KIND.PLANNING, based_on_reason_revision_id: 'rr-c-orig',
      reason_revision_content: '4월 외주 계약 선집행 반영(정리본)', app_user_id: 'u-p1',
      reason_revision_written_at: '2026-11-08T13:00:00+09:00', reason_revision_submitted_at: null,
      reason_revision_updated_at: '2026-11-08T13:00:00+09:00', reason_revision_row_version: 1,
    },
  ]
  server.db.links = [
    ...server.db.links,
    { reason_gap_id: 'rg-c-v2', reason_revision_id: 'rr-c-orig', gap_cell_id: gap.gap_cell_id },
  ]

  renderApp('/baseline?ledger=led-c', 'u-p1', server)
  const summary = await screen.findByRole('region', { name: '소명 요약' })
  expect(await within(summary).findByText('4월 외주 계약 선집행 반영(정리본)')).toBeTruthy()
  expect(summary.textContent).toContain('소명 1건')
  expect(summary.textContent).toContain('1칸')
  expect(summary.textContent).toContain('외주용역비')
})

test('소명 요약 조회가 실패해도 기준 버전 격자는 유지하고 비차단 오류를 표시한다', async () => {
  const reasons = vi.spyOn(api, 'reasons').mockRejectedValueOnce(new ApiError('SERVER_ERROR', '소명 조회 일시 오류', 500))
  try {
    renderApp('/baseline?ledger=led-a', 'u-p1')
    expect(await screen.findByRole('gridcell', { name: /^E1 / })).toBeTruthy()
    const summary = screen.getByRole('region', { name: '소명 요약' })
    expect(await within(summary).findByText(/소명 요약을 불러오지 못했습니다/)).toBeTruthy()
  } finally {
    reasons.mockRestore()
  }
})

test('같은 조직의 다른 원장 전환과 기준 버전 선택 변경이 URL과 화면에 반영된다', async () => {
  const server = installMockServer()
  const v1Id = versionId(server, 'led-c', 1)
  const v1Approval = server.db.reviewEvents.find((e) => e.document_version_id === v1Id && e.review_event_action === REVIEW_ACTION.APPROVE)!
  server.db.ledgers = [
    ...server.db.ledgers,
    {
      ...server.db.ledgers.find((l) => l.ledger_id === 'led-c')!,
      ledger_id: 'led-c-2025',
      ledger_planning_year: 2025,
      plan_review_event_id: null,
      current_review_event_id: null,
      ledger_name: 'ORG-C · 첨부1 · 2025',
    },
  ]

  renderApp('/baseline?ledger=led-c', 'u-p1', server)
  expect((await screen.findByText(/조회 기준 버전/)).textContent).toContain('v2')

  const baselineSelect = screen.getByRole<HTMLSelectElement>('combobox', { name: '기준' })
  expect([...baselineSelect.options].map((option) => option.textContent)).toEqual(['최신 승인본', 'v1', 'v2'])
  expect(baselineSelect.value).toBe('')
  fireEvent.change(baselineSelect, { target: { value: v1Approval.review_event_id } })
  expect((await screen.findByText(/조회 기준 버전/)).textContent).toContain('v1')
  expect(screen.getByTestId('location').textContent).toContain(`event=${v1Approval.review_event_id}`)

  fireEvent.change(screen.getByRole('combobox', { name: '원장' }), { target: { value: 'led-c-2025' } })
  expect(await screen.findByText('승인된 버전이 없습니다')).toBeTruthy()
  expect(screen.getByTestId('location').textContent).not.toContain('event=')
})

function contrastRatio(fgHex: string, bgHex: string): number {
  const luminance = (hex: string) => {
    const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b
  }
  const [l1, l2] = [luminance(fgHex), luminance(bgHex)].sort((a, b) => b - a)
  return (l1 + 0.05) / (l2 + 0.05)
}

function mixHex(aHex: string, bHex: string, aWeight: number): string {
  const ch = (hex: string, i: number) => parseInt(hex.slice(i, i + 2), 16)
  return '#' + [1, 3, 5].map((i) => Math.round(ch(aHex, i) * aWeight + ch(bHex, i) * (1 - aWeight)).toString(16).padStart(2, '0')).join('')
}

test('기준 버전과 격자 헤더 색 토큰은 라이트·다크 모드 모두 WCAG AA(4.5:1) 대비를 충족한다', () => {
  const gridCss = readFileSync(`${import.meta.dirname}/../styles/grid/spreadsheet.css`, 'utf8')
  const tokensCss = readFileSync(`${import.meta.dirname}/../styles/tokens.css`, 'utf8')
  const gridVar = (name: string) => gridCss.match(new RegExp(`${name}:\\s*(#[0-9a-fA-F]{6})`))![1]
  const themePair = (name: string) => {
    const raw = (token: string) => tokensCss.match(new RegExp(`${token}:\\s*([^;]+);`))![1]
    const value = raw(name).replace(/var\((--[\w-]+)\)/g, (_, token: string) => raw(token))
    const match = value.match(/light-dark\((#[0-9a-fA-F]{6}),\s*(#[0-9a-fA-F]{6})\)/)!
    return [match[1], match[2]] as const
  }

  // 격자는 다크 모드에서도 밝은 시트를 유지한다.
  expect(gridCss).toContain('color-scheme: light;')
  const xlHead = gridVar('--xl-head')
  const xlHeadInk = gridVar('--xl-head-ink')
  const xlSheet = gridVar('--xl-sheet')
  const xlGreen = gridVar('--xl-green')
  const xlGreenInk = gridVar('--xl-green-ink')
  const xlHeadActive = mixHex(xlGreen, '#ffffff', 0.16)
  expect(contrastRatio(xlHeadInk, xlHead)).toBeGreaterThanOrEqual(4.5)
  expect(contrastRatio(xlGreenInk, xlHeadActive)).toBeGreaterThanOrEqual(4.5)
  expect(contrastRatio(xlGreenInk, xlSheet)).toBeGreaterThanOrEqual(4.5)
  expect(gridCss).toMatch(/\.grid thead tr:first-child th\.active\s*\{[^}]*color:\s*var\(--xl-green-ink\)/)
  expect(gridCss).toMatch(/\.grid tbody th\.active\s*\{[^}]*color:\s*var\(--xl-green-ink\)/)
  expect(gridCss).toMatch(/\.grid \.muted\s*\{[^}]*color:\s*#525c56/)

  // 페이지·필터·카드 헤더 토큰: 라이트(0)·다크(1) 모드 모두 4.5:1 이상
  const bg = themePair('--cellsure-color-background-canvas')
  const card = themePair('--color-background-card')
  const ink = themePair('--color-text-primary')
  const muted = themePair('--color-text-secondary')
  for (const mode of [0, 1] as const) {
    expect(contrastRatio(ink[mode], bg[mode])).toBeGreaterThanOrEqual(4.5)
    expect(contrastRatio(muted[mode], bg[mode])).toBeGreaterThanOrEqual(4.5)
    expect(contrastRatio(ink[mode], card[mode])).toBeGreaterThanOrEqual(4.5)
    expect(contrastRatio(muted[mode], card[mode])).toBeGreaterThanOrEqual(4.5)
  }
})
