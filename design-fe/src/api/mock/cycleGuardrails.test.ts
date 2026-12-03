import { expect, test } from 'vitest'
import { api } from '../endpoints'
import { installMockServer } from './server'
import { MOCK_USER_KEY } from './shared'
import { addReviewEvent, addVersion, specsOf } from './db'
import { approveCycleTargets } from '../../test/cycles'

function setup() {
  const server = installMockServer()
  localStorage.setItem(MOCK_USER_KEY, 'u-p1')
  const cycle = server.db.cycles[0]
  server.db.cycles = [{ ...cycle, collection_cycle_collection_month: '2026-01-01' }]
  return server
}
function form(target = 'target-led-a', boundary = '2026-01', manual?: string) {
  const data = new FormData()
  // 목은 실제 엑셀 대신 파일명의 합성 머리글 시나리오를 읽는다.
  data.set('file', new File(['x'], `합성_경계월_${boundary}.xlsx`))
  data.set('ledger_id', target === 'target-led-c' ? 'led-c' : 'led-a')
  data.set('template_id', 'tpl-1')
  data.set('cycle_target_id', target)
  if (manual !== undefined) data.set('document_version_actual_through_month', manual)
  return data
}

test.each(['2026-09', '2026-02', '2025-01', '미상'])('회차와 파일 경계월이 다르거나 없으면 무적재 422: %s', async (boundary) => {
  const { db } = setup()
  const before = JSON.stringify(db)
  await expect(api.upload(form('target-led-a', boundary))).rejects.toMatchObject({ status: 422, code: 'UPLOAD_BLOCKED', details: [expect.objectContaining({ sheet: '답안지_IFRS15後' })] })
  expect(JSON.stringify(db)).toBe(before)
})

test('파일 경계월이 맞아도 수동 월이 다르면 422이며 기준선은 회차 검사를 받지 않는다', async () => {
  const { db } = setup()
  await expect(api.upload(form('target-led-a', '2026-01', '3'))).rejects.toMatchObject({ status: 422, code: 'UPLOAD_BLOCKED' })
  db.ledgers = db.ledgers.map((l) => l.ledger_id === 'led-a' ? { ...l, plan_review_event_id: null } : l)
  const data = form('target-led-a', '2026-09', '3')
  data.delete('cycle_target_id')
  expect((await api.upload(data)).version.cycle_target_id).toBeNull()
})

test('이미 승인된 회차 대상은 철회 전 재업로드를 409로 막는다', async () => {
  const { db } = setup()
  const before = JSON.stringify(db)
  await expect(api.upload(form('target-led-c'))).rejects.toMatchObject({ status: 409, code: 'CONFLICT' })
  expect(JSON.stringify(db)).toBe(before)
})

test('미승인 대상이 있으면 수동 마감을 409로 막는다', async () => {
  const { db } = setup()
  await expect(api.closeCycle(db.cycles[0].collection_cycle_id, { collection_cycle_row_version: 1, reason: '마감' })).rejects.toMatchObject({ status: 409 })
  expect(db.cycles).toHaveLength(1)
  expect(db.cycles[0].collection_cycle_status).toBe('OPEN')
})

test('마감은 다음 달과 첨부1 대상만 만들고 최신 정책·익월 10일 마감일을 적용한다', async () => {
  const { db } = setup()
  approveCycleTargets(db)
  db.policies.push({ ...db.policies[0], gap_policy_id: 'policy-next', gap_policy_revision_no: 2 })
  db.ledgers.push({ ...db.ledgers[0], ledger_id: 'parse-only', template_id: 'tpl-2' })
  await api.closeCycle(db.cycles[0].collection_cycle_id, { collection_cycle_row_version: 1, reason: '전부 승인' })
  const next = db.cycles.find((c) => c.collection_cycle_collection_month === '2026-02-01')!
  expect(next).toMatchObject({ collection_cycle_status: 'OPEN', gap_policy_id: 'policy-next', collection_cycle_due_at: '2026-03-10T18:00:00+09:00' })
  expect(db.targets.filter((t) => t.collection_cycle_id === next.collection_cycle_id)).toHaveLength(4)
  expect(db.auditEvents.some((e) => e.audit_event_action === 'CYCLE_OPENED' && e.audit_event_target_key === next.collection_cycle_id)).toBe(true)
})

test('수동 회차 재개는 뒤 달에 마감 회차가 있으면 409로 막고 최신 마감 회차만 허용한다', async () => {
  const { db } = setup()
  approveCycleTargets(db)
  const janClosed = await api.closeCycle(db.cycles[0].collection_cycle_id, { collection_cycle_row_version: 1, reason: '1월 마감' })
  approveCycleTargets(db, db.cycles.find((c) => c.collection_cycle_collection_month === '2026-02-01')!.collection_cycle_id)
  const feb = db.cycles.find((c) => c.collection_cycle_collection_month === '2026-02-01')!
  const febClosed = await api.closeCycle(feb.collection_cycle_id, { collection_cycle_row_version: feb.collection_cycle_row_version, reason: '2월 마감' })
  await expect(api.reopenCycle(janClosed.collection_cycle_id, { collection_cycle_row_version: janClosed.collection_cycle_row_version, reason: '과거 재개 시도' })).rejects.toMatchObject({ status: 409, code: 'CONFLICT' })
  const febReopened = await api.reopenCycle(febClosed.collection_cycle_id, { collection_cycle_row_version: febClosed.collection_cycle_row_version, reason: '최신 마감 재개' })
  expect(febReopened.collection_cycle_status).toBe('OPEN')
})

