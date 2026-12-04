import { approveCycleTargets } from '../../test/cycles'
import { beforeEach, expect, test } from 'vitest'
import { ApiError } from '../client'
import { api } from '../endpoints'
import { CYCLE_ID } from './seed'
import { installMockServer, type MockServer } from './server'
import { MOCK_USER_KEY } from './shared'

// BE 계약 초안(.handoff/BE_PingPong_계약_구현지시_20261127.md 3장)을 흉내 내는 목 서버의 시험이다.
let server: MockServer
const as = (userId: string) => localStorage.setItem(MOCK_USER_KEY, userId)
const versionOf = (ledgerId: string, no: number) => server.db.versions.find((v) => v.ledger_id === ledgerId && v.document_version_version_no === no)!.document_version_id

beforeEach(() => {
  localStorage.clear()
  sessionStorage.clear()
  server = installMockServer()
})

async function failure(promise: Promise<unknown>): Promise<ApiError> {
  try {
    await promise
  } catch (error) {
    if (error instanceof ApiError) return error
  }
  throw new Error('오류가 나야 합니다.')
}

const ids = (list: { agent_proposal_id: string }[]) => list.map((p) => p.agent_proposal_id)

async function proposalOf(userId: string, kind: string) {
  as(userId)
  return (await api.agentProposals('team')).find((p) => p.agent_proposal_kind === kind)!
}

test('내 제안은 처음 받은 사람 것만, 팀 제안은 내가 확정할 수 있는 전체다', async () => {
  as('u-a1')
  const mine = await api.agentProposals('mine')
  expect(mine.map((p) => p.agent_proposal_kind)).toEqual(['SUBMIT_REASON'])
  as('u-a2')
  expect(await api.agentProposals('mine')).toEqual([])
  expect(ids(await api.agentProposals('team'))).toEqual(ids(mine))
  as('u-b1')
  expect(await api.agentProposals('team')).toEqual([])
  as('u-p2')
  expect((await api.agentProposals('team')).map((p) => p.agent_proposal_kind).sort()).toEqual(['AGGREGATE_DECISION', 'REVIEW_DECISION'])
})

test('범위를 정하지 않으면 내 제안이고 상태로 거를 수 있다', async () => {
  as('u-p1')
  expect(await api.agentProposals('mine')).toHaveLength(2)
  expect(await api.agentProposals('mine', 'CONFIRMED')).toEqual([])
})

test('확정할 수 없는 사람에게 제안은 없는 것처럼 404다', async () => {
  const submit = await proposalOf('u-a1', 'SUBMIT_REASON')
  as('u-b1')
  expect((await failure(api.agentProposal(submit.agent_proposal_id))).status).toBe(404)
  expect((await failure(api.confirmAgentProposal(submit.agent_proposal_id, {}))).status).toBe(404)
  as('u-a2')
  expect((await api.agentProposal(submit.agent_proposal_id)).agent_proposal_id).toBe(submit.agent_proposal_id)
})

test('확정하면 확정자·행 버전·고친 본문이 남고 같은 행 버전으로 다시 확정하면 409다', async () => {
  const submit = await proposalOf('u-a2', 'SUBMIT_REASON')
  const stale = await failure(api.confirmAgentProposal(submit.agent_proposal_id, { agent_proposal_row_version: 99 }))
  expect(stale.status).toBe(409)

  const done = await api.confirmAgentProposal(submit.agent_proposal_id, { final_content: '고친 본문', agent_proposal_row_version: submit.agent_proposal_row_version })

  expect(done.agent_proposal_status).toBe('CONFIRMED')
  expect(done.decided_by_app_user_id).toBe('u-a2')
  expect(done.agent_proposal_final_payload).toEqual({ ...submit.agent_proposal_payload, content: '고친 본문' })
  expect(done.agent_proposal_row_version).toBe(submit.agent_proposal_row_version + 1)
  expect((await failure(api.confirmAgentProposal(submit.agent_proposal_id, { agent_proposal_row_version: submit.agent_proposal_row_version }))).status).toBe(409)
})

