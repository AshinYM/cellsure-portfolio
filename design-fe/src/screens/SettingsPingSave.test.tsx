import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { expect, test } from 'vitest'
import { renderApp } from '../test/app'

const reminderAfter = () => screen.getByLabelText('Ping 이후(일)')

test('리마인드 입력 안내 모달은 일수 입력과 적용 시점을 설명한다', async () => {
  renderApp('/settings')
  const help = await screen.findByRole('button', { name: '리마인드 일정 입력 안내' })
  expect(screen.queryByText(/저장 후 1시간 안에/)).toBeNull()
  fireEvent.click(help)
  const dialog = within(screen.getByRole('dialog', { name: '리마인드 일정 입력 안내' }))
  expect(dialog.getByText(/칸을 비우면/)).toBeTruthy()
  expect(dialog.getByText(/저장 후 1시간 안에 열린 회차에 적용/)).toBeTruthy()
})

test('수신자 탭은 바꾼 체크만 저장하고 리마인드 탭에서 고친 일수는 섞지 않는다(QA #12)', async () => {
  const server = renderApp('/settings')
  const rulesBefore = server.db.policies.at(-1)?.gap_policy_ping_rules

  fireEvent.change(await screen.findByLabelText('Ping 이후(일)'), { target: { value: '3' } })
  expect(screen.getByText('리마인드 변경')).toBeTruthy()
  fireEvent.click(screen.getByRole('link', { name: '조직별 수신자' }))
  fireEvent.click(await screen.findByRole('checkbox', { name: /담당자B2 Ping 수신/ }))
  expect(screen.getByText('변경한 조직 1곳')).toBeTruthy()
  expect(screen.queryByText(/리마인드 변경/)).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: '수신자 저장' }))

  expect(await screen.findByText('수신자를 저장했습니다.')).toBeTruthy()
  expect(server.db.memberships.find((m) => m.app_user_id === 'u-b2')?.organization_member_receive_ping).toBe(false)
  expect(server.db.policies.at(-1)?.gap_policy_ping_rules).toEqual(rulesBefore)
})

test('리마인드 탭은 일수만 저장하고 수신자 탭에서 바꾼 체크는 섞지 않는다(QA #12)', async () => {
  const server = renderApp('/settings?view=recipients')

  fireEvent.click(await screen.findByRole('checkbox', { name: /담당자B2 Ping 수신/ }))
  fireEvent.click(screen.getByRole('link', { name: '갭 기준·리마인드' }))
  fireEvent.change(reminderAfter(), { target: { value: '3' } })
  expect(screen.queryByText(/변경한 조직/)).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: '리마인드 저장' }))

  expect(await screen.findByText('리마인드를 저장했습니다.')).toBeTruthy()
  expect(server.db.policies.at(-1)?.gap_policy_ping_rules).toMatchObject({ remind_after_days: 3 })
  expect(server.db.memberships.find((m) => m.app_user_id === 'u-b2')?.organization_member_receive_ping).toBe(true)
  await waitFor(() => {
    const schedule = within(screen.getByRole('table', { name: '현재 리마인드 일정' }))
    expect(schedule.getByRole('cell', { name: '3일' })).toBeTruthy()
  })
})

test('수신자 탭은 리마인드 칸 입력 오류와 상관없이 저장할 수 있다', async () => {
  renderApp('/settings')

  fireEvent.change(await screen.findByLabelText('Ping 이후(일)'), { target: { value: '99' } })
  fireEvent.click(screen.getByRole('link', { name: '조직별 수신자' }))
  fireEvent.click(await screen.findByRole('checkbox', { name: /담당자B2 Ping 수신/ }))

  expect(screen.queryByText('갭 기준·리마인드 탭에서 리마인드 일수를 확인하세요.')).toBeNull()
  expect(screen.getByRole<HTMLButtonElement>('button', { name: '수신자 저장' }).disabled).toBe(false)
})
