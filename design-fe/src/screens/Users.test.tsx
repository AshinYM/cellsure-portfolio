import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import { api } from '../api/endpoints'
import { renderApp } from '../test/app'

const openDialog = async (name: string) => {
  fireEvent.click(await screen.findByRole('button', { name }))
  return screen.findByRole('dialog', { name: `${name} 권한 지정` })
}

test('이름을 누르면 대상 사용자와 역할 선택이 같은 권한 상자에 보인다', async () => {
  renderApp('/users')

  const dialog = await openDialog('신규 사용자1')

  expect(within(dialog).getByRole('radio', { name: '경영기획' })).toBeTruthy()
  expect(within(dialog).getByRole('radio', { name: '조직 담당자' })).toBeTruthy()
  expect(within(dialog).getByRole('heading', { name: '신규 사용자1 권한 지정' })).toBeTruthy()
})

test('역할을 고르기 전에는 저장할 수 없다', async () => {
  renderApp('/users')
  const dialog = await openDialog('신규 사용자1')

  expect((within(dialog).getByRole('button', { name: '저장' }) as HTMLButtonElement).disabled).toBe(true)
  fireEvent.click(within(dialog).getByRole('radio', { name: '조직 담당자' }))
  expect((within(dialog).getByRole('button', { name: '저장' }) as HTMLButtonElement).disabled).toBe(false)
})

test('경영기획은 표시용 정·부를 고르고 역할만 저장한다', async () => {
  const server = renderApp('/users')
  const assign = vi.spyOn(api, 'assignUser')
  const dialog = await openDialog('신규 사용자1')

  fireEvent.click(within(dialog).getByRole('radio', { name: '경영기획' }))
  fireEvent.click(within(within(dialog).getByRole('radiogroup', { name: '경영기획 책임 구분' })).getByRole('radio', { name: '부' }))

  expect(within(within(dialog).getByRole('radiogroup', { name: '경영기획 책임 구분' })).getByRole<HTMLInputElement>('radio', { name: '부' }).checked).toBe(true)
  expect(within(dialog).getByText('경영기획 정·부는 표시용이며 저장되지 않습니다(동결 뒤 저장 지원)')).toBeTruthy()
  fireEvent.click(within(dialog).getByRole('button', { name: '저장' }))

  expect(await screen.findByText('신규 사용자1의 역할과 담당 조직을 저장했습니다.')).toBeTruthy()
  expect(await screen.findByText('경영기획 책임 부은 표시용이라 저장하지 않았습니다.')).toBeTruthy()
  expect(assign).toHaveBeenCalledWith('u-n1', { app_user_role: 'PLANNER', app_user_row_version: 1, memberships: [] })
  expect(server.db.users.find((u) => u.app_user_id === 'u-n1')?.app_user_role).toBe('PLANNER')
  expect(server.db.memberships.some((m) => m.app_user_id === 'u-n1')).toBe(false)
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  assign.mockRestore()
})

test('조직 담당자는 같은 상자에서 조직과 조직별 정·부를 골라 저장한다', async () => {
  const server = renderApp('/users')
  const dialog = await openDialog('신규 사용자1')

  fireEvent.click(within(dialog).getByRole('radio', { name: '조직 담당자' }))

  fireEvent.click(within(dialog).getByRole('checkbox', { name: 'ORG-D' }))
  fireEvent.click(within(dialog).getByRole('checkbox', { name: 'ORG-C' }))

  const orgD = within(dialog).getByRole('radiogroup', { name: 'ORG-D 책임 구분' })
  expect((within(orgD).getByRole('radio', { name: '정' }) as HTMLInputElement).checked).toBe(true)
  fireEvent.click(within(orgD).getByRole('radio', { name: '부' }))

  expect(within(dialog).getByText('ORG-D')).toBeTruthy()
  expect(within(dialog).getByText('ORG-C')).toBeTruthy()
  fireEvent.click(within(dialog).getByRole('button', { name: '저장' }))

  expect(await screen.findByText('신규 사용자1의 역할과 담당 조직을 저장했습니다.')).toBeTruthy()
  const saved = server.db.memberships.filter((m) => m.app_user_id === 'u-n1')
  expect(saved.find((m) => m.organization_id === 'org-d')).toMatchObject({ organization_member_responsibility: 'BACKUP', organization_member_active: true })
  expect(saved.find((m) => m.organization_id === 'org-c')).toMatchObject({ organization_member_responsibility: 'PRIMARY' })
  expect(server.db.users.find((u) => u.app_user_id === 'u-n1')?.app_user_role).toBe('ORG_MEMBER')
})