test('집계 확정 제안을 확정하면 회차가 실제로 마감되고 이미 마감된 회차의 확정은 실패 행이 된다', async () => {
  server.db.targets = server.db.targets.filter((target) => target.cycle_target_id === 'target-led-a')
  server.db.versions = server.db.versions.map((version) => version.cycle_target_id === 'target-led-a'
    ? { ...version, document_version_workflow_status: 'APPROVED' }
    : version)
  const aggregate = await proposalOf('u-p1', 'AGGREGATE_DECISION')

  const done = await api.confirmAgentProposal(aggregate.agent_proposal_id, { agent_proposal_row_version: aggregate.agent_proposal_row_version })

  expect(done.agent_proposal_result).toMatchObject({ collection_cycle_status: 'CLOSED' })
  const cycle = (await api.cycles()).find((c) => c.collection_cycle_id === CYCLE_ID)!
  expect(cycle.collection_cycle_status).toBe('CLOSED')
  const run = await api.createAgentRun({ agent_run_kind: 'ASK', message: '지금 회차 상태는?' })
  expect(run.agent_run_status).toBe('PENDING')

  const again = server.db.agentProposals.find((p) => p.agent_proposal_id === aggregate.agent_proposal_id)!
  const second = { ...again, agent_proposal_id: 'prop-extra', agent_proposal_status: 'PENDING' as const, agent_proposal_result: null, agent_proposal_row_version: 1 }
  server.db.agentProposals = [...server.db.agentProposals, second]
  const failed = await api.confirmAgentProposal('prop-extra', {})
  expect(failed.agent_proposal_status).toBe('FAILED')
  expect(failed.agent_proposal_result).toMatchObject({ error: 'CONFLICT' })
})

test('차단 원장이 있는 집계 확정은 실패하고 회차가 열린 상태로 남는다', async () => {
  const aggregate = await proposalOf('u-p1', 'AGGREGATE_DECISION')
  const result = await api.confirmAgentProposal(aggregate.agent_proposal_id, {})
  expect(result.agent_proposal_status).toBe('FAILED')
  expect(result.agent_proposal_result).toMatchObject({ error: 'CONFLICT' })
  expect((await api.cycles())[0].collection_cycle_status).toBe('OPEN')
})

test('집계 보류는 결정만 기록하고 회차는 열려 있다', async () => {
  const aggregate = await proposalOf('u-p1', 'AGGREGATE_DECISION')
  server.db.agentProposals = server.db.agentProposals.map((p) => p.agent_proposal_id === aggregate.agent_proposal_id ? { ...p, agent_proposal_payload: { ...p.agent_proposal_payload, decision: 'HOLD' } } : p)

  const done = await api.confirmAgentProposal(aggregate.agent_proposal_id, {})

  expect(done.agent_proposal_result).toEqual({ recorded_only: true })
  expect((await api.cycles())[0].collection_cycle_status).toBe('OPEN')
})

test('버리면 DISCARDED가 되고 이미 처리된 제안은 다시 버릴 수 없다', async () => {
  const review = await proposalOf('u-p2', 'REVIEW_DECISION')
  const discarded = await api.discardAgentProposal(review.agent_proposal_id, { agent_proposal_row_version: review.agent_proposal_row_version })
  expect(discarded.agent_proposal_status).toBe('DISCARDED')
  expect((await failure(api.discardAgentProposal(review.agent_proposal_id, {}))).status).toBe(409)
})

test('소명 제안과 검토 제안을 확정하면 버전 상태가 결과에 남는다', async () => {
  const submit = await proposalOf('u-a1', 'SUBMIT_REASON')
  expect((await api.confirmAgentProposal(submit.agent_proposal_id, {})).agent_proposal_result).toMatchObject({ document_version_workflow_status: 'PENDING_REVIEW' })
  const review = await proposalOf('u-p2', 'REVIEW_DECISION')
  expect((await api.confirmAgentProposal(review.agent_proposal_id, {})).agent_proposal_result).toMatchObject({ document_version_workflow_status: 'APPROVED' })
})

