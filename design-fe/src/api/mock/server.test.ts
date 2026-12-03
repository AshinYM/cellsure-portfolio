import { beforeEach, expect, test } from 'vitest'
import { GAP_KIND, RESPONSIBILITY, REVIEW_ACTION, ROLE, WORKFLOW } from '../../domain/codes'
import { exceedingGaps } from '../../domain/reviewStage'
import { ApiError } from '../client'
import { api } from '../endpoints'
import { addReviewEvent, addVersion, specsOf } from './db'
import { CYCLE_ID } from './seed'
import { installMockServer, type MockServer } from './server'
import { MOCK_DB_KEY, MOCK_SAMPLES, MOCK_USER_KEY } from './shared'

let server: MockServer
const as = (userId: string) => localStorage.setItem(MOCK_USER_KEY, userId)
const versionOf = (ledgerId: string, no: number) => server.db.versions.find((v) => v.ledger_id === ledgerId && v.document_version_version_no === no)!
const xlsx = (name = 'ORG_A_회신_예시.xlsx', content = 'x') => new File([content], name)

function uploadForm(ledgerId: string, file: File, targetId: string | null = `target-${ledgerId}`): FormData {
  const form = new FormData()
  form.set('file', file)
  form.set('ledger_id', ledgerId)
  form.set('template_id', 'tpl-1')
  if (targetId !== null) form.set('cycle_target_id', targetId)
  form.set('document_version_upload_comment', '재제출')
  return form
}

async function codeOf(promise: Promise<unknown>): Promise<string> {
  try {
    await promise
    return 'OK'
  } catch (error) {
    return error instanceof ApiError ? error.code : 'UNEXPECTED'
  }
}

async function submitAllReasons(version = versionOf('led-a', 3)) {
  as('u-a1')
  const id = version.document_version_id
  const { gaps } = await api.gaps(id)
  const linked = new Set((await api.reasons(id)).flatMap((r) => r.links.map((l) => l.gap_cell_id)))
  await api.saveReason(id, { reason_revision_content: '변경 근거', gap_cell_ids: exceedingGaps(gaps).map((g) => g.gap_cell_id).filter((gapId) => !linked.has(gapId)) })
  const reasons = await api.reasons(id)
  return api.requestReview(id, { reason_revision_ids: reasons.map((r) => r.revisions.at(-1)!.reason_revision_id), document_version_row_version: version.document_version_row_version })
}

beforeEach(() => {
  server = installMockServer()
  // 목은 고른 사용자가 없으면 로그인 전이다. 따로 고르지 않은 시험은 경영기획 담당자1로 본다.
  as('u-p1')
})

test.each(['u-p1', 'u-p2'])('%s는 백엔드와 같은 PLANNER 역할로 로그인한다', async (userId) => {
  as(userId)

  expect((await api.me()).user.app_user_role).toBe('PLANNER')
  expect(await codeOf(api.users())).toBe('OK')
})

test('ORG-A v3의 갭은 계획 대비 4칸, 추정 변경 2칸이다', async () => {
  const view = await api.gaps(versionOf('led-a', 3).document_version_id)
  const kindOf = new Map(view.comparisons.map((c) => [c.gap_comparison_id, c.gap_comparison_comparison_kind]))
  const count = (kind: string) => view.gaps.filter((g) => kindOf.get(g.gap_comparison_id) === kind).length

  expect(count(GAP_KIND.PLAN)).toBe(4)
  expect(count(GAP_KIND.ESTIMATE)).toBe(2)
  expect(view.issues).toHaveLength(3)
})

test('시드 소명은 계정별 금액을 자동으로 요약한다', async () => {
  const reasons = await api.reasons(versionOf('led-a', 3).document_version_id)

  expect(reasons.map((r) => r.account_amounts)).toEqual([
    [{ data_row_account_key: '외주용역비', amount: '20' }],
    [{ data_row_account_key: '지급수수료', amount: '60' }],
  ])
})

test('전사 집계는 승인된 조직만 새 값으로 반영한다(640, Contingency -25, 615)', async () => {
  const aggregate = await api.aggregates(CYCLE_ID)
  const row = aggregate.values.find((v) => v.period_month === '2026-04-01' && v.account_key === '외주용역비')

  expect(row).toMatchObject({ approved_amount: '640', adjustment_amount: '-25', total_amount: '615' })
})

test('두 시나리오 비교는 승인분 +40, Contingency -5, 합계 +35다', async () => {
  const [s1, s2] = await api.scenarios(CYCLE_ID)
  const result = await api.scenarioComparison(s1.scenario_id, s2.scenario_id)
  const row = result.differences.find((v) => v.period_month === '2026-04-01' && v.account_key === '외주용역비')

  expect(row).toMatchObject({ approved_amount: '40', adjustment_amount: '-5', total_amount: '35' })
})

test('연결 합산은 별도 640에 자회사 120을 더한 760이고 소거는 적용하지 않는다', async () => {
  const result = await api.consolidated(CYCLE_ID)
  const row = result.values.find((v) => v.period_month === '2026-04-01' && v.account_key === '외주용역비')

  expect(row).toMatchObject({ separate_amount: '640', subsidiary_amount: '120', consolidated_amount: '760' })
  expect(result.intercompany_elimination_applied).toBe(false)
})

