import { expect, test } from 'vitest'
import type { AgentMessage, AgentProposal, AgentThread, AgentThreadDetail } from '../../api/schema'
import { agentName, agentRoleOf, auditRows, messageKindLabel, parseThreadParam, stageDecision, stagesOf, summarize, threadParam, threadTitle, timelineEntries } from './pingpongModel'

const proposal = (over: Partial<AgentProposal>): AgentProposal => ({
  agent_proposal_id: 'p1', agent_proposal_kind: 'SUBMIT_REASON', agent_proposal_status: 'PENDING', owner_app_user_id: 'u1', agent_proposal_proposed_by: 'ax/agent',
  agent_proposal_summary: '요약', document_version_id: '10', collection_cycle_id: null, agent_proposal_payload: {}, agent_proposal_final_payload: null, agent_proposal_result: null,
  agent_proposal_created_at: '2026-11-09T09:00:00+09:00', agent_proposal_decided_at: null, decided_by_app_user_id: null, agent_proposal_row_version: 1, ...over,
})
const message = (over: Partial<AgentMessage>): AgentMessage => ({
  agent_message_id: 'm1', document_version_id: '10', collection_cycle_id: null, agent_proposal_id: null, agent_message_from_agent: 'CellSure 부서 Agent · ORG-A',
  agent_message_to_agent: 'CellSure 경영기획 Agent', agent_message_kind: 'SUBMIT', agent_message_text: '소명을 보냅니다.', agent_message_a2a_task_id: null,
  agent_message_created_at: '2026-11-09T09:05:00+09:00', ...over,
})
const thread = (over: Partial<AgentThread>): AgentThread => ({
  thread_kind: 'VERSION', document_version_id: '10', collection_cycle_id: null, organization_name: 'ORG-A', ledger_name: 'OpEx', document_version_version_no: 3,
  collection_cycle_planning_year: null, collection_cycle_collection_month: null, last_text: null, last_at: null, pending_count: 0, ...over,
})

test('대화방 주소 값은 종류와 번호로 왕복하고 모르는 값은 버린다', () => {
  expect(parseThreadParam(threadParam({ kind: 'cycle', id: '7' }))).toEqual({ kind: 'cycle', id: '7' })
  expect(parseThreadParam('version:10')).toEqual({ kind: 'version', id: '10' })
  expect(parseThreadParam('other:1')).toBeNull()
  expect(parseThreadParam('version:')).toBeNull()
  expect(parseThreadParam(null)).toBeNull()
})

test('대화방 제목은 버전은 조직·원장·버전, 회차는 연월로 적는다', () => {
  expect(threadTitle(thread({}))).toBe('ORG-A · OpEx v3')
  expect(threadTitle(thread({ ledger_name: 'ORG-A · 첨부1 · 2026' }))).toBe('ORG-A · 첨부1 · 2026 v3')
  expect(threadTitle(thread({ thread_kind: 'CYCLE', collection_cycle_planning_year: 2026, collection_cycle_collection_month: '2026-11-01' }))).toBe('2026년 11월 회차 전사 집계')
})

test('Agent 이름에서 서비스 접두어를 뗀다', () => {
  expect(agentName('CellSure 부서 Agent · ORG-A')).toBe('부서 Agent · ORG-A')
  expect(agentName(null)).toBe('Agent')
})

test('긴 내용은 요약 길이에서 줄임표로 자른다', () => {
  expect(summarize('짧은 글', 10)).toBe('짧은 글')
  expect(summarize('가나다라마바사', 5)).toBe('가나다라…')
})

test('제안이 없으면 네 단계 모두 기록 없음이다', () => {
  const stages = stagesOf([])
  expect(stages.map((s) => s.label)).toEqual(['소명 제출', '승인·반려', '보완', '집계 검토'])
  expect(stages.every((s) => s.proposal === null && s.count === 0)).toBe(true)
})

test('제안 종류가 단계로 가고 같은 단계에서는 가장 최근 제안을 보인다', () => {
  const stages = stagesOf([
    proposal({ agent_proposal_id: 'old', agent_proposal_created_at: '2026-11-09T08:00:00+09:00' }),
    proposal({ agent_proposal_id: 'new', agent_proposal_created_at: '2026-11-09T09:00:00+09:00' }),
    proposal({ agent_proposal_id: 'r', agent_proposal_kind: 'REVIEW_DECISION' }),
    proposal({ agent_proposal_id: 'a', agent_proposal_kind: 'AGGREGATE_DECISION', document_version_id: null, collection_cycle_id: '1' }),
  ])
  expect(stages.map((s) => s.proposal?.agent_proposal_id ?? null)).toEqual(['new', 'r', null, 'a'])
  expect(stages[0].count).toBe(2)
})

test('확정한 반려 뒤에 만든 소명 제안은 보완 단계로 센다', () => {
  const stages = stagesOf([
    proposal({ agent_proposal_id: 'first', agent_proposal_created_at: '2026-11-09T09:00:00+09:00' }),
    proposal({
      agent_proposal_id: 'rej', agent_proposal_kind: 'REVIEW_DECISION', agent_proposal_status: 'CONFIRMED', agent_proposal_payload: { decision: 'REJECT' },
      agent_proposal_created_at: '2026-11-09T10:00:00+09:00', agent_proposal_decided_at: '2026-11-09T10:30:00+09:00',
    }),
    proposal({ agent_proposal_id: 'fix', agent_proposal_created_at: '2026-11-09T11:00:00+09:00' }),
  ])
  expect(stages.map((s) => s.proposal?.agent_proposal_id ?? null)).toEqual(['first', 'rej', 'fix', null])
})

