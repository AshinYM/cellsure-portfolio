import { describe, expect, it } from 'vitest'
import { message, proposal, thread } from '../test/fixtures'
import {
  agentName, avatarOf, cardCopy, contentOf, decidedLine, groupThreads, hasPlaceholder, pendingTotal, proposerName,
  routeForLink, shortTime, threadBadge, threadPath, threadTitle, timeline,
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