test('소명 초안 실행을 만들면 대기였다가 두 번 조회하면 끝나고 만든 제안이 내 제안에 생긴다', async () => {
  as('u-a1')
  const created = await api.createAgentRun({ agent_run_kind: 'DRAFT_REASON', document_version_id: versionOf('led-a', 3), message: '지급수수료 갭 초안을 써 줘' })
  expect(created.agent_run_status).toBe('PENDING')
  expect((await api.agentRun(created.agent_run_id)).agent_run_status).toBe('RUNNING')

  const done = await api.agentRun(created.agent_run_id)

  expect(done.agent_run_status).toBe('SUCCEEDED')
  expect(done.agent_run_reply_text).toContain('초안')
  expect(done.agent_proposal_ids).toHaveLength(1)
  const proposal = await api.agentProposal(done.agent_proposal_ids[0])
  expect(proposal).toMatchObject({ agent_proposal_kind: 'SUBMIT_REASON', agent_proposal_status: 'PENDING', owner_app_user_id: 'u-a1' })
})

test('소명 검토와 집계 검토 실행은 경영기획 제안을 만들고 질문은 답만 준다', async () => {
  as('u-p1')
  const review = await api.createAgentRun({ agent_run_kind: 'REVIEW_REASONS', document_version_id: versionOf('led-a', 3), message: '소명을 검토해 줘' })
  const aggregate = await api.createAgentRun({ agent_run_kind: 'REVIEW_AGGREGATE', collection_cycle_id: CYCLE_ID, message: '집계를 확정해도 되나' })
  const ask = await api.createAgentRun({ agent_run_kind: 'ASK', message: 'A의 4월 계획은?' })
  const results = []
  for (const run of [review, aggregate, ask]) {
    await api.agentRun(run.agent_run_id)
    results.push(await api.agentRun(run.agent_run_id))
  }
  const kinds = await Promise.all(results.map(async (r) => r.agent_proposal_ids.length ? (await api.agentProposal(r.agent_proposal_ids[0])).agent_proposal_kind : null))
  expect(kinds).toEqual(['REVIEW_DECISION', 'AGGREGATE_DECISION', null])
})

test('메시지에 실패를 넣으면 실행이 실패하고 이유를 준다', async () => {
  as('u-a1')
  const run = await api.createAgentRun({ agent_run_kind: 'ASK', message: '실패를 시험한다' })
  await api.agentRun(run.agent_run_id)
  const done = await api.agentRun(run.agent_run_id)
  expect(done).toMatchObject({ agent_run_status: 'FAILED', agent_run_error_code: 'AGENT_UNAVAILABLE' })
  expect(done.agent_run_error_message).toBeTruthy()
})

test('실행 요청은 메시지 길이·종류별 대상·역할을 검사한다', async () => {
  as('u-a1')
  const version = versionOf('led-a', 3)
  expect((await failure(api.createAgentRun({ agent_run_kind: 'ASK', message: '' }))).status).toBe(400)
  expect((await failure(api.createAgentRun({ agent_run_kind: 'ASK', message: 'x'.repeat(2001) }))).status).toBe(400)
  expect((await failure(api.createAgentRun({ agent_run_kind: 'DRAFT_REASON', message: '대상 없음' }))).status).toBe(400)
  expect((await failure(api.createAgentRun({ agent_run_kind: 'REVIEW_REASONS', document_version_id: version, message: '조직은 검토 못 함' }))).status).toBe(403)
  expect((await failure(api.createAgentRun({ agent_run_kind: 'DRAFT_REASON', document_version_id: versionOf('led-c', 2), message: '남의 조직' }))).status).toBe(404)
  as('u-p1')
  expect((await failure(api.createAgentRun({ agent_run_kind: 'DRAFT_REASON', document_version_id: version, message: '기획은 작성 못 함' }))).status).toBe(403)
})