test('반려가 아직 확정되지 않았으면 보완 단계는 비어 있다', () => {
  const stages = stagesOf([
    proposal({ agent_proposal_id: 'rej', agent_proposal_kind: 'REVIEW_DECISION', agent_proposal_payload: { decision: 'REJECT' } }),
    proposal({ agent_proposal_id: 'later', agent_proposal_created_at: '2026-11-09T11:00:00+09:00' }),
  ])
  expect(stages[2].proposal).toBeNull()
  expect(stages[0].proposal?.agent_proposal_id).toBe('later')
})

test('결정 문구는 상태에 따라 확정·보류·버림·확인 대기·실패이다', () => {
  expect(stageDecision(proposal({})).label).toBe('확인 대기')
  expect(stageDecision(proposal({ agent_proposal_status: 'CONFIRMED' })).label).toBe('확정')
  expect(stageDecision(proposal({ agent_proposal_status: 'DISCARDED' })).label).toBe('버림')
  expect(stageDecision(proposal({ agent_proposal_status: 'FAILED' })).label).toBe('실패')
  expect(stageDecision(proposal({ agent_proposal_kind: 'AGGREGATE_DECISION', agent_proposal_status: 'CONFIRMED', agent_proposal_payload: { decision: 'HOLD' } })).label).toBe('보류')
})

test('감사 기록은 메시지와 확정 이벤트를 시간순으로 섞고 확정한 사람은 이름 함수로 적는다', () => {
  const detail: AgentThreadDetail = {
    thread: thread({}),
    messages: [message({ agent_message_id: 'm2', agent_message_created_at: '2026-11-09T09:30:00+09:00' }), message({})],
    proposals: [
      proposal({ agent_proposal_status: 'CONFIRMED', agent_proposal_decided_at: '2026-11-09T09:10:00+09:00', decided_by_app_user_id: 'u1' }),
      proposal({ agent_proposal_id: 'pending' }),
    ],
  }
  const rows = auditRows(detail, (p) => `사람-${p.decided_by_app_user_id}`)
  expect(rows.map((r) => r.key)).toEqual(['m-m1', 'd-p1', 'm-m2'])
  expect(rows[1]).toMatchObject({ actor: '조직 담당자 · 사람-u1', action: '소명 제출 확정' })
  expect(rows[0]).toMatchObject({ actor: '부서 Agent · ORG-A', action: '소명 초안 전달 · 경영기획 Agent에게' })
})

test('영문 agent_message_kind를 현업 한글 라벨로 바꾸고 발화자 역할을 구분한다', () => {
  expect(messageKindLabel('REASON_SUBMITTED')).toBe('검토 요청 전달')
  expect(messageKindLabel('REASON_REJECTED')).toBe('반려 보완 요청')
  expect(messageKindLabel('REASON_REJECTED_DONE')).toBe('보완 응답 완료')
  expect(messageKindLabel('AGGREGATE_HOLD')).toBe('집계 보류 전달')
  expect(messageKindLabel('REQUEST')).toBe('소명 요청')
  expect(agentRoleOf('CellSure 부서 Agent · ORG-A')).toBe('dept')
  expect(agentRoleOf('CellSure 경영기획 Agent')).toBe('plan')
})

test('협업 타임라인은 메시지와 사람 확정·반려 마일스톤을 시간순으로 섞어 보여 준다', () => {
  const detail: AgentThreadDetail = {
    thread: thread({}),
    messages: [
      message({ agent_message_id: 'm1', agent_message_kind: 'PROPOSAL', agent_proposal_id: 'p1', agent_message_created_at: '2026-11-09T09:00:00+09:00' }),
      message({ agent_message_id: 'm2', agent_message_kind: 'REASON_REJECTED', agent_message_from_agent: 'CellSure 경영기획 Agent', agent_message_to_agent: 'CellSure 부서 Agent · ORG-A', agent_message_created_at: '2026-11-09T10:10:00+09:00' }),
    ],
    proposals: [
      proposal({ agent_proposal_id: 'p1', agent_proposal_kind: 'SUBMIT_REASON', agent_proposal_status: 'CONFIRMED', agent_proposal_decided_at: '2026-11-09T09:15:00+09:00', decided_by_app_user_id: 'u1' }),
      proposal({ agent_proposal_id: 'p2', agent_proposal_kind: 'REVIEW_DECISION', agent_proposal_created_at: '2026-11-09T10:00:00+09:00', agent_proposal_status: 'CONFIRMED', agent_proposal_payload: { decision: 'REJECT' }, agent_proposal_decided_at: '2026-11-09T10:05:00+09:00', decided_by_app_user_id: 'u2' }),
    ],
  }
  const entries = timelineEntries(detail, (p) => (p.decided_by_app_user_id === 'u1' ? '조직 정' : '기획 담당'))
  expect(entries.map((e) => e.key)).toEqual(['m-m1', 'd-p1', 'p-p2', 'd-p2', 'm-m2'])
  expect(entries[1].kind === 'milestone' && entries[1].text).toContain('조직 정')
  expect(entries[2].kind === 'milestone' && entries[2].text).toContain('승인·반려 제안 등록')
  expect(entries[3].kind === 'milestone' && entries[3].text).toContain('반려를 확정함')
})
