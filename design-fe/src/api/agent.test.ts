import { expect, test } from 'vitest'
import { ApiError } from './client'
import { decisionMessage, isCycleClosed, isRunDone, proposalDecisionLabel, proposalBasis, proposalContent, proposalResultLines, runKindsFor, runTargetOf, type AgentProposal } from './agent'

const base: AgentProposal = {
  agent_proposal_id: '1', agent_proposal_kind: 'SUBMIT_REASON', agent_proposal_status: 'PENDING', owner_app_user_id: 'u-a1',
  agent_proposal_proposed_by: 'ax/agent', agent_proposal_summary: '요약', document_version_id: 'v1', collection_cycle_id: null,
  agent_proposal_payload: {}, agent_proposal_final_payload: null, agent_proposal_result: null, agent_proposal_created_at: '2026-11-27T09:00:00+09:00',
  agent_proposal_decided_at: null, decided_by_app_user_id: null, agent_proposal_row_version: 1,
}
const proposal = (patch: Partial<AgentProposal>): AgentProposal => ({ ...base, ...patch })

test('확정본이 있으면 확정본을, 없으면 원안을 본문으로 쓴다', () => {
  expect(proposalContent(proposal({ agent_proposal_payload: { content: '원안' } }))).toBe('원안')
  expect(proposalContent(proposal({ agent_proposal_payload: { content: '원안' }, agent_proposal_final_payload: { content: '고친 본문' } }))).toBe('고친 본문')
  expect(proposalContent(proposal({ agent_proposal_payload: { content: 3 } }))).toBe('')
})

test('소명 제안의 근거는 항목별 인용구와 갭 건수로 보인다', () => {
  const lines = proposalBasis(proposal({ agent_proposal_payload: {
    gap_cell_ids: ['g1', 'g2'],
    basis: [{ item: 'cause', quote: '외주 일정 앞당김', account: '외주용역비' }, { item: 'persistence', quote: '일회성' }, { item: 'x', quote: 'q' }, { nothing: true }],
  } }))
  expect(lines).toEqual([
    { label: '소명 대상 갭', text: '2건' },
    { label: '원인 · 외주용역비', text: '외주 일정 앞당김' },
    { label: '지속성', text: '일회성' },
    { label: 'x', text: 'q' },
  ])
})

test('검토 제안의 근거는 기준별 충족 여부와 인용구로 보인다', () => {
  const lines = proposalBasis(proposal({ agent_proposal_kind: 'REVIEW_DECISION', agent_proposal_payload: { decision: 'REJECT', criteria: {
    amount_match: { met: true, evidence: ['260천원 증가'] }, cause_specific: { met: false, evidence: [] }, all_gaps_linked: false, unknown_key: { met: true, evidence: [] },
  } } }))
  expect(lines).toEqual([
    { label: '금액·방향 일치', text: '충족 · 260천원 증가' },
    { label: '구체적인 원인', text: '미충족' },
    { label: '갭 모두 연결', text: '미충족' },
    { label: 'unknown_key', text: '충족' },
  ])
})

test('집계 제안의 근거는 확정을 막는 대상 목록이다', () => {
  const lines = proposalBasis(proposal({ agent_proposal_kind: 'AGGREGATE_DECISION', agent_proposal_payload: { blockers: [{ ledger_name: 'ORG-D · 첨부1', state: '미제출' }, {}] } }))
  expect(lines).toEqual([{ label: '확정을 막는 대상', text: 'ORG-D · 첨부1 (미제출)' }, { label: '확정을 막는 대상', text: '—' }])
  expect(proposalBasis(proposal({ agent_proposal_payload: { basis: 'bad', gap_cell_ids: 'bad' } }))).toEqual([])
})

test('확정 결과는 회차 마감·버전 상태·기록만 함을 풀어 쓴다', () => {
  expect(proposalResultLines(proposal({ agent_proposal_status: 'CONFIRMED', agent_proposal_result: { collection_cycle_status: 'CLOSED' } }))).toEqual(['회차가 마감되었습니다. 이 회차에는 더 쓸 수 없습니다.'])
  expect(proposalResultLines(proposal({ agent_proposal_status: 'CONFIRMED', agent_proposal_result: { recorded_only: true } }))).toEqual(['결정만 기록했습니다. 회차 상태는 바뀌지 않았습니다.'])
  expect(proposalResultLines(proposal({ agent_proposal_status: 'CONFIRMED', agent_proposal_result: { document_version_workflow_status: 'PENDING_REVIEW' } }))).toEqual(['버전 상태: 검토 대기'])
  expect(proposalResultLines(proposal({ agent_proposal_status: 'CONFIRMED', agent_proposal_result: null }))).toEqual([])
  expect(proposalResultLines(proposal({ agent_proposal_status: 'PENDING' }))).toEqual([])
})