test('두 버전 비교(v1 ↔ v3)는 외주용역비 4월 +20, 광고선전비 4월 +30을 낸다', async () => {
  const differences = await api.compare(versionOf('led-a', 1).document_version_id, versionOf('led-a', 3).document_version_id)
  const numeric = differences.filter((d) => d.delta != null).map((d) => `${d.right_cell?.cell_value_source_cell} ${d.delta}`)

  expect(numeric).toEqual(['E1 20', 'E3 30'])
})

test('조직 담당자는 자기 조직 원장만 보고 다른 조직 버전은 거부된다', async () => {
  as('u-a1')

  expect((await api.ledgers()).map((l) => l.ledger_id)).toEqual(['led-a'])
  expect(await codeOf(api.lineage('led-b'))).toBe('FORBIDDEN')
  expect(await codeOf(api.aggregates(CYCLE_ID))).toBe('FORBIDDEN')
})

test('새 파일을 올리면 같은 원장의 검토 대기본은 대체됨이 되고 비교 기준은 현재 승인본으로 고정된다', async () => {
  as('u-a1')
  const before = versionOf('led-a', 3)

  const result = await api.upload(uploadForm('led-a', xlsx()))

  expect(result.version.document_version_version_no).toBe(4)
  expect(result.version.comparison_baseline_review_event_id).toBe(server.db.ledgers.find((l) => l.ledger_id === 'led-a')!.current_review_event_id)
  expect(versionOf('led-a', 3).document_version_workflow_status).toBe(WORKFLOW.SUPERSEDED)
  expect(versionOf('led-a', 3).superseded_by_document_version_id).toBe(result.version.document_version_id)
  expect(before.document_version_workflow_status).toBe(WORKFLOW.PENDING)
})

test('확장자가 다르거나 빈 파일은 업로드를 받지 않는다', async () => {
  expect(await codeOf(api.upload(uploadForm('led-a', xlsx('memo.txt'))))).toBe('UNREADABLE_FILE')
  expect(await codeOf(api.upload(uploadForm('led-a', xlsx('월별.xlsb'))))).toBe('UNREADABLE_FILE')
  expect(await codeOf(api.upload(uploadForm('led-a', xlsx('empty.xlsx', ''))))).toBe('INVALID_REQUEST')
  expect(server.db.versions.filter((v) => v.ledger_id === 'led-a')).toHaveLength(3)
})

test('갭 분석은 회차 제출 대상에 연결된 버전만 보이고 다른 회차의 최신 버전을 끌어오지 않는다', async () => {
  const otherCycle = { ...server.db.cycles[0], collection_cycle_id: 'cycle-2026-12', collection_cycle_collection_month: '2026-12-01' }
  server.db.cycles = [...server.db.cycles, otherCycle]
  server.db.targets = [...server.db.targets, { cycle_target_id: 'target-led-a-12', collection_cycle_id: otherCycle.collection_cycle_id, ledger_id: 'led-a', cycle_target_requested_at: '2026-12-01T08:30:00Z' }]
  as('u-a1')
  addVersion(server.db, { ...specsOf(server.db, versionOf('led-a', 3).document_version_id), ledgerId: 'led-a', cycleTargetId: 'target-led-a-12', uploaderId: 'u-a1', comment: '', fileName: '합성.xlsx', createdAt: '2026-12-01T09:00:00+09:00' })

  as('u-p1')
  const view = await api.gapAnalysis({ collection_cycle_id: CYCLE_ID })

  expect(view.comparisons.map((c) => c.cycle_target_id)).toEqual(['target-led-a', 'target-led-a', 'target-led-b', 'target-led-b', 'target-led-c', 'target-led-c'])
})

test('소명 목록도 회차 제출 대상에 연결된 버전의 소명만 보이고 다른 회차에 올린 버전의 소명은 빠진다', async () => {
  const otherCycle = { ...server.db.cycles[0], collection_cycle_id: 'cycle-2026-12', collection_cycle_collection_month: '2026-12-01' }
  server.db.cycles = [...server.db.cycles, otherCycle]
  server.db.targets = [...server.db.targets, { cycle_target_id: 'target-led-a-12', collection_cycle_id: otherCycle.collection_cycle_id, ledger_id: 'led-a', cycle_target_requested_at: '2026-12-01T08:30:00Z' }]
  as('u-a1')
  const { version } = addVersion(server.db, { ...specsOf(server.db, versionOf('led-a', 3).document_version_id), ledgerId: 'led-a', cycleTargetId: 'target-led-a-12', uploaderId: 'u-a1', comment: '', fileName: '합성.xlsx', createdAt: '2026-12-01T09:00:00+09:00' })
  const { gaps } = await api.gaps(version.document_version_id)
  await api.saveReason(version.document_version_id, { reason_revision_content: '다음 회차 근거', gap_cell_ids: exceedingGaps(gaps).map((g) => g.gap_cell_id) })

  as('u-p1')
  const reasons = await api.gapAnalysisReasons(CYCLE_ID)

  expect(reasons.length).toBeGreaterThan(0)
  expect(reasons.map((r) => r.reason.document_version_id)).not.toContain(version.document_version_id)
})