test('다른 역할을 눌렀다가 되돌려도 고른 조직이 남는다', async () => {
  renderApp('/users')
  const dialog = await openDialog('신규 사용자1')
  fireEvent.click(within(dialog).getByRole('radio', { name: '조직 담당자' }))
  fireEvent.click(within(dialog).getByRole('checkbox', { name: 'ORG-D' }))

  fireEvent.click(within(dialog).getByRole('radio', { name: '경영기획' }))
  fireEvent.click(within(dialog).getByRole('radio', { name: '조직 담당자' }))

  expect((within(dialog).getByRole('checkbox', { name: 'ORG-D' }) as HTMLInputElement).checked).toBe(true)
})

test('이미 담당 중인 조직의 선택을 풀면 해제로 보내고 저장한다', async () => {
  const server = renderApp('/users')
  const dialog = await openDialog('담당자A2')

  fireEvent.click(within(dialog).getByRole('checkbox', { name: 'ORG-A' }))
  fireEvent.click(within(dialog).getByRole('button', { name: '저장' }))

  expect(await screen.findByText('담당자A2의 역할과 담당 조직을 저장했습니다.')).toBeTruthy()
  expect(server.db.memberships.find((m) => m.app_user_id === 'u-a2')?.organization_member_active).toBe(false)
})

test('새 책임 정을 먼저 지정한 뒤 기존 담당자의 경영기획 전환과 조직 해제를 함께 저장한다', async () => {
  const server = renderApp('/users')
  const replacement = await openDialog('신규 사용자1')
  fireEvent.click(within(replacement).getByRole('radio', { name: '조직 담당자' }))
  fireEvent.click(within(replacement).getByRole('checkbox', { name: 'ORG-A' }))
  fireEvent.click(within(replacement).getByRole('button', { name: '저장' }))
  expect(await screen.findByText('신규 사용자1의 역할과 담당 조직을 저장했습니다.')).toBeTruthy()

  const dialog = await openDialog('담당자A1')
  fireEvent.click(within(dialog).getByRole('radio', { name: '경영기획' }))
  const organization = within(dialog).getByRole<HTMLInputElement>('checkbox', { name: 'ORG-A' })
  expect(organization.checked).toBe(true)
  fireEvent.click(organization)
  expect(organization.checked).toBe(false)
  fireEvent.click(within(dialog).getByRole('button', { name: '저장' }))

  expect(await screen.findByText('담당자A1의 역할과 담당 조직을 저장했습니다.')).toBeTruthy()
  expect(server.db.users.find((u) => u.app_user_id === 'u-a1')?.app_user_role).toBe('PLANNER')
  const activePrimaries = server.db.memberships.filter((m) => m.organization_id === 'org-a' && m.organization_member_active && m.organization_member_responsibility === 'PRIMARY')
  expect(activePrimaries.map((m) => m.app_user_id)).toEqual(['u-n1'])
  expect(server.db.memberships.find((m) => m.app_user_id === 'u-a1')).toMatchObject({ organization_member_active: false, organization_member_row_version: 2 })
  await waitFor(() => expect(within(screen.getByRole('row', { name: /^담당자A1 / })).queryByText('ORG-A (책임 정)')).toBeNull())
})

