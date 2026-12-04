import { describe, expect, it } from 'vitest'
import type { ReasonRevision, Submission } from '../api/types'
import { thread } from '../test/fixtures'
import { buildInboxItems, latestOriginalRevision, splitByPlaceholder } from './thread'

const NOW = new Date('2026-12-02T09:00:00Z')

function submission(over: { status: string | null; ping?: boolean; submit?: boolean; linked?: boolean; rejectComment?: string }): Submission {
  const gap = { gap_cell_id: '10', gap_comparison_id: '3', baseline_cell_value_id: null, current_cell_value_id: null, gap_cell_match_key: 'S|O|62310|K|2026-09-01', gap_cell_change_kind: 'CHANGED', gap_cell_delta_value: '5000', gap_cell_delta_rate: '0.1', gap_cell_exceeds_threshold: true }
  const event = (action: string, comment: string | null) => ({ review_event_id: action, document_version_id: '3', parse_run_id: '3', review_event_action: action, review_event_from_status: null, review_event_to_status: null, review_event_review_comment: comment, app_user_id: '1', review_event_acted_at: '2026-12-01T16:34:21Z' })
  return {
    target: { cycle_target_id: '33', collection_cycle_id: '9', ledger_id: '3', cycle_target_requested_at: '2026-12-01T05:34:26Z' },
    ledger: { ledger_id: '3', organization_id: '3', template_id: '1', ledger_planning_year: 2026, plan_review_event_id: null, current_review_event_id: null, ledger_name: '기업문화센터 첨부1 2026' },
    versions: [{ document_version_id: '3', ledger_id: '3', document_version_version_no: 3, document_version_workflow_status: over.status, app_user_id: '5', document_version_created_at: '2026-12-01T16:26:12Z', document_version_updated_at: '2026-12-01T16:34:21Z', document_version_row_version: 10 }],
    review_events: [
      ...(over.submit ? [event('SUBMIT', null)] : []),
      ...(over.rejectComment ? [event('REJECT', over.rejectComment)] : []),
    ],
    reasons: over.linked ? [{ reason: { gap_reason_id: '1', document_version_id: '3', app_user_id: '5', gap_reason_created_at: '2026-12-01T16:30:00Z' }, revisions: [], links: [{ reason_gap_id: '1', reason_revision_id: '1', gap_cell_id: '10' }] }] : [],
    gaps: [gap],
    notifications: over.ping ? [{ notification_id: '2', document_version_id: '3', notification_kind: 'PING', notification_status: 'PENDING', notification_scheduled_at: '2026-12-01T16:26:12Z' }] : [],
  } as unknown as Submission
}

const build = (s: Submission, role: string, dueAt: string | null = null) =>
  buildInboxItems({ threads: [], submissions: [s], role, dueAt, now: NOW })[0]

describe('제출 건 → 목록 항목', () => {
  it('반려된 건은 반려 사유를 요약으로, 담당자에게는 확인 1건', () => {
    const item = build(submission({ status: 'REJECTED', rejectComment: '근거 보완' }), 'ORG_MEMBER')
    expect(item.lastText).toBe('반려 · 근거 보완')
    expect(item.pendingCount).toBe(1)
    expect(item.title).toBe('기업문화센터 첨부1 2026 v3')
  })

  it('승인 완료 건은 확인할 것이 없고 승인 완료 태그만 붙는다', () => {
    const item = build(submission({ status: 'APPROVED' }), 'PLANNER', '2026-12-03T09:00:00Z')
    expect(item.lastText).toBe('경영기획 최종 승인 완료')
    expect(item.pendingCount).toBe(0)
    expect(item.tags.map((t) => t.label)).toEqual(['승인 완료'])
  })

  it('소명을 낸 검토 대기 건은 경영기획에게 확인 1건', () => {
    const planner = build(submission({ status: 'PENDING_REVIEW', submit: true }), 'PLANNER')
    expect(planner.lastText).toBe('소명 제출 완료 · 경영기획 검토 대기')
    expect(planner.pendingCount).toBe(1)
    expect(planner.categories.has('review')).toBe(true)
    expect(build(submission({ status: 'PENDING_REVIEW', submit: true, linked: true }), 'ORG_MEMBER').pendingCount).toBe(0)
  })

  it('Ping을 받은 미소명 건은 요약에 미소명 칸 수를 쓰고 마감 태그를 붙인다', () => {
    const item = build(submission({ status: null, ping: true }), 'ORG_MEMBER', '2026-12-05T09:00:00Z')
    expect(item.lastText).toBe('Ping 수신 · 미소명 갭 1칸 확인 필요')
    expect(item.tags.map((t) => t.label)).toEqual(['Ping', '미소명 1칸', '마감 D-3'])
  })

  it('소명을 연결한 건은 갭 칸 수만, 마감이 지나면 마감 지남', () => {
    const item = build(submission({ status: null, linked: true }), 'ORG_MEMBER', '2026-12-01T09:00:00Z')
    expect(item.lastText).toBe('기준 초과 갭 1칸')
    expect(item.tags.map((t) => t.label)).toEqual(['갭 1칸', '마감 지남'])
  })

  it('마감까지 8일 넘게 남았거나 날짜를 읽을 수 없으면 마감 태그가 없다', () => {
    expect(build(submission({ status: null }), 'ORG_MEMBER', '2026-12-20T09:00:00Z').tags.map((t) => t.label)).toEqual(['미소명 1칸'])
    expect(build(submission({ status: null }), 'ORG_MEMBER', 'not-a-date').tags.map((t) => t.label)).toEqual(['미소명 1칸'])
  })

  it('같은 버전의 대화방이 있으면 제목·요약을 대화방 것으로 두고 확인 건수는 큰 쪽', () => {
    const items = buildInboxItems({
      threads: [thread({ document_version_id: '3', pending_count: 2, last_text: '소명 초안을 작성했어요' })],
      submissions: [submission({ status: 'REJECTED' })], role: 'ORG_MEMBER', now: NOW,
    })
    expect(items).toHaveLength(1)
    expect(items[0].lastText).toBe('소명 초안을 작성했어요')
    expect(items[0].pendingCount).toBe(2)
  })

  it('버전이 없는 제출 건은 건너뛴다', () => {
    const empty = { ...submission({ status: null }), versions: [] }
    expect(buildInboxItems({ threads: [], submissions: [empty], role: 'PLANNER', now: NOW })).toEqual([])
  })
})

describe('소명 수정본·빈칸 나누기', () => {
  it('가장 마지막 ORIGINAL 수정본을 고른다', () => {
    const rev = (id: string, kind: string) => ({ reason_revision_id: id, reason_revision_reason_kind: kind }) as ReasonRevision
    expect(latestOriginalRevision([rev('1', 'ORIGINAL'), rev('2', 'ORIGINAL'), rev('3', 'PLANNING')])?.reason_revision_id).toBe('2')
    expect(latestOriginalRevision([])).toBeUndefined()
  })

  it('문장을 빈칸과 나머지로 나눈다', () => {
    expect(splitByPlaceholder('근거 [확인 필요] 첨부')).toEqual(['근거 ', '[확인 필요]', ' 첨부'])
  })
})