test('회차 없는 기준선은 제출 현황에 나오지 않고 명시한 대상의 월별 회신만 표시된다', async () => {
  as('u-d1')
  const baselineForm = uploadForm('led-d', xlsx('기준선.xlsx'), null)
  const baseline = await api.upload(baselineForm)
  expect(baseline.version.cycle_target_id).toBeNull()
  expect((await api.submissions(CYCLE_ID))[0].versions).toEqual([])

  const monthlyForm = uploadForm('led-d', xlsx('월별.xlsx'))
  expect(await codeOf(api.upload(monthlyForm))).toBe('INVALID_REQUEST')

  as('u-p1')
  await api.approve(baseline.version.document_version_id, { parse_run_id: baseline.parse_run.parse_run_id, document_version_row_version: baseline.version.document_version_row_version })
  as('u-d1')
  expect(await codeOf(api.upload(baselineForm))).toBe('INVALID_REQUEST')
  const monthly = await api.upload(monthlyForm)
  expect((await api.submissions(CYCLE_ID))[0].versions.map((version) => version.document_version_id)).toEqual([monthly.version.document_version_id])
})

test('승인하면 현재 반영 버전이 바뀌고, 철회하면 직전 승인본으로 돌아간다', async () => {
  const { version: v3 } = await submitAllReasons()
  as('u-p1')
  const run = server.db.parseRuns.find((r) => r.document_version_id === v3.document_version_id)!

  const approved = await api.approve(v3.document_version_id, { parse_run_id: run.parse_run_id, document_version_row_version: v3.document_version_row_version })
  expect(approved.ledger.current_review_event_id).toBe(approved.event.review_event_id)

  const revoked = await api.revoke(v3.document_version_id, { revoked_review_event_id: approved.event.review_event_id, document_version_row_version: approved.version.document_version_row_version })
  expect(revoked.version.document_version_workflow_status).toBe(WORKFLOW.PENDING)
  expect(revoked.ledger.current_review_event_id).toBe(approved.event.previous_approval_review_event_id)
})

test('올린 사람은 자기 파일을 승인·반려할 수 없다', async () => {
  const created = await api.upload(uploadForm('led-d', xlsx(), null))
  const input = { parse_run_id: created.parse_run.parse_run_id, document_version_row_version: created.version.document_version_row_version }

  expect(await codeOf(api.approve(created.version.document_version_id, input))).toBe('SELF_REVIEW_FORBIDDEN')
  expect(await codeOf(api.reject(created.version.document_version_id, { ...input, review_event_review_comment: '사유' }))).toBe('SELF_REVIEW_FORBIDDEN')

  as('u-p2')
  expect(await codeOf(api.approve(created.version.document_version_id, input))).toBe('OK')
})

test('반려는 사유가 있어야 하고 책임 정·부에게 알림 기록을 남긴다', async () => {
  const { version: v3 } = await submitAllReasons()
  as('u-p1')
  const input = { parse_run_id: 'x', document_version_row_version: v3.document_version_row_version }

  expect(await codeOf(api.reject(v3.document_version_id, { ...input, review_event_review_comment: ' ' }))).toBe('INVALID_REQUEST')
  const result = await api.reject(v3.document_version_id, { ...input, review_event_review_comment: '근거 보완' })

  expect(result.version.document_version_workflow_status).toBe(WORKFLOW.REJECTED)
  expect(server.db.notifications.filter((n) => n.review_event_id === result.event.review_event_id)).toHaveLength(2)
})

test('낡은 화면에서 보낸 판단은 충돌로 거부된다', async () => {
  const { version: v3 } = await submitAllReasons()
  as('u-p1')

  expect(await codeOf(api.approve(v3.document_version_id, { parse_run_id: 'x', document_version_row_version: 99 }))).toBe('CONFLICT')
})

test('소명 전 버전은 경영기획이 승인하거나 반려할 수 없다', async () => {
  const version = versionOf('led-a', 3)
  const id = version.document_version_id
  const run = server.db.parseRuns.find((r) => r.document_version_id === id)!
  const input = { parse_run_id: run.parse_run_id, document_version_row_version: version.document_version_row_version }

  await expect(api.approve(id, input)).rejects.toMatchObject({ status: 409, code: 'CONFLICT' })
  await expect(api.reject(id, { ...input, review_event_review_comment: '근거 보완' })).rejects.toMatchObject({ status: 409, code: 'CONFLICT' })
  expect(versionOf('led-a', 3)).toEqual(version)
})

test('기준 초과 갭이 0건인 월별 버전은 소명이나 검토 요청 없이 승인할 수 있다', async () => {
  const { version, parseRun } = addVersion(server.db, {
    ...specsOf(server.db, versionOf('led-b', 1).document_version_id),
    ledgerId: 'led-b', cycleTargetId: 'target-led-b', uploaderId: 'u-b1', comment: '',
    createdAt: '2026-11-09T09:00:00+09:00', fileName: '월별.xlsx', actualThroughMonth: 3,
  })
  const id = version.document_version_id
  const rowVersion = version.document_version_row_version
  as('u-b1')

  expect(exceedingGaps((await api.gaps(id)).gaps)).toEqual([])
  await expect(api.requestReview(id, { reason_revision_ids: [], document_version_row_version: rowVersion })).rejects.toMatchObject({ status: 409, code: 'CONFLICT' })
  await expect(api.saveReason(id, { reason_revision_content: '근거', gap_cell_ids: [] })).rejects.toMatchObject({ status: 409, code: 'CONFLICT' })

  as('u-p1')
  const result = await api.approve(id, { parse_run_id: parseRun.parse_run_id, document_version_row_version: rowVersion })
  expect(result.version.document_version_workflow_status).toBe(WORKFLOW.APPROVED)
})

