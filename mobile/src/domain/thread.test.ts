import { describe, expect, it } from 'vitest'
import { message, proposal, thread } from '../test/fixtures'
import {
  agentName, avatarOf, buildInboxItems, cardCopy, contentOf, decidedLine, filterInboxItems, findPlaceholders,
  gapDeltaSummary, groupThreads, hasPlaceholder, messageKindLabel, parseGapCell, pendingTotal, proposerName,
  routeForLink, shortTime, threadBadge, threadPath, threadProgressStep, threadTitle, timeline,
} from './thread'

describe('대화방 시간순', () => {
  it('메시지와 제안을 시각 순으로, 같은 시각이면 메시지가 먼저', () => {
    const items = timeline(
      [message({ agent_message_id: '2', agent_message_created_at: '2026-11-30T11:40:00+09:00' }), message()],
      [proposal()],
    )
    expect(items.map((i) => i.key)).toEqual(['m1', 'm2', 'p41'])
  })

  it('제안을 설명하는 메시지가 있으면 카드는 그 뒤에(제안이 설명보다 먼저 만들어져도)', () => {
    const explain = message({ agent_message_id: '2', agent_proposal_id: '41', agent_message_created_at: '2026-11-30T11:41:00+09:00' })
    const later = message({ agent_message_id: '3', agent_message_created_at: '2026-11-30T11:50:00+09:00' })
    const items = timeline([later, explain, message()], [proposal({ agent_proposal_created_at: '2026-11-30T11:40:59+09:00' })])
    expect(items.map((i) => i.key)).toEqual(['m1', 'm2', 'p41', 'm3'])
  })
})

describe('확인 카드 문구(설계 6절)', () => {
  it('첫 단추는 제안이 실제로 하는 일', () => {
    expect(cardCopy(proposal()).primary).toBe('반려 확정')
    expect(cardCopy(proposal()).edit).toBe('사유 고쳐서')
    expect(cardCopy(proposal({ agent_proposal_payload: { decision: 'APPROVE' } }))).toMatchObject({ primary: '승인 확정', edit: null })
    expect(cardCopy(proposal({ agent_proposal_kind: 'SUBMIT_REASON', agent_proposal_proposed_by: 'ax-mcp/dept-agent' })))
      .toMatchObject({ primary: '제출', edit: '고쳐서 제출', label: '소명 제출 제안 · 부서 Agent' })
    expect(cardCopy(proposal({ agent_proposal_kind: 'AGGREGATE_DECISION', agent_proposal_payload: { decision: 'HOLD' } })).primary).toBe('보류 확정')
    expect(cardCopy(proposal({ agent_proposal_kind: 'AGGREGATE_DECISION', agent_proposal_payload: { decision: 'CONFIRM' } })).primary).toBe('집계 확정')
  })

  it('본문은 고친 것이 있으면 고친 것, 빈칸이 있으면 알아챈다', () => {
    expect(contentOf(proposal({ agent_proposal_final_payload: { content: '고친 사유' } }))).toBe('고친 사유')
    expect(contentOf(proposal({ agent_proposal_payload: {} }))).toBe('반려 제안')
    expect(hasPlaceholder('공문 번호는 [확인 필요]입니다.')).toBe(true)
    expect(hasPlaceholder('공문 번호는 영업-2026-118입니다.')).toBe(false)
  })

  it('처리한 카드: 누가 무엇을. 정·부 2인이라 다른 사람이 먼저 했을 수 있다', () => {
    const decided = { agent_proposal_decided_at: '2026-11-30T11:42:00+09:00', decided_by_app_user_id: '1361' }
    expect(decidedLine(proposal(), '1361')).toBeNull()
    expect(decidedLine(proposal({ agent_proposal_status: 'CONFIRMED', ...decided }), '1361')).toMatch(/^내가 \d\d:\d\d에 반려 확정$/)
    expect(decidedLine(proposal({ agent_proposal_status: 'DISCARDED', ...decided }), '9')).toMatch(/^다른 담당자가 .*버렸어요$/)
    expect(decidedLine(proposal({ agent_proposal_status: 'FAILED', agent_proposal_result: { message: '검토 대기 중인 버전에만' } }), '1'))
      .toBe('실행하지 못했어요: 검토 대기 중인 버전에만')
  })
})

