import { fireEvent, screen, within } from '@testing-library/react'
import { expect, test } from 'vitest'
import { installMockServer } from '../api/mock/server'
import { renderApp } from '../test/app'

const save = (name = '수신자 저장') => screen.getByRole<HTMLButtonElement>('button', { name })

test('담당자가 있는 조직의 수신을 모두 끄면 쉬운 안내와 함께 저장을 막는다(QA #11)', async () => {
  renderApp('/settings?view=recipients')
  const table = within(await screen.findByRole('table', { name: '조직별 Ping 수신자' }))

  fireEvent.click(table.getByRole('checkbox', { name: /담당자B1 Ping 수신/ }))
  fireEvent.click(table.getByRole('checkbox', { name: /담당자B2 Ping 수신/ }))

  const alert = screen.getByRole('alert')
  expect(alert.textContent).toBe('수신자 없음으로 표시된 조직 1곳은 아무도 소명 요청 알림(Ping)을 받지 못합니다. 조직마다 한 명 이상 체크해야 저장할 수 있습니다.')
  expect(screen.queryByText(/수동 Ping/)).toBeNull()
  expect(save().disabled).toBe(true)

  fireEvent.click(table.getByRole('checkbox', { name: /담당자B1 Ping 수신/ }))
  expect(screen.queryByRole('alert')).toBeNull()
  expect(save().disabled).toBe(false)
})

test('리마인드 탭에서도 수신자 없는 조직이 있으면 저장을 막고 이유를 보인다', async () => {
  const server = installMockServer()
  server.db.memberships = server.db.memberships.map((m) => m.organization_id === 'org-b' ? { ...m, organization_member_receive_ping: false } : m)
  renderApp('/settings', 'u-p1', server)

  fireEvent.change(await screen.findByLabelText('정산 마감 며칠 전 리마인드(일)'), { target: { value: '2' } })
  expect(screen.getByRole('alert').textContent).toContain('조직별 수신자 탭에서')
  expect(save('리마인드 저장').disabled).toBe(true)
})

test('담당자가 없는 조직은 저장을 막지 않고 사용자 관리에서 지정하라고 안내한다', async () => {
  const server = installMockServer()
  server.db.memberships = server.db.memberships.filter((m) => m.organization_id !== 'org-d')
  renderApp('/settings?view=recipients', 'u-p1', server)
  const table = within(await screen.findByRole('table', { name: '조직별 Ping 수신자' }))

  expect(screen.getByText('담당자가 지정되지 않은 조직 1곳은 알림을 받을 사람이 없습니다. 사용자 관리에서 책임 정을 지정하세요.')).toBeTruthy()
  fireEvent.click(table.getByRole('checkbox', { name: /담당자B2 Ping 수신/ }))
  expect(screen.queryByText(/한 명 이상 체크해야/)).toBeNull()
  expect(save().disabled).toBe(false)
})