test('검토 요청은 제출할 개정에 빠진 기준 초과 갭을 모두 반환하고 버전과 제출 시각을 유지한다', async () => {
  as('u-a1')
  const version = versionOf('led-a', 3)
  const id = version.document_version_id
  const { gaps } = await api.gaps(id)
  const [first, second] = await api.reasons(id)
  const seededIds = new Set([...first.links, ...second.links].map((link) => link.gap_cell_id))
  const remaining = exceedingGaps(gaps).filter((gap) => !seededIds.has(gap.gap_cell_id))
  await api.saveReason(id, { reason_revision_content: '나머지 변경 근거', gap_cell_ids: remaining.map((gap) => gap.gap_cell_id) })
  const submittedGapIds = new Set(first.links.map((link) => link.gap_cell_id))
  const missing = exceedingGaps(gaps).filter((gap) => !submittedGapIds.has(gap.gap_cell_id))
  const before = await api.reasons(id)

  await expect(api.requestReview(id, { reason_revision_ids: [first.revisions[0].reason_revision_id], document_version_row_version: version.document_version_row_version })).rejects.toMatchObject({
    status: 409, code: 'REASON_INCOMPLETE', message: `기준 초과 갭 ${missing.length}건의 소명이 누락되었습니다.`,
    details: missing.map(({ gap_cell_id }) => ({ gap_cell_id })),
  })
  expect(versionOf('led-a', 3)).toEqual(version)
  expect(await api.reasons(id)).toEqual(before)
  expect(server.db.reviewEvents.some((event) => event.document_version_id === id && event.review_event_action === REVIEW_ACTION.SUBMIT)).toBe(false)
})

test('검토 요청을 수락한 버전은 소명 저장이나 검토 재요청을 할 수 없다', async () => {
  const { version } = await submitAllReasons()
  const id = version.document_version_id
  const [reason] = await api.reasons(id)

  await expect(api.saveReason(id, { reason_revision_content: '변경', gap_cell_ids: reason.links.map((link) => link.gap_cell_id) })).rejects.toMatchObject({ status: 409, code: 'CONFLICT' })
  await expect(api.requestReview(id, { reason_revision_ids: [], document_version_row_version: version.document_version_row_version })).rejects.toMatchObject({ status: 409, code: 'CONFLICT' })
  expect(server.db.reviewEvents.filter((event) => event.document_version_id === id && event.review_event_action === REVIEW_ACTION.SUBMIT)).toHaveLength(1)
})

test('조직 담당자가 갭 셀을 묶어 소명을 저장하고 검토를 요청한다', async () => {
  as('u-a1')
  const v3 = versionOf('led-a', 3)
  const gaps = (await api.gaps(v3.document_version_id)).gaps
  const cellId = (address: string) => server.db.cells.find((c) => c.parse_run_id === server.db.parseRuns.find((r) => r.document_version_id === v3.document_version_id)!.parse_run_id && c.cell_value_source_cell === address)!.cell_value_id
  const ids = gaps.filter((g) => [cellId('E3'), cellId('F3')].includes(g.current_cell_value_id ?? '')).map((g) => g.gap_cell_id)

  const saved = await api.saveReason(v3.document_version_id, { reason_revision_content: '5월 캠페인을 4월로 앞당김', gap_cell_ids: ids })
  expect(saved.account_amounts).toEqual([{ data_row_account_key: '광고선전비', amount: '50' }])
  expect(await codeOf(api.saveReason(v3.document_version_id, { reason_revision_content: '', gap_cell_ids: ids }))).toBe('INVALID_REQUEST')

  const all = await api.reasons(v3.document_version_id)
  const result = await api.requestReview(v3.document_version_id, { reason_revision_ids: all.flatMap((r) => r.revisions.map((x) => x.reason_revision_id)), document_version_row_version: v3.document_version_row_version })
  expect(result.event.review_event_action).toBe(REVIEW_ACTION.SUBMIT)
  expect(result.version.document_version_workflow_status).toBe(WORKFLOW.PENDING)
  expect((await api.reasons(v3.document_version_id)).every((r) => r.revisions[0].reason_revision_submitted_at != null)).toBe(true)
})

test('소명 정리본은 검토 큐에서만 쓰고, 조직 소명과 따로 보존된다', async () => {
  const id = versionOf('led-a', 3).document_version_id
  const [first] = await api.reasons(id)
  const input = { based_on_reason_revision_id: first.revisions[0].reason_revision_id, reason_revision_content: '일정 조정, 연간 총액 변동 없음' }
  expect(await codeOf(api.savePlanningRevision(first.reason.gap_reason_id, input))).toBe('CONFLICT')
  addReviewEvent(server.db, { versionId: id, action: REVIEW_ACTION.SUBMIT, toStatus: WORKFLOW.PENDING, actorId: 'u-a1', at: '2026-11-08T09:00:00Z' })

  const saved = await api.savePlanningRevision(first.reason.gap_reason_id, input)

  expect(saved.revisions.map((r) => r.reason_revision_content)).toEqual(['외주 일정 앞당김(예시)', '일정 조정, 연간 총액 변동 없음'])
})