test('실패한 제안은 서버가 남긴 이유를, 없으면 안내 문구를 보인다', () => {
  expect(proposalResultLines(proposal({ agent_proposal_status: 'FAILED', agent_proposal_result: { error: 'FORBIDDEN', message: '자기 승인은 할 수 없습니다.' } }))).toEqual(['자기 승인은 할 수 없습니다.'])
  expect(proposalResultLines(proposal({ agent_proposal_status: 'FAILED', agent_proposal_result: null }))).toEqual(['실패 이유를 받지 못했습니다.'])
})

test('마감 회차 오류는 이유 코드나 문구로 알아본다', () => {
  expect(isCycleClosed(new ApiError('CONFLICT', '마감된 회차입니다', 409, [], 'CYCLE_CLOSED'))).toBe(true)
  expect(isCycleClosed(new ApiError('CONFLICT', '마감된 회차입니다', 409))).toBe(true)
  expect(isCycleClosed(new ApiError('CONFLICT', '다른 사람이 먼저 바꿨습니다', 409))).toBe(false)
  expect(isCycleClosed(new Error('마감된 회차입니다'))).toBe(false)
})

test('실행 종류는 역할마다 허용된 것만 고르게 하고 필요한 대상을 알려 준다', () => {
  expect(runKindsFor(true)).toEqual(['REVIEW_REASONS', 'REVIEW_AGGREGATE', 'ASK'])
  expect(runKindsFor(false)).toEqual(['DRAFT_REASON', 'REVISE_REASON', 'ASK'])
  expect(runTargetOf('DRAFT_REASON')).toBe('version')
  expect(runTargetOf('REVIEW_REASONS')).toBe('version')
  expect(runTargetOf('REVIEW_AGGREGATE')).toBe('cycle')
  expect(runTargetOf('ASK')).toBeNull()
})

test('실행은 성공이나 실패로 끝나야 완료다', () => {
  expect(isRunDone('PENDING')).toBe(false)
  expect(isRunDone('RUNNING')).toBe(false)
  expect(isRunDone('SUCCEEDED')).toBe(true)
  expect(isRunDone('FAILED')).toBe(true)
})

test('제안의 결정은 승인·반려·집계 확정·보류로 읽고 모르는 값은 비운다', () => {
  expect(proposalDecisionLabel(proposal({ agent_proposal_payload: { decision: 'APPROVE' } }))).toBe('승인')
  expect(proposalDecisionLabel(proposal({ agent_proposal_payload: { decision: 'REJECT' } }))).toBe('반려')
  expect(proposalDecisionLabel(proposal({ agent_proposal_payload: { decision: 'CONFIRM' } }))).toBe('집계 확정(회차 마감)')
  expect(proposalDecisionLabel(proposal({ agent_proposal_payload: { decision: 'HOLD' } }))).toBe('집계 보류')
  expect(proposalDecisionLabel(proposal({ agent_proposal_payload: { decision: 'X' } }))).toBeNull()
  expect(proposalDecisionLabel(proposal({}))).toBeNull()
})

test('처리 오류는 마감·충돌·그 밖으로 나눠 다음 행동을 알려 준다', () => {
  expect(decisionMessage(new ApiError('CONFLICT', '마감된 회차입니다', 409, [], 'CYCLE_CLOSED'))).toEqual({ text: '마감된 회차입니다. 회차를 다시 열기 전에는 쓸 수 없습니다.', stale: false })
  expect(decisionMessage(new ApiError('CONFLICT', '다른 사람이 먼저 처리했습니다', 409))).toEqual({ text: '다른 사람이 먼저 처리했거나 내용이 바뀌었습니다. 다시 불러온 내용을 확인한 뒤 처리하세요.', stale: true })
  expect(decisionMessage(new ApiError('FORBIDDEN', '권한 없음', 403))).toEqual({ text: '권한 없음', stale: false })
  expect(decisionMessage(new Error('x'))).toEqual({ text: 'x', stale: false })
})