describe('이름·제목', () => {
  it('Agent 이름과 표시', () => {
    expect(agentName('CellSure 경영기획 Agent')).toBe('경영기획 Agent')
    expect(agentName(null)).toBe('Agent')
    expect(avatarOf('CellSure 부서 Agent · 영업1팀')).toEqual({ text: '영업', tone: 'dept' })
    expect(avatarOf('CellSure 부서 Agent · 사업부2 (영업1팀)')).toEqual({ text: '영업', tone: 'dept' })
    expect(avatarOf('CellSure 경영기획 Agent')).toEqual({ text: '경', tone: 'planner' })
    expect(avatarOf('경영기획 담당자').tone).toBe('person')
    expect(proposerName('ax-mcp/dept-agent/reason-reviser')).toBe('부서 Agent')
    expect(proposerName('ax-mcp')).toBe('Agent')
  })

  it('대화방 제목·표시·경로', () => {
    expect(threadTitle(thread())).toBe('영업1팀 · 11월 실적 v3')
    const cycle = thread({ thread_kind: 'CYCLE', document_version_id: null, collection_cycle_id: '788', organization_name: null,
      ledger_name: null, document_version_version_no: null, collection_cycle_planning_year: 2026, collection_cycle_collection_month: '2026-11-01' })
    expect(threadTitle(cycle)).toBe('2026년 11월 회차 전사 집계')
    expect(threadBadge(cycle)).toBe('집계')
    expect(threadBadge(thread())).toBe('영업')
    expect(threadPath(cycle)).toBe('/threads/cycle/788')
    expect(threadPath(thread())).toBe('/threads/version/1499')
  })

  it('확인할 것이 있는 방을 묶고 합한다', () => {
    const list = [thread(), thread({ document_version_id: '2', pending_count: 0 }), thread({ document_version_id: '3', pending_count: 2 })]
    expect(groupThreads(list).pending).toHaveLength(2)
    expect(pendingTotal(list)).toBe(3)
  })

  it('목록 시각: 오늘·어제·그 전', () => {
    const now = new Date('2026-11-30T15:00:00')
    expect(shortTime('2026-11-30T11:40:00', now)).toBe('11:40')
    expect(shortTime('2026-11-29T23:00:00', now)).toBe('어제')
    expect(shortTime('2026-11-27T09:00:00', now)).toBe('11/27')
    expect(shortTime(null, now)).toBe('')
  })
})

describe('푸시 링크 → 화면', () => {
  it('버전 링크와 제안 링크', () => {
    expect(routeForLink('/versions/1499')).toEqual({ kind: 'version', id: '1499' })
    expect(routeForLink('/agent?proposal=41')).toEqual({ kind: 'proposal', id: '41' })
    expect(routeForLink('/aggregates')).toBeNull()
    expect(routeForLink(null)).toBeNull()
  })
})