test('Contingency를 같은 달에 다시 넣으면 그 달 값이 바뀌고 이력이 남는다', async () => {
  await api.saveAdjustments(CYCLE_ID, { items: [{ adjustment_item_period_month: '2026-04', adjustment_item_amount: '0', adjustment_item_reason: '유보 해제' }] })

  const row = (await api.aggregates(CYCLE_ID)).values.find((v) => v.period_month === '2026-04-01' && v.account_key === '외주용역비')
  expect(row?.total_amount).toBe('640')
  expect(await api.adjustments(CYCLE_ID)).toHaveLength(3)
  expect(await codeOf(api.saveAdjustments(CYCLE_ID, { items: [{ adjustment_item_period_month: '2026-04', adjustment_item_amount: 'x', adjustment_item_reason: '' }] }))).toBe('INVALID_REQUEST')
})

test('시나리오 이름이 겹치면 저장하지 않는다', async () => {
  const input = { scenario_name: 'S3 지금', collection_cycle_id: CYCLE_ID, template_id: 'tpl-1' }

  expect((await api.saveScenario(input)).versions).toHaveLength(3)
  expect(await codeOf(api.saveScenario(input))).toBe('CONFLICT')
})

test('갭 기준은 다음 회차 기준으로 따로 저장되고 현재 기준은 그대로다', async () => {
  expect(await codeOf(api.saveGapPolicy(CYCLE_ID, { gap_policy_rate_threshold: '-1' }))).toBe('INVALID_REQUEST')
  await api.saveGapPolicy(CYCLE_ID, { gap_policy_rate_threshold: '10', gap_policy_amount_threshold: null })

  const view = await api.gapPolicies(CYCLE_ID)
  expect(view.current_policy.gap_policy_rate_threshold).toBeNull()
  expect(view.planned_policy?.gap_policy_rate_threshold).toBe('10')
})

test('수동 Ping과 수신자 설정은 경영기획만 할 수 있다', async () => {
  const v2 = versionOf('led-b', 2)
  expect(await api.ping({ document_version_id: v2.document_version_id })).toHaveLength(2)

  const member = (await api.pingSettings(CYCLE_ID)).memberships.find((m) => m.organization_member_id === 'mem-u-b2')!
  const saved = await api.savePingSettings(CYCLE_ID, { recipients: [{ organization_member_id: member.organization_member_id, organization_member_receive_ping: false, organization_member_row_version: member.organization_member_row_version }], gap_policy_ping_rules: { remind_after_days: 3, remind_before_due_days: 5 } })
  expect(saved.memberships.find((m) => m.organization_member_id === 'mem-u-b2')?.organization_member_receive_ping).toBe(false)
  expect(await api.ping({ document_version_id: v2.document_version_id })).toHaveLength(1)

  as('u-a1')
  expect(await codeOf(api.ping({ document_version_id: versionOf('led-a', 3).document_version_id }))).toBe('FORBIDDEN')
})

test('저장된 목 사용자가 없으면 로그인 전으로 보아 로그인 화면부터 시작한다', async () => {
  localStorage.removeItem(MOCK_USER_KEY)
  expect(await codeOf(api.me())).toBe('UNAUTHENTICATED')
})

test('로그인하지 않았거나 목에 없는 기능은 실패로 알린다', async () => {
  expect(await codeOf(api.exportXlsx({ review_event_ids: [] }))).toBe('PROCESSING_FAILED')
  expect(await codeOf(api.source(versionOf('led-a', 1).document_version_id))).toBe('NOT_FOUND')
  as('nobody')
  expect(await codeOf(api.me())).toBe('UNAUTHENTICATED')
})

test('목 데이터는 같은 탭에서 서버를 다시 만들어도 이어지고, 저장 기록을 지우면 시드로 돌아간다', async () => {
  as('u-a1')
  await api.upload(uploadForm('led-a', xlsx()))

  const resumed = installMockServer()
  expect(resumed.db.versions.filter((v) => v.ledger_id === 'led-a')).toHaveLength(4)

  sessionStorage.removeItem(MOCK_DB_KEY)
  expect(installMockServer().db.versions.filter((v) => v.ledger_id === 'led-a')).toHaveLength(3)
})

test('깨진 저장 기록은 버리고 시드로 시작한다', () => {
  sessionStorage.setItem(MOCK_DB_KEY, '{"versions":')

  expect(installMockServer().db.versions.length).toBeGreaterThan(0)
})

test('합성 파일 이름으로 확인 필요 칸이 있는 버전과 없는 버전을 만든다', async () => {
  as('u-b1')
  const withIssue = await api.upload(uploadForm('led-b', xlsx(MOCK_SAMPLES[0].name)))
  expect((await api.recognition(withIssue.version.document_version_id)).issues).toHaveLength(1)
  expect(withIssue.parse_run.parse_run_recognized_cell_count).toBe(withIssue.parse_run.parse_run_candidate_cell_count - 1)

  as('u-a1')
  const clean = await api.upload(uploadForm('led-a', xlsx(MOCK_SAMPLES[1].name)))
  expect((await api.recognition(clean.version.document_version_id)).issues).toHaveLength(0)
  expect(clean.parse_run.parse_run_recognized_cell_count).toBe(clean.parse_run.parse_run_candidate_cell_count)
})

