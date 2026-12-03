import { readFileSync } from 'node:fs'
import { screen, within } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { api } from '../api/endpoints'
import { installMockServer } from '../api/mock/server'
import { MOCK_USER_KEY } from '../api/mock/shared'
import type { GapCell, Submission } from '../api/schema'
import { REVIEW_ACTION, WORKFLOW } from '../domain/codes'
import { renderApp } from '../test/app'

afterEach(() => {
  vi.restoreAllMocks()
})

const rowOf = (name: string) => screen.getByRole('rowheader', { name }).closest('tr')!

test('제출 현황은 부제를 없애고 회차를 크게 표시하며 새로 고침 버튼과 2단 요약을 분명하게 보여 준다(UI-09)', async () => {
  renderApp('/submissions', 'u-p1')

  await screen.findByRole('rowheader', { name: 'ORG-A' })
  expect(screen.queryByText(/조직별 제출·소명·검토 단계를 확인하고/)).toBeNull()
  const cycleEl = document.querySelector('.submission-cycle')
  expect(cycleEl?.textContent).toContain('2026년 11월 회차')
  const refresh = screen.getByRole('button', { name: '제출 현황 새로 고침' })
  expect(refresh.className).toContain('submission-refresh')
  expect(refresh.querySelector('svg')).toBeTruthy()

  // 전 조직 소명 연결 집계와 셀 통계 열 제거
  expect(screen.queryByRole('group', { name: '소명 연결' })).toBeNull()
  expect(screen.queryByRole('columnheader', { name: /소명 연결/ })).toBeNull()
  expect(within(rowOf('ORG-A')).queryByText(/미소명 \d+칸/)).toBeNull()

  // 내 차례(내 조치 대상)와 전체 업무 단계 문구가 분명하다
  expect(screen.getByRole('group', { name: '내 차례' }).textContent).toMatch(/검토 큐|승인·반려/)
  expect(screen.getByRole('group', { name: '전체 업무 단계' }).textContent).toMatch(/제출|승인/)
  expect(screen.getByRole('img', { name: /전체 업무 단계:/ })).toBeTruthy()
})

test('제출 현황 최근 알림은 AGENT_PROPOSAL 등 enum을 받은 알림 한글 표기와 맞춘다(UI-09)', async () => {
  const server = installMockServer()
  localStorage.setItem(MOCK_USER_KEY, 'u-p1')
  const original = await api.submissions(server.db.cycles[0].collection_cycle_id)
  const mocked: Submission[] = original.map((sub, idx) => ({
    ...sub,
    notifications: [
      {
        notification_id: `n-kind-${idx}`,
        document_version_id: sub.versions.at(-1)?.document_version_id ?? 'ver-none',
        organization_member_id: 'om-1',
        review_event_id: null,
        gap_comparison_id: null,
        app_user_id: null,
        notification_kind: (['AGENT_PROPOSAL', 'REJECTED', 'REMINDER', 'UNKNOWN_FUTURE'] as const)[idx] ?? 'PING',
        notification_status: 'SENT',
        notification_attempt_count: 1,
        notification_scheduled_at: '2026-11-08T16:00:00+09:00',
        notification_sent_at: '2026-11-08T16:00:00+09:00',
        notification_updated_at: '2026-11-08T16:00:00+09:00',
        notification_row_version: 1,
      },
    ],
  }))
  vi.spyOn(api, 'submissions').mockResolvedValue(mocked)

  renderApp('/submissions', 'u-p1', server)
  await screen.findByRole('rowheader', { name: 'ORG-A' })

  expect(rowOf('ORG-A').querySelector('[data-label="최근 알림"]')?.textContent).toMatch(/^Agent 제안 /)
  expect(within(rowOf('ORG-A')).queryByText(/AGENT_PROPOSAL/)).toBeNull()
  expect(rowOf('ORG-B').querySelector('[data-label="최근 알림"]')?.textContent).toMatch(/^반려 /)
  expect(rowOf('ORG-C').querySelector('[data-label="최근 알림"]')?.textContent).toMatch(/^리마인드 /)
  expect(rowOf('ORG-D').querySelector('[data-label="최근 알림"]')?.textContent).toMatch(/^알림 /)
  expect(within(rowOf('ORG-D')).queryByText(/UNKNOWN_FUTURE/)).toBeNull()
})