describe('영문 메시지 코드 한글화 · 진행 단계 · 빈칸 위치 · 갭 요약', () => {
  it('영문 agent_message_kind와 알림 코드를 한글로 바꾼다', () => {
    expect(messageKindLabel('REASON_SUBMITTED')).toBe('소명 제출')
    expect(messageKindLabel('REASON_SUBMITTED_DONE')).toBe('검토 의견 완료')
    expect(messageKindLabel('REASON_REJECTED')).toBe('반려 · 보완 요청')
    expect(messageKindLabel('REASON_REJECTED_DONE')).toBe('보완 초안 완료')
    expect(messageKindLabel('AGGREGATE_HOLD')).toBe('집계 보류 알림')
    expect(messageKindLabel('PROPOSAL_CREATED')).toBe('확인 제안 생성')
    expect(messageKindLabel('PING')).toBe('Ping 알림')
    expect(messageKindLabel('REMINDER')).toBe('마감 리마인드')
    expect(messageKindLabel('REJECTED')).toBe('반려 알림')
    expect(messageKindLabel('UNKNOWN_CUSTOM_EVENT')).toBe('Agent 알림')
  })

  it('4단계 진행 상태를 계산한다', () => {
    expect(threadProgressStep({ kind: 'version', workflowStatus: 'APPROVED', proposals: [], hasSubmitEvent: true, unexplainedCount: 0 }))
      .toMatchObject({ step: 4, label: '4단계 · 최종 승인 완료', completed: true })
    expect(threadProgressStep({ kind: 'version', workflowStatus: 'REJECTED', proposals: [], hasSubmitEvent: true, unexplainedCount: 2 }))
      .toMatchObject({ step: 2, label: '2단계 · 반려 보완 필요' })
    expect(threadProgressStep({ kind: 'version', workflowStatus: 'PENDING_REVIEW', proposals: [proposal()], hasSubmitEvent: true, unexplainedCount: 0 }))
      .toMatchObject({ step: 3, label: '3단계 · 경영기획 검토' })
    expect(threadProgressStep({ kind: 'version', workflowStatus: 'PENDING_REVIEW', proposals: [proposal({ agent_proposal_kind: 'SUBMIT_REASON' })], hasSubmitEvent: false, unexplainedCount: 2 }))
      .toMatchObject({ step: 2, label: '2단계 · 내 소명 확정' })
    expect(threadProgressStep({ kind: 'version', workflowStatus: 'PENDING_REVIEW', proposals: [], hasSubmitEvent: false, unexplainedCount: 3 }))
      .toMatchObject({ step: 1, label: '1단계 · 소명 작성 필요' })
    expect(threadProgressStep({ kind: 'cycle', workflowStatus: null, proposals: [proposal({ agent_proposal_kind: 'AGGREGATE_DECISION' })], hasSubmitEvent: false, unexplainedCount: 0 }))
      .toMatchObject({ step: 3, label: '3단계 · 집계 판단 대기' })
  })

  it('초안 내 [확인 필요] 빈칸 위치를 찾는다', () => {
    const tokens = findPlaceholders('9월 [계약처명 확인 필요] 반영 및 [금액] 증액')
    expect(tokens).toEqual([
      { token: '[계약처명 확인 필요]', start: 3, end: 15 },
      { token: '[금액]', start: 21, end: 25 },
    ])
  })

  it('갭 셀 match_key와 증감 금액을 읽는다', () => {
    const parsed = parseGapCell({
      gap_cell_id: '468',
      gap_comparison_id: '3',
      baseline_cell_value_id: '194',
      current_cell_value_id: '4526',
      gap_cell_match_key: 'OpEx_세부_IFRS15後|F1111|62310|99999G9411|2026-02-01|2026-02-28',
      gap_cell_change_kind: 'CHANGED',
      gap_cell_delta_value: '6242',
      gap_cell_delta_rate: '0.0300',
      gap_cell_exceeds_threshold: true,
    })
    expect(parsed.accountKey).toBe('62310')
    expect(parsed.periodLabel).toBe('2026-02')
    expect(parsed.deltaText).toBe('+6,242천원')
    expect(parsed.rateText).toBe('+3.0%')
    const revParsed = parseGapCell({
      gap_cell_id: '469',
      gap_comparison_id: '3',
      baseline_cell_value_id: null,
      current_cell_value_id: null,
      gap_cell_match_key: '매출_세부_IFRS15後|사업부8|BWA|2300 BWA|BWA|2026-09-01|2026-09-30',
      gap_cell_change_kind: 'CHANGED',
      gap_cell_delta_value: '43873',
      gap_cell_delta_rate: null,
      gap_cell_exceeds_threshold: true,
    })
    expect(revParsed.accountKey).toBe('BWA')
    expect(revParsed.periodLabel).toBe('2026-09')
    expect(gapDeltaSummary([])).toBeNull()
    expect(gapDeltaSummary([
      { gap_cell_id: '1', gap_comparison_id: '1', baseline_cell_value_id: null, current_cell_value_id: null, gap_cell_match_key: 'a|b|c|d|2026-09', gap_cell_change_kind: 'CHANGED', gap_cell_delta_value: '-1200', gap_cell_delta_rate: null, gap_cell_exceeds_threshold: true },
      { gap_cell_id: '2', gap_comparison_id: '1', baseline_cell_value_id: null, current_cell_value_id: null, gap_cell_match_key: 'a|b|c|d|2026-09', gap_cell_change_kind: 'CHANGED', gap_cell_delta_value: '6242', gap_cell_delta_rate: null, gap_cell_exceeds_threshold: true },
    ])).toBe('차이 -1,200천원 ~ +6,242천원')
  })

  it('Agent 대화방과 제출·Ping·반려 알림을 합치고 퀵 필터로 거른다', () => {
    const items = buildInboxItems({
      threads: [thread({ document_version_id: '3', organization_name: '기업문화센터', pending_count: 1, last_text: '소명 초안을 작성했어요' })],
      submissions: [{
        target: { cycle_target_id: '33', collection_cycle_id: '9', ledger_id: '3', cycle_target_requested_at: '2026-12-01T05:34:26Z' },
        ledger: { ledger_id: '3', organization_id: '3', template_id: '1', ledger_planning_year: 2026, plan_review_event_id: '1', current_review_event_id: null, ledger_name: '기업문화센터 첨부1 2026' },
        versions: [{ document_version_id: '3', ledger_id: '3', document_version_version_no: 3, document_version_workflow_status: 'REJECTED', app_user_id: '5', document_version_created_at: '2026-12-01T16:26:12Z', document_version_updated_at: '2026-12-01T16:34:21Z', document_version_row_version: 10 }],
        review_events: [{ review_event_id: '10', document_version_id: '3', parse_run_id: '3', review_event_action: 'REJECT', review_event_from_status: 'PENDING_REVIEW', review_event_to_status: 'REJECTED', review_event_review_comment: '소명 보완 필요', app_user_id: '1', review_event_acted_at: '2026-12-01T16:34:21Z' }],
        reasons: [],
        gaps: [{ gap_cell_id: '10', gap_comparison_id: '3', baseline_cell_value_id: null, current_cell_value_id: null, gap_cell_match_key: 'S|O|62310|K|2026-09-01|2026-09-30', gap_cell_change_kind: 'CHANGED', gap_cell_delta_value: '5000', gap_cell_delta_rate: '0.1', gap_cell_exceeds_threshold: true }],
        notifications: [{ notification_id: '2', document_version_id: '3', notification_kind: 'PING', notification_status: 'PENDING', notification_scheduled_at: '2026-12-01T16:26:12Z' }],
      }],
      role: 'ORG_MEMBER',
      dueAt: '2026-12-03T09:00:00Z',
      now: new Date('2026-12-02T09:00:00Z'),
    })
    expect(items).toHaveLength(1)
    expect(items[0].tags.map((t) => t.label)).toEqual(expect.arrayContaining(['반려 재요청', 'Ping']))
    expect(filterInboxItems(items, 'ping')).toHaveLength(1)
    expect(filterInboxItems(items, 'reason')).toHaveLength(1)
    expect(filterInboxItems(items, 'review')).toHaveLength(0)
  })
})
