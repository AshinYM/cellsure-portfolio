import { expect, test } from 'vitest'
import { api } from '../endpoints'
import { installMockServer } from './server'
import { MOCK_USER_KEY } from './shared'

function setup(userId = 'u-p1') {
  const server = installMockServer()
  localStorage.setItem(MOCK_USER_KEY, userId)
  return server
}

test('계획연도를 열면 활성 TEAM 조직별 첨부1 원장, 1~12월 미개시 회차, 제출 대상을 만들고 감사 기록을 남긴다(API-SY-07)', async () => {
  const { db } = setup()

  const result = await api.openPlanningYear({ planning_year: 2027 })

  expect(result).toEqual({ planning_year: 2027, ledgers_created: 4, cycles_created: 12, cycle_targets_created: 48 })
  const ledgers = db.ledgers.filter((l) => l.ledger_planning_year === 2027)
  expect(ledgers.map((l) => l.ledger_name)).toContain('ORG-A 첨부1 2027')
  expect(ledgers.every((l) => l.template_id === 'tpl-1')).toBe(true)
  const cycles = db.cycles.filter((c) => c.collection_cycle_planning_year === 2027)
  expect(cycles.map((c) => c.collection_cycle_collection_month)).toEqual(Array.from({ length: 12 }, (_, i) => `2027-${String(i + 1).padStart(2, '0')}-01`))
  expect(cycles.every((c) => c.collection_cycle_status === 'NOT_OPENED')).toBe(true)
  expect(cycles[0].collection_cycle_due_at).toBe('2027-02-10T18:00:00+09:00')
  expect(cycles[11].collection_cycle_due_at).toBe('2028-01-10T18:00:00+09:00')
  // 목 감사 기록은 최신이 맨 앞이다(agent.ts와 같은 순서).
  expect(db.auditEvents[0]).toMatchObject({ audit_event_action: 'PLANNING_YEAR_OPENED', audit_event_target_type: 'PLANNING_YEAR', audit_event_target_key: '2027' })
})

test('같은 연도를 다시 열면 409이고 아무것도 바뀌지 않는다', async () => {
  const { db } = setup()
  await api.openPlanningYear({ planning_year: 2027 })
  const before = JSON.stringify(db)

  await expect(api.openPlanningYear({ planning_year: 2027 })).rejects.toMatchObject({ status: 409, message: '이미 개설된 계획연도입니다.' })

  expect(JSON.stringify(db)).toBe(before)
})

test('일부만 있는 연도는 빠진 원장·회차·제출 대상만 채우고 마감된 달에는 제출 대상을 넣지 않는다', async () => {
  const { db } = setup()
  db.cycles = db.cycles.map((c) => ({ ...c, collection_cycle_status: 'CLOSED' as const }))

  const result = await api.openPlanningYear({ planning_year: 2026 })

  // 2026 원장 4개·11월 회차는 이미 있다. 11월은 마감이라 나머지 11개 달 × 원장 4개만 대상이 된다.
  expect(result).toEqual({ planning_year: 2026, ledgers_created: 0, cycles_created: 11, cycle_targets_created: 44 })
})

test('비활성 조직과 COMPANY 조직은 원장을 만들지 않는다', async () => {
  const { db } = setup()
  db.orgs = db.orgs.map((o) => (o.organization_id === 'org-b' ? { ...o, organization_active: false } : o.organization_id === 'org-c' ? { ...o, organization_kind: 'COMPANY' } : o))

  const result = await api.openPlanningYear({ planning_year: 2027 })

  expect(result.ledgers_created).toBe(2)
  expect(result.cycle_targets_created).toBe(24)
})

test('경영기획이 아니면 403, 연도가 없거나 2000~2100 밖이면 400이다', async () => {
  setup('u-a1')
  await expect(api.openPlanningYear({ planning_year: 2027 })).rejects.toMatchObject({ status: 403 })
  localStorage.setItem(MOCK_USER_KEY, 'u-p1')
  for (const planning_year of [1999, 2101, 2027.5]) {
    await expect(api.openPlanningYear({ planning_year })).rejects.toMatchObject({ status: 400, code: 'INVALID_REQUEST' })
  }
  await expect(api.openPlanningYear({} as { planning_year: number })).rejects.toMatchObject({ status: 400 })
})