test('경영기획이 역할 미지정 사용자에게 역할과 담당 조직을 지정하면 그 조직 원장이 보인다', async () => {
  const target = (await api.users()).find((u) => u.user.app_user_id === 'u-n1')!
  expect(target.user.app_user_role).toBe(ROLE.NONE)

  const saved = await api.assignUser('u-n1', {
    app_user_role: ROLE.ORG, app_user_row_version: target.user.app_user_row_version,
    memberships: [{ organization_id: 'org-d', organization_member_responsibility: RESPONSIBILITY.PRIMARY, organization_member_active: true }],
  })

  expect(saved.user.app_user_role).toBe(ROLE.ORG)
  expect(saved.memberships.map((m) => m.organization_id)).toEqual(['org-d'])
  expect(server.db.auditEvents[0].audit_event_target_key).toBe('u-n1')
  as('u-n1')
  expect((await api.ledgers()).map((l) => l.ledger_id)).toEqual(['led-d'])
})

test('경영기획이 역할 미지정 사용자를 삭제하면 목록에서 빠지고 감사 기록이 남는다', async () => {
  const deleted = await api.deleteUser('u-n1')

  expect(deleted.app_user_id).toBe('u-n1')
  expect((await api.users()).some((u) => u.user.app_user_id === 'u-n1')).toBe(false)
  expect(server.db.auditEvents[0]).toMatchObject({ audit_event_target_key: 'u-n1', audit_event_target_type: 'APP_USER' })
})

test('역할이 있거나 기록이 남은 사용자는 삭제할 수 없고, 조직 담당자는 삭제할 수 없다', async () => {
  expect(await codeOf(api.deleteUser('u-a1'))).toBe('CONFLICT')
  expect(await codeOf(api.deleteUser('없는-사용자'))).toBe('NOT_FOUND')
  server.db.auditEvents = [{ audit_event_id: 'audit-x', app_user_id: 'u-n1', audit_event_action: '로그인', audit_event_target_type: 'APP_USER', audit_event_target_key: 'u-n1', audit_event_redacted_detail: null, audit_event_occurred_at: '2026-11-25T00:00:00+09:00' }]
  expect(await codeOf(api.deleteUser('u-n1'))).toBe('CONFLICT')

  as('u-a1')
  expect(await codeOf(api.deleteUser('u-n1'))).toBe('FORBIDDEN')
})

test('역할·조직 지정은 낡은 화면에서 보내면 충돌이고, 조직 담당자는 할 수 없다', async () => {
  const input = { app_user_role: ROLE.ORG, app_user_row_version: 99, memberships: [] }
  expect(await codeOf(api.assignUser('u-n1', input))).toBe('CONFLICT')
  expect(await codeOf(api.assignUser('u-n1', { ...input, app_user_row_version: 1, app_user_role: '없는 역할' }))).toBe('INVALID_REQUEST')

  as('u-a1')
  expect(await codeOf(api.assignUser('u-n1', { ...input, app_user_row_version: 1 }))).toBe('FORBIDDEN')
})

test('담당 조직을 해제하면 배정은 지워지지 않고 비활성으로 남는다', async () => {
  const backup = (await api.users()).find((u) => u.user.app_user_id === 'u-n1')!
  await api.assignUser('u-n1', {
    app_user_role: ROLE.ORG, app_user_row_version: backup.user.app_user_row_version,
    memberships: [{ organization_id: 'org-a', organization_member_responsibility: RESPONSIBILITY.BACKUP, organization_member_active: true }],
  })
  const target = (await api.users()).find((u) => u.user.app_user_id === 'u-a2')!
  const membership = target.memberships[0]

  const saved = await api.assignUser('u-a2', {
    app_user_role: ROLE.ORG, app_user_row_version: target.user.app_user_row_version,
    memberships: [{ organization_id: membership.organization_id, organization_member_responsibility: membership.organization_member_responsibility, organization_member_active: false, organization_member_row_version: membership.organization_member_row_version }],
  })

  expect(saved.memberships[0]).toMatchObject({ organization_member_active: false, organization_member_row_version: 2 })
  as('u-a2')
  expect(await api.ledgers()).toEqual([])
})