test('제출 현황 상태별 CTA는 모호한 "버전 열기" 대신 도착 화면을 알 수 있는 문구를 쓴다(UI-09)', async () => {
  const server = installMockServer()
  const makeGap = (id: string, cellId: string, exceeds: boolean): GapCell => ({
    gap_cell_id: id, gap_comparison_id: 'cmp-1', baseline_cell_value_id: 'base-1', current_cell_value_id: cellId,
    gap_cell_match_key: id, gap_cell_change_kind: 'CHANGED', gap_cell_delta_value: '10', gap_cell_delta_rate: '0.1', gap_cell_exceeds_threshold: exceeds,
  })
  const makeSub = (index: number, status: string, opts: { gaps?: GapCell[]; linked?: boolean; requested?: boolean; rejectedComment?: string } = {}): Submission => {
    const target = server.db.targets[index]
    const ledger = server.db.ledgers.find((l) => l.ledger_id === target.ledger_id)!
    const vId = `ver-cta-${index}`
    const gaps = opts.gaps ?? []
    return {
      target,
      ledger,
      versions: [{
        document_version_id: vId, ledger_id: ledger.ledger_id, file_asset_id: 'f-1', cycle_target_id: target.cycle_target_id,
        document_version_version_no: 2, comparison_baseline_review_event_id: null, document_version_upload_comment: '', document_version_actual_through_month: 8,
        document_version_workflow_status: status, app_user_id: 'u-a1', document_version_created_at: '2026-11-08T09:00:00+09:00',
        previous_document_version_id: null, superseded_by_document_version_id: null, plan_baseline_review_event_id: null,
        document_version_updated_at: '2026-11-08T09:00:00+09:00', document_version_row_version: 1,
      }],
      review_events: [
        ...(opts.requested ? [{
          review_event_id: `ev-sub-${index}`, document_version_id: vId, parse_run_id: null, review_event_action: REVIEW_ACTION.SUBMIT,
          review_event_from_status: WORKFLOW.PENDING, review_event_to_status: WORKFLOW.PENDING, previous_approval_review_event_id: null,
          revoked_review_event_id: null, review_event_review_comment: null, app_user_id: 'u-a1', review_event_acted_at: '2026-11-08T10:00:00+09:00',
        }] : []),
        ...(opts.rejectedComment ? [{
          review_event_id: `ev-rej-${index}`, document_version_id: vId, parse_run_id: null, review_event_action: REVIEW_ACTION.REJECT,
          review_event_from_status: WORKFLOW.PENDING, review_event_to_status: WORKFLOW.REJECTED, previous_approval_review_event_id: null,
          revoked_review_event_id: null, review_event_review_comment: opts.rejectedComment, app_user_id: 'u-p1', review_event_acted_at: '2026-11-08T11:00:00+09:00',
        }] : []),
      ],
      reasons: opts.linked && gaps[0] ? [{
        reason: { gap_reason_id: `r-${index}`, document_version_id: vId, app_user_id: 'u-a1', gap_reason_created_at: '2026-11-08T09:30:00+09:00' },
        revisions: [], links: [{ reason_gap_id: `rg-${index}`, reason_revision_id: `rr-${index}`, gap_cell_id: gaps[0].gap_cell_id }], account_amounts: [],
      }] : [],
      gaps,
      notifications: [],
    }
  }

  const plannerRows = [
    makeSub(0, WORKFLOW.PENDING), // 갭 비교 전
    makeSub(1, WORKFLOW.REJECTED, { gaps: [makeGap('g-r', 'c-r', true)], rejectedComment: '보완 필요' }), // 반려
    makeSub(2, WORKFLOW.APPROVED, { gaps: [makeGap('g-a', 'c-a', false)] }), // 승인
    makeSub(3, WORKFLOW.PENDING, { gaps: [makeGap('g-q', 'c-q', true)], linked: true, requested: true }), // 검토 큐
  ]
  vi.spyOn(api, 'submissions').mockResolvedValue(plannerRows)
  vi.spyOn(api, 'gaps').mockResolvedValue({ version_id: 'ver-cta-0', comparisons: [], gaps: [] } as never)

  renderApp('/submissions', 'u-p1', server)
  await screen.findByRole('rowheader', { name: 'ORG-A' })

  expect(screen.queryByRole('link', { name: '버전 열기' })).toBeNull()
  expect(within(rowOf('ORG-A')).getByRole('link', { name: '인식 결과 보기' }).getAttribute('href')).toBe('/versions/ver-cta-0/recognition')
  expect(within(rowOf('ORG-B')).getByRole('link', { name: '반려·소명 보기' }).getAttribute('href')).toBe('/versions/ver-cta-1/gaps')
  expect(within(rowOf('ORG-C')).getByRole('link', { name: '승인·소명 보기' }).getAttribute('href')).toBe('/versions/ver-cta-2/gaps')
  expect(within(rowOf('ORG-D')).getByRole('link', { name: '검토하기' }).getAttribute('href')).toBe('/versions/ver-cta-3/gaps')

  // 조직 담당자 시점: 소명 완료(요청 전), 검토 큐, 승인, 비교 전
  document.body.innerHTML = ''
  const orgRows = [
    makeSub(0, WORKFLOW.PENDING, { gaps: [makeGap('g-done', 'c-done', true)], linked: true }),
    { ...makeSub(0, WORKFLOW.PENDING, { gaps: [makeGap('g-ok', 'c-ok', false)] }), target: { ...server.db.targets[0], cycle_target_id: 't-org-1' }, versions: [{ ...makeSub(0, WORKFLOW.PENDING).versions[0], document_version_id: 'ver-org-1' }] },
    { ...makeSub(0, WORKFLOW.APPROVED, { gaps: [makeGap('g-app', 'c-app', false)] }), target: { ...server.db.targets[0], cycle_target_id: 't-org-2' }, versions: [{ ...makeSub(0, WORKFLOW.APPROVED).versions[0], document_version_id: 'ver-org-2' }] },
    { ...makeSub(0, WORKFLOW.PENDING), target: { ...server.db.targets[0], cycle_target_id: 't-org-3' }, versions: [{ ...makeSub(0, WORKFLOW.PENDING).versions[0], document_version_id: 'ver-org-3' }] },
  ]
  vi.spyOn(api, 'submissions').mockResolvedValue(orgRows)
  renderApp('/submissions', 'u-a1', server)
  const trs = await screen.findAllByRole('rowheader', { name: 'ORG-A' })

  expect(screen.queryByRole('link', { name: '버전 열기' })).toBeNull()
  expect(within(trs[0].closest('tr')!).getByRole('link', { name: '검토 요청하기' }).getAttribute('href')).toBe('/versions/ver-cta-0/gaps')
  expect(within(trs[1].closest('tr')!).getByRole('link', { name: '갭·소명 보기' }).getAttribute('href')).toBe('/versions/ver-org-1/gaps')
  expect(within(trs[2].closest('tr')!).getByRole('link', { name: '승인·소명 보기' }).getAttribute('href')).toBe('/versions/ver-org-2/gaps')
  expect(within(trs[3].closest('tr')!).getByRole('link', { name: '인식 결과 보기' }).getAttribute('href')).toBe('/versions/ver-org-3/recognition')
})

test('제출 현황 CSS는 1152px에서 우측 고정 할 일 열이 최근 알림을 덮지 않도록 sticky 고정을 두지 않는다(G2-M01)', () => {
  const css = readFileSync(`${import.meta.dirname}/../styles/submissions.css`, 'utf8')
  expect(css).not.toMatch(/position:\s*sticky/)
})