test('내 실행 목록은 내 것만 나오고 남의 실행에 이어 묻거나 조회하면 404다', async () => {
  as('u-a1')
  const mine = await api.createAgentRun({ agent_run_kind: 'ASK', message: '첫 질문' })
  const follow = await api.createAgentRun({ agent_run_kind: 'ASK', message: '이어 묻기', parent_agent_run_id: mine.agent_run_id })
  expect(follow.parent_agent_run_id).toBe(mine.agent_run_id)
  expect((await api.agentRuns()).map((r) => r.agent_run_id).sort()).toEqual([mine.agent_run_id, follow.agent_run_id].sort())
  as('u-a2')
  expect(await api.agentRuns()).toEqual([])
  expect((await failure(api.agentRun(mine.agent_run_id))).status).toBe(404)
  expect((await failure(api.createAgentRun({ agent_run_kind: 'ASK', message: '남의 대화', parent_agent_run_id: mine.agent_run_id }))).status).toBe(404)
})

test('회차를 닫으면 소명 실행 요청이 409 CYCLE_CLOSED로 막히고 다시 열면 풀린다', async () => {
  approveCycleTargets(server.db)
  as('u-p1')
  const cycle = (await api.cycles())[0]
  const closed = await api.closeCycle(cycle.collection_cycle_id, { collection_cycle_row_version: cycle.collection_cycle_row_version, reason: '11월 집계 확정' })
  expect(closed).toMatchObject({ collection_cycle_status: 'CLOSED', closed_by_app_user_id: 'u-p1' })
  expect(closed.collection_cycle_closed_at).toBeTruthy()
  as('u-a1')
  const blocked = await failure(api.createAgentRun({ agent_run_kind: 'DRAFT_REASON', document_version_id: versionOf('led-a', 3), message: '닫힌 회차' }))
  expect(blocked).toMatchObject({ status: 409, reason: 'CYCLE_CLOSED', message: '마감된 회차입니다' })
  expect((await api.createAgentRun({ agent_run_kind: 'ASK', message: '질문은 가능' })).agent_run_status).toBe('PENDING')

  as('u-p1')
  const reopened = await api.reopenCycle(cycle.collection_cycle_id, { collection_cycle_row_version: closed.collection_cycle_row_version, reason: '보완 제출 허용' })
  expect(reopened).toMatchObject({ collection_cycle_status: 'OPEN', collection_cycle_closed_at: null })
  as('u-a1')
  expect((await api.createAgentRun({ agent_run_kind: 'DRAFT_REASON', document_version_id: versionOf('led-a', 3), message: '다시 열림' })).agent_run_status).toBe('PENDING')
})

test('회차 마감은 경영기획만, 열린 회차에, 맞는 행 버전과 사유로 할 수 있다', async () => {
  approveCycleTargets(server.db)
  as('u-p1')
  const cycle = (await api.cycles())[0]
  as('u-a1')
  expect((await failure(api.closeCycle(cycle.collection_cycle_id, { collection_cycle_row_version: 1, reason: '권한 없음' }))).status).toBe(403)
  as('u-p1')
  expect((await failure(api.closeCycle(cycle.collection_cycle_id, { collection_cycle_row_version: 99, reason: '낡은 행 버전' }))).status).toBe(409)
  expect((await failure(api.closeCycle(cycle.collection_cycle_id, { collection_cycle_row_version: 1, reason: '' }))).status).toBe(400)
  expect((await failure(api.reopenCycle(cycle.collection_cycle_id, { collection_cycle_row_version: 1, reason: '열려 있음' }))).status).toBe(409)
  const closed = await api.closeCycle(cycle.collection_cycle_id, { collection_cycle_row_version: 1, reason: '마감' })
  expect((await failure(api.closeCycle(cycle.collection_cycle_id, { collection_cycle_row_version: closed.collection_cycle_row_version, reason: '또 마감' }))).status).toBe(409)
  expect((await failure(api.closeCycle('cycle-none', { collection_cycle_row_version: 1, reason: '없는 회차' }))).status).toBe(404)
})