test('변경 뒤 활성 경영기획이 2명 미만이거나 조직의 활성 정이 0명이 되면 409 CONFLICT를 주고, 부는 0명이 되어도 저장한다', async () => {
  const planner = (await api.users()).find((u) => u.user.app_user_id === 'u-p1')!
  expect(await codeOf(api.assignUser('u-p1', {
    app_user_role: ROLE.ORG, app_user_row_version: planner.user.app_user_row_version, memberships: [],
  }))).toBe('CONFLICT')

  const primary = (await api.users()).find((u) => u.user.app_user_id === 'u-a1')!
  const pMem = primary.memberships[0]
  expect(await codeOf(api.assignUser('u-a1', {
    app_user_role: ROLE.ORG, app_user_row_version: primary.user.app_user_row_version,
    memberships: [{ organization_id: pMem.organization_id, organization_member_responsibility: RESPONSIBILITY.BACKUP, organization_member_active: true, organization_member_row_version: pMem.organization_member_row_version }],
  }))).toBe('CONFLICT')

  // 12/1 PM 결정: 부는 필수가 아니다. 유일한 부를 해제해도 저장된다.
  const secondary = (await api.users()).find((u) => u.user.app_user_id === 'u-a2')!
  const sMem = secondary.memberships[0]
  const saved = await api.assignUser('u-a2', {
    app_user_role: ROLE.ORG, app_user_row_version: secondary.user.app_user_row_version,
    memberships: [{ organization_id: sMem.organization_id, organization_member_responsibility: sMem.organization_member_responsibility, organization_member_active: false, organization_member_row_version: sMem.organization_member_row_version }],
  })
  expect(saved.memberships[0].organization_member_active).toBe(false)
})

test('서버가 목록을 어떤 순서로 주든 버전·판단·개정·회차는 오래된 것부터 읽는다', async () => {
  server.db.versions = [...server.db.versions].reverse()
  server.db.reviewEvents = [...server.db.reviewEvents].reverse()
  server.db.cycles = [...server.db.cycles, { ...server.db.cycles[0], collection_cycle_id: 'cycle-old', collection_cycle_collection_month: '2026-10-01', collection_cycle_status: 'CLOSED' }]

  const lineage = await api.lineage('led-a')
  expect(lineage.versions.map((v) => v.document_version_version_no)).toEqual([1, 2, 3])
  expect(lineage.review_events.map((e) => e.review_event_acted_at)).toEqual([...lineage.review_events.map((e) => e.review_event_acted_at)].sort())
  expect((await api.submissions(CYCLE_ID)).find((s) => s.ledger.ledger_id === 'led-a')?.versions.at(-1)?.document_version_version_no).toBe(3)
  expect((await api.cycles()).map((c) => c.collection_cycle_id)).toEqual(['cycle-old', CYCLE_ID])
  expect((await api.adjustments(CYCLE_ID)).map((a) => a.set.adjustment_set_revision_no)).toEqual([2, 1])
})

test('갭 분석 응답은 갭마다 비교한 기준 셀도 함께 준다', async () => {
  const overview = await api.gapAnalysis({ collection_cycle_id: CYCLE_ID, organization_id: 'org-a', comparison_kind: GAP_KIND.PLAN })
  const cellById = new Map(overview.cells.map((c) => [c.cell_value_id, c]))
  const gap = overview.gaps.find((g) => g.gap_cell_delta_value === '60')!

  expect(cellById.get(gap.current_cell_value_id ?? '')?.cell_value_normalized_value).toBe('260')
  expect(cellById.get(gap.baseline_cell_value_id ?? '')?.cell_value_normalized_value).toBe('200')
})

/** 검토 요청 뒤 반려된 버전으로 만든다(시드 모양과 무관하게 최신 반려본을 만든다). */
function rejectAfterSubmit(id: string): void {
  addReviewEvent(server.db, { versionId: id, action: REVIEW_ACTION.SUBMIT, toStatus: WORKFLOW.PENDING, actorId: 'u-a1', at: '2026-11-08T09:00:00Z' })
  addReviewEvent(server.db, { versionId: id, action: REVIEW_ACTION.REJECT, toStatus: WORKFLOW.REJECTED, actorId: 'u-p2', at: '2026-11-09T09:00:00Z', comment: '근거 보완' })
}

async function gapIdsAt(id: string, addresses: string[]): Promise<string[]> {
  const run = server.db.parseRuns.find((r) => r.document_version_id === id)!
  const cellIds = new Set(server.db.cells.filter((c) => c.parse_run_id === run.parse_run_id && addresses.includes(c.cell_value_source_cell)).map((c) => c.cell_value_id))
  return exceedingGaps((await api.gaps(id)).gaps).filter((g) => cellIds.has(g.current_cell_value_id ?? '')).map((g) => g.gap_cell_id)
}

const latestOriginal = (view: { revisions: Array<{ reason_revision_id: string; reason_revision_reason_kind: string }> }) => view.revisions.filter((r) => r.reason_revision_reason_kind === 'ORIGINAL').at(-1)!.reason_revision_id

