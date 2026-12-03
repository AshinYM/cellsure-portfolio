import { fireEvent, screen, within } from '@testing-library/react'
import { expect, test } from 'vitest'
import { installMockServer } from '../api/mock/server'
import { renderApp } from '../test/app'

const event = (id: string, action: string, targetType: string, targetKey: string, occurredAt: string) => ({
  audit_event_id: id,
  app_user_id: 'u-p1',
  audit_event_action: action,
  audit_event_target_type: targetType,
  audit_event_target_key: targetKey,
  audit_event_redacted_detail: null,
  audit_event_occurred_at: occurredAt,
})

test('변경 이력은 담당자 배정·갭 기준·Ping 기록을 종류와 함께 한 표에 보이고 종류로 좁힌다(QA #9, UI-15 D)', async () => {
  const server = installMockServer()
  const cycle = server.db.cycles[0]
  server.db.auditEvents = [
    event('a', 'USER_ASSIGNMENT_UPDATED', 'APP_USER', 'u-b1', '2026-09-01T01:00:00Z'),
    event('g', 'GAP_POLICY_REVISED', 'GAP_POLICY', '7', '2026-09-02T01:00:00Z'),
    event('p', 'PING_SETTINGS_UPDATED', 'COLLECTION_CYCLE', cycle.collection_cycle_id, '2026-09-03T01:00:00Z'),
    event('x', 'PLANNING_YEAR_OPENED', 'PLANNING_YEAR', '2027', '2026-09-04T01:00:00Z'),
  ]
  renderApp('/settings?view=history', 'u-p1', server)

  const navigation = await screen.findByRole('navigation', { name: '설정' })
  expect(within(navigation).getByRole('link', { name: '변경 이력' })).toBeTruthy()
  const table = within(await screen.findByRole('table', { name: '변경 이력' }))
  const rows = table.getAllByRole('row').slice(1).map((row) => row.textContent)
  expect(rows).toHaveLength(3)
  expect(rows[0]).toContain('Ping·리마인드')
  expect(rows[0]).toContain(`${Number(cycle.collection_cycle_collection_month.slice(5, 7))}월 회차`)
  expect(rows[1]).toContain('갭 기준')
  expect(rows[1]).toContain('다음 회차부터')
  expect(rows[2]).toContain('담당자 배정')
  expect(rows[2]).toContain('담당자B1')

  const kinds = screen.getByRole('group', { name: '종류 필터' })
  fireEvent.click(within(kinds).getByRole('button', { name: /갭 기준/ }))
  expect(table.getAllByRole('row')).toHaveLength(2)
  expect(table.getAllByRole('row')[1].textContent).toContain('갭 기준')
})

test('갭 기준을 저장하면 변경 이력에 갭 기준 기록이 남는다', async () => {
  const server = renderApp('/settings')
  fireEvent.change(await screen.findByLabelText('다음 회차부터 — 증감률(%)'), { target: { value: '7' } })
  fireEvent.click(screen.getByRole('button', { name: '갭 기준 저장' }))
  await screen.findByText(/저장했습니다/)

  expect(server.db.auditEvents[0]).toMatchObject({ audit_event_action: 'GAP_POLICY_REVISED', audit_event_target_type: 'GAP_POLICY' })
})

test('변경 이력이 없으면 빈 안내를 보인다', async () => {
  const server = installMockServer()
  server.db.auditEvents = []
  renderApp('/settings?view=history', 'u-p1', server)

  expect(await screen.findByText('아직 변경 이력이 없습니다.')).toBeTruthy()
})