test('같은 원장에 검토 대기본이 있으면 마감 회차 승인 철회는 아무 것도 바꾸지 않는다', async () => {
  const { db } = setup()
  approveCycleTargets(db)
  const jan = db.cycles[0]
  await api.closeCycle(jan.collection_cycle_id, { collection_cycle_row_version: jan.collection_cycle_row_version, reason: '1월 마감' })
  const feb = db.cycles.find((cycle) => cycle.collection_cycle_collection_month === '2026-02-01')!
  const target = db.targets.find((item) => item.collection_cycle_id === feb.collection_cycle_id && item.ledger_id === 'led-c')!
  const approved = db.versions.find((version) => version.cycle_target_id === 'target-led-c')!
  const approval = db.reviewEvents.find((event) => event.document_version_id === approved.document_version_id && event.review_event_action === 'APPROVE')!
  addVersion(db, { ...specsOf(db, approved.document_version_id), ledgerId: 'led-c', cycleTargetId: target.cycle_target_id, uploaderId: 'u-c1', fileName: '합성.xlsx', comment: '', createdAt: '2026-02-01T09:00:00+09:00' })
  const before = JSON.stringify(db)

  await expect(api.revoke(approved.document_version_id, { document_version_row_version: approved.document_version_row_version, revoked_review_event_id: approval.review_event_id })).rejects.toMatchObject({ status: 409, code: 'DECISION_REQUIRED' })
  expect(JSON.stringify(db)).toBe(before)
})

test('과거 승인 철회는 회차를 재개하고 후행 업로드·승인·마감을 막으며 재마감은 다음 달을 중복 생성하지 않는다', async () => {
  const { db } = setup()
  approveCycleTargets(db)
  const jan = db.cycles[0]
  await api.closeCycle(jan.collection_cycle_id, { collection_cycle_row_version: 1, reason: '1월 마감' })
  const feb = db.cycles.find((c) => c.collection_cycle_collection_month === '2026-02-01')!
  expect(feb).toBeTruthy()
  const target = db.targets.find((t) => t.collection_cycle_id === feb.collection_cycle_id && t.ledger_id === 'led-a')!
  const janVersion = db.versions.filter((v) => v.cycle_target_id === 'target-led-a').at(-1)!
  const approval = db.reviewEvents.findLast((e) => e.document_version_id === janVersion.document_version_id && e.review_event_action === 'APPROVE')!
  await api.revoke(janVersion.document_version_id, { document_version_row_version: janVersion.document_version_row_version, revoked_review_event_id: approval.review_event_id })
  expect(db.cycles.find((c) => c.collection_cycle_id === jan.collection_cycle_id)?.collection_cycle_status).toBe('OPEN')
  expect(db.ledgers.find((l) => l.ledger_id === 'led-a')?.current_review_event_id).toBe(approval.previous_approval_review_event_id)
  const febVersion = addVersion(db, { ...specsOf(db, janVersion.document_version_id), ledgerId: 'led-a', cycleTargetId: target.cycle_target_id, uploaderId: 'u-a1', fileName: '합성.xlsx', comment: '', createdAt: '2026-02-01T09:00:00+09:00' }).version
  await expect(api.upload(form(target.cycle_target_id, '2026-02'))).rejects.toMatchObject({ status: 409 })
  await expect(api.approve(febVersion.document_version_id, { document_version_row_version: febVersion.document_version_row_version, parse_run_id: db.parseRuns.find((r) => r.document_version_id === febVersion.document_version_id)!.parse_run_id })).rejects.toMatchObject({ status: 409 })
  await expect(api.closeCycle(feb.collection_cycle_id, { collection_cycle_row_version: 1, reason: '후행 마감' })).rejects.toMatchObject({ status: 409 })
  const corrected = (await api.upload(form())).version
  addReviewEvent(db, { versionId: corrected.document_version_id, action: 'APPROVE', toStatus: 'APPROVED', actorId: 'u-p1', at: '2026-01-31T09:00:00+09:00' })
  const reopened = db.cycles.find((c) => c.collection_cycle_id === jan.collection_cycle_id)!
  await api.closeCycle(jan.collection_cycle_id, { collection_cycle_row_version: reopened.collection_cycle_row_version, reason: '정정 마감' })
  expect(db.cycles).toHaveLength(2)
  expect((await api.upload(form(target.cycle_target_id, '2026-02'))).version.cycle_target_id).toBe(target.cycle_target_id)
})

test('12월 마감은 다음 연도 회차를 만들지 않는다', async () => {
  const { db } = setup()
  db.cycles[0].collection_cycle_collection_month = '2026-12-01'
  approveCycleTargets(db)
  await api.closeCycle(db.cycles[0].collection_cycle_id, { collection_cycle_row_version: 1, reason: '연말' })
  expect(db.cycles).toHaveLength(1)
})