test('최신 반려본은 소명을 고쳐 셀을 빼고, 뺀 셀로 새 소명을 써서 같은 버전으로 검토를 재요청한다', async () => {
  const id = versionOf('led-a', 3).document_version_id
  rejectAfterSubmit(id)
  as('u-a1')
  const split = await api.saveReason(id, { reason_revision_content: '광고 일정 조정', gap_cell_ids: await gapIdsAt(id, ['E3', 'F3']) })

  const revised = await api.reviseReason(split.reason.gap_reason_id, { reason_revision_content: '4월 광고 일정 조정', gap_cell_ids: await gapIdsAt(id, ['E3']) })
  const added = await api.saveReason(id, { reason_revision_content: '5월 광고 집행', gap_cell_ids: await gapIdsAt(id, ['F3']) })

  expect(revised.revisions.map((r) => [r.reason_revision_revision_no, r.reason_revision_content])).toEqual([[1, '광고 일정 조정'], [2, '4월 광고 일정 조정']])
  expect(revised.links.map((l) => l.gap_cell_id)).toEqual(await gapIdsAt(id, ['E3']))
  expect(added.links.map((l) => l.gap_cell_id)).toEqual(await gapIdsAt(id, ['F3']))

  const reasons = await api.reasons(id)
  const stale = split.revisions[0].reason_revision_id
  const rowVersion = versionOf('led-a', 3).document_version_row_version
  expect(await codeOf(api.requestReview(id, { reason_revision_ids: reasons.map((r) => (r.reason.gap_reason_id === split.reason.gap_reason_id ? stale : latestOriginal(r))), document_version_row_version: rowVersion }))).toBe('CONFLICT')

  const result = await api.requestReview(id, { reason_revision_ids: reasons.map(latestOriginal), document_version_row_version: rowVersion })

  expect(result.event.review_event_from_status).toBe(WORKFLOW.REJECTED)
  expect(result.version.document_version_workflow_status).toBe(WORKFLOW.PENDING)
  expect(server.db.reviewEvents.filter((e) => e.document_version_id === id && e.review_event_action === REVIEW_ACTION.SUBMIT)).toHaveLength(2)
  // 다시 검토 큐라 조직 소명은 고칠 수 없다.
  expect(await codeOf(api.reviseReason(added.reason.gap_reason_id, { reason_revision_content: '변경', gap_cell_ids: await gapIdsAt(id, ['F3']) }))).toBe('CONFLICT')
})

test('새 소명도 다른 소명의 최신 개정에 묶인 셀은 연결하지 못한다(D-17)', async () => {
  const id = versionOf('led-a', 3).document_version_id
  as('u-a1')
  expect(await codeOf(api.saveReason(id, { reason_revision_content: '중복', gap_cell_ids: await gapIdsAt(id, ['E1', 'E3']) }))).toBe('DECISION_REQUIRED')
  expect(await codeOf(api.saveReason(id, { reason_revision_content: '새 칸', gap_cell_ids: await gapIdsAt(id, ['E3']) }))).toBe('OK')
})

test('소명 수정은 다른 소명의 최신 개정에 묶인 셀을 가져오지 못하고, 빈 글이나 빈 셀 묶음은 받지 않는다', async () => {
  const id = versionOf('led-a', 3).document_version_id
  as('u-a1')
  const [first] = await api.reasons(id)

  expect(await codeOf(api.reviseReason(first.reason.gap_reason_id, { reason_revision_content: '묶음 변경', gap_cell_ids: await gapIdsAt(id, ['E1', 'F2']) }))).toBe('DECISION_REQUIRED')
  expect(await codeOf(api.reviseReason(first.reason.gap_reason_id, { reason_revision_content: ' ', gap_cell_ids: await gapIdsAt(id, ['E1']) }))).toBe('INVALID_REQUEST')
  expect(await codeOf(api.reviseReason(first.reason.gap_reason_id, { reason_revision_content: '변경', gap_cell_ids: [] }))).toBe('INVALID_REQUEST')
  // 소명 전 버전에서도 같은 수정이 된다.
  expect((await api.reviseReason(first.reason.gap_reason_id, { reason_revision_content: '외주 일정 앞당김(수정)', gap_cell_ids: await gapIdsAt(id, ['E1', 'E3']) })).links.map((l) => l.gap_cell_id)).toEqual(await gapIdsAt(id, ['E1', 'E3']))
  as('u-p1')
  expect(await codeOf(api.reviseReason(first.reason.gap_reason_id, { reason_revision_content: '변경', gap_cell_ids: await gapIdsAt(id, ['E1']) }))).toBe('FORBIDDEN')
})

test('최신이 아닌 반려본과 소명할 갭이 없는 반려본은 소명 작성·수정·재요청을 받지 않는다', async () => {
  as('u-a1')
  const older = versionOf('led-a', 2)
  expect(await codeOf(api.saveReason(older.document_version_id, { reason_revision_content: '근거', gap_cell_ids: await gapIdsAt(older.document_version_id, ['E1']) }))).toBe('CONFLICT')
  expect(await codeOf(api.requestReview(older.document_version_id, { reason_revision_ids: [], document_version_row_version: older.document_version_row_version }))).toBe('CONFLICT')

  const { version } = addVersion(server.db, {
    ...specsOf(server.db, versionOf('led-b', 1).document_version_id),
    ledgerId: 'led-b', cycleTargetId: 'target-led-b', uploaderId: 'u-b1', comment: '', createdAt: '2026-11-09T09:00:00+09:00', fileName: '월별.xlsx', actualThroughMonth: 3,
  })
  addReviewEvent(server.db, { versionId: version.document_version_id, action: REVIEW_ACTION.REJECT, toStatus: WORKFLOW.REJECTED, actorId: 'u-p1', at: '2026-11-10T09:00:00Z', comment: '엑셀 수정 필요' })
  as('u-b1')
  const rejected = server.db.versions.find((v) => v.document_version_id === version.document_version_id)!
  expect(await codeOf(api.requestReview(rejected.document_version_id, { reason_revision_ids: [], document_version_row_version: rejected.document_version_row_version }))).toBe('CONFLICT')
})