test('기존 경영기획 사용자도 담당 조직 하나를 해제하고 다른 조직은 유지할 수 있다', async () => {
  const server = renderApp('/users')
  const membership = server.db.memberships.find((m) => m.app_user_id === 'u-a1')!
  server.db.memberships.push(
    { ...membership, organization_member_id: 'planner-a', app_user_id: 'u-p2' },
    { ...membership, organization_member_id: 'planner-b', app_user_id: 'u-p2', organization_id: 'org-b' },
    { ...membership, organization_member_id: 'planner-c', app_user_id: 'u-p2', organization_id: 'org-c', organization_member_active: false },
  )
  const dialog = await openDialog('경영기획 담당자2')
  fireEvent.click(within(dialog).getByRole('checkbox', { name: 'ORG-A' }))
  expect(within(dialog).getByRole<HTMLInputElement>('checkbox', { name: 'ORG-B' }).checked).toBe(true)
  expect(within(dialog).queryByRole('checkbox', { name: 'ORG-C' })).toBeNull()
  expect(within(dialog).getByText('ORG-B')).toBeTruthy()
  expect(within(dialog).queryByText('ORG-C')).toBeNull()
  fireEvent.click(within(dialog).getByRole('button', { name: '저장' }))

  expect(await screen.findByText('경영기획 담당자2의 역할과 담당 조직을 저장했습니다.')).toBeTruthy()
  expect(server.db.memberships.find((m) => m.organization_member_id === 'planner-a')?.organization_member_active).toBe(false)
  expect(server.db.memberships.find((m) => m.organization_member_id === 'planner-b')).toMatchObject({ organization_member_active: true, organization_member_row_version: 1 })
})

test('조직 담당자로 임시 선택한 신규 조직은 경영기획 역할 저장에 포함하지 않는다', async () => {
  const server = renderApp('/users')
  const dialog = await openDialog('신규 사용자1')
  fireEvent.click(within(dialog).getByRole('radio', { name: '조직 담당자' }))
  fireEvent.click(within(dialog).getByRole('checkbox', { name: 'ORG-A' }))
  fireEvent.click(within(dialog).getByRole('radio', { name: '경영기획' }))
  fireEvent.click(within(dialog).getByRole('button', { name: '저장' }))

  expect(await screen.findByText('신규 사용자1의 역할과 담당 조직을 저장했습니다.')).toBeTruthy()
  expect(server.db.memberships.some((m) => m.app_user_id === 'u-n1')).toBe(false)
})

test('취소 단추를 누르면 저장하지 않고 닫힌다', async () => {
  const server = renderApp('/users')
  const dialog = await openDialog('신규 사용자1')
  fireEvent.click(within(dialog).getByRole('radio', { name: '경영기획' }))

  fireEvent.click(within(dialog).getByRole('button', { name: '취소' }))

  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  expect(server.db.users.find((u) => u.app_user_id === 'u-n1')?.app_user_role).toBe('UNASSIGNED')
})

test('Esc로 닫으면 저장하지 않고 닫힌다', async () => {
  const assign = vi.spyOn(api, 'assignUser')
  renderApp('/users')
  const dialog = await openDialog('신규 사용자1')

  fireEvent(dialog, new Event('cancel', { cancelable: true }))

  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  expect(assign).not.toHaveBeenCalled()
  assign.mockRestore()
})

test('조직의 마지막 정을 해제하면 서버 안내가 보이고 상자를 유지한다', async () => {
  renderApp('/users')
  const dialog = await openDialog('담당자A1')

  fireEvent.click(within(dialog).getByRole('checkbox', { name: 'ORG-A' }))
  fireEvent.click(within(dialog).getByRole('button', { name: '저장' }))

  expect((await within(dialog).findByRole('alert')).textContent).toMatch(/책임 정/)
  expect(screen.getByRole('dialog', { name: '담당자A1 권한 지정' })).toBeTruthy()
})

test('경영기획은 정은 조직마다 꼭 있어야 한다는 안내를 담당 조직 선택 아래에서 본다', async () => {
  renderApp('/users')
  const dialog = await openDialog('담당자A2')


  expect(within(dialog).getByText(/정은 조직마다 꼭 한 명 이상 있어야 합니다/)).toBeTruthy()
})
