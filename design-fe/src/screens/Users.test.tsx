import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import { api } from '../api/endpoints'
import { installMockServer } from '../api/mock/server'
import { renderApp } from '../test/app'

const openDialog = async (name: string) => {
  fireEvent.click(await screen.findByRole('button', { name }))
  return screen.findByRole('dialog', { name: `${name} 권한 지정` })
}

const radio = (dialog: HTMLElement, name: string) => within(dialog).getByRole<HTMLInputElement>('radio', { name })
const chooseOrganization = (dialog: HTMLElement, name: string) => fireEvent.click(radio(dialog, name))
const saveButton = (dialog: HTMLElement) => within(dialog).getByRole<HTMLButtonElement>('button', { name: '저장' })

test('이름을 누르면 대상 사용자와 역할 선택이 같은 권한 상자에 보인다', async () => {
  renderApp('/users')

  const dialog = await openDialog('신규 사용자1')

  expect(within(dialog).getByRole('radio', { name: '경영기획' })).toBeTruthy()
  expect(within(dialog).getByRole('radio', { name: '조직 담당자' })).toBeTruthy()
  expect(within(dialog).getByRole('heading', { name: '신규 사용자1 권한 지정' })).toBeTruthy()
  expect(screen.queryByRole('columnheader', { name: '활성' })).toBeNull()
})

test('역할을 고르기 전에는 저장할 수 없다', async () => {
  renderApp('/users')
  const dialog = await openDialog('신규 사용자1')

  expect((within(dialog).getByRole('button', { name: '저장' }) as HTMLButtonElement).disabled).toBe(true)
  fireEvent.click(within(dialog).getByRole('radio', { name: '조직 담당자' }))
  expect((within(dialog).getByRole('button', { name: '저장' }) as HTMLButtonElement).disabled).toBe(false)
})

test('경영기획은 정·부 구분 없이 역할을 저장한다', async () => {
  const server = renderApp('/users')
  const assign = vi.spyOn(api, 'assignUser')
  const dialog = await openDialog('신규 사용자1')

  fireEvent.click(within(dialog).getByRole('radio', { name: '경영기획' }))
  expect(within(dialog).queryByRole('radiogroup', { name: /책임 구분/ })).toBeNull()
  fireEvent.click(within(dialog).getByRole('button', { name: '저장' }))

  expect(await screen.findByText('신규 사용자1의 역할과 담당 조직을 저장했습니다.')).toBeTruthy()
  expect(assign).toHaveBeenCalledWith('u-n1', { app_user_role: 'PLANNER', app_user_row_version: 1, memberships: [] })
  expect(server.db.users.find((u) => u.app_user_id === 'u-n1')?.app_user_role).toBe('PLANNER')
  expect(server.db.memberships.some((m) => m.app_user_id === 'u-n1')).toBe(false)
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  assign.mockRestore()
})

test('조직 담당자는 다른 조직을 고르면 이전 선택이 풀리고 한 조직만 저장된다', async () => {
  const server = installMockServer()
  server.db.memberships = server.db.memberships.filter((m) => !['u-d2', 'u-c2'].includes(m.app_user_id))
  renderApp('/users', 'u-p1', server)
  const dialog = await openDialog('신규 사용자1')

  fireEvent.click(radio(dialog, '조직 담당자'))
  chooseOrganization(dialog, 'ORG-D')
  fireEvent.click(radio(dialog, '부'))
  chooseOrganization(dialog, 'ORG-C')
  expect(radio(dialog, 'ORG-D').checked).toBe(false)
  expect(radio(dialog, 'ORG-C').checked).toBe(true)
  expect(saveButton(dialog).disabled).toBe(true)
  fireEvent.click(radio(dialog, '부'))
  fireEvent.click(saveButton(dialog))

  expect(await screen.findByText('신규 사용자1의 역할과 담당 조직을 저장했습니다.')).toBeTruthy()
  const saved = server.db.memberships.filter((m) => m.app_user_id === 'u-n1')
  expect(saved).toEqual([expect.objectContaining({ organization_id: 'org-c', organization_member_responsibility: 'BACKUP', organization_member_active: true })])
  expect(server.db.users.find((u) => u.app_user_id === 'u-n1')?.app_user_role).toBe('ORG_MEMBER')
})

test('검색 결과에서 제외된 담당자도 같은 사업부의 책임 정·부 자리를 점유한다', async () => {
  renderApp('/users')
  fireEvent.change(await screen.findByRole('searchbox', { name: '사용자 검색' }), { target: { value: '신규 사용자1' } })
  const dialog = await openDialog('신규 사용자1')

  fireEvent.click(radio(dialog, '조직 담당자'))
  chooseOrganization(dialog, 'ORG-A')

  expect(radio(dialog, '정').disabled).toBe(true)
  expect(radio(dialog, '부').disabled).toBe(true)
  expect(within(dialog).getByText('담당자A1 지정됨')).toBeTruthy()
  expect(within(dialog).getByText('담당자A2 지정됨')).toBeTruthy()
  expect(saveButton(dialog).disabled).toBe(true)
})

test('열어 둔 모달에서 저장 직전 다른 사용자가 먼저 지정한 자리를 다시 확인한다', async () => {
  const server = installMockServer()
  const original = server.db.memberships.find((m) => m.app_user_id === 'u-a2')!
  server.db.memberships = server.db.memberships.filter((m) => m !== original)
  renderApp('/users', 'u-p1', server)
  const dialog = await openDialog('신규 사용자1')
  fireEvent.click(radio(dialog, '조직 담당자'))
  chooseOrganization(dialog, 'ORG-A')
  fireEvent.click(radio(dialog, '부'))

  server.db.memberships.push(original)
  fireEvent.click(saveButton(dialog))

  expect((await within(dialog).findByRole('alert')).textContent).toContain('담당자A2')
  expect(radio(dialog, '부').disabled).toBe(true)
  expect(server.db.memberships.some((m) => m.app_user_id === 'u-n1')).toBe(false)
})

test('다른 역할을 눌렀다가 되돌려도 고른 조직이 남는다', async () => {
  renderApp('/users')
  const dialog = await openDialog('신규 사용자1')
  fireEvent.click(within(dialog).getByRole('radio', { name: '조직 담당자' }))
  chooseOrganization(dialog, 'ORG-D')

  fireEvent.click(within(dialog).getByRole('radio', { name: '경영기획' }))
  fireEvent.click(within(dialog).getByRole('radio', { name: '조직 담당자' }))

  expect(radio(dialog, 'ORG-D').checked).toBe(true)
})

test('이미 담당 중인 조직의 선택을 풀면 해제로 보내고 저장한다', async () => {
  const server = renderApp('/users')
  const dialog = await openDialog('담당자A2')

  chooseOrganization(dialog, '미지정')
  fireEvent.click(within(dialog).getByRole('button', { name: '저장' }))

  expect(await screen.findByText('담당자A2의 역할과 담당 조직을 저장했습니다.')).toBeTruthy()
  expect(server.db.memberships.find((m) => m.app_user_id === 'u-a2')?.organization_member_active).toBe(false)
})

test('이미 여러 조직을 담당하는 사용자도 명시적으로 하나를 고른 뒤 나머지를 해제한다', async () => {
  const server = installMockServer()
  const original = server.db.memberships.find((m) => m.app_user_id === 'u-a2')!
  server.db.memberships = server.db.memberships.filter((m) => m.app_user_id !== 'u-b2')
  server.db.memberships.push({ ...original, organization_member_id: 'legacy-b', organization_id: 'org-b' })
  renderApp('/users', 'u-p1', server)
  const dialog = await openDialog('담당자A2')

  expect(saveButton(dialog).disabled).toBe(true)
  chooseOrganization(dialog, 'ORG-B')
  expect(radio(dialog, '부').checked).toBe(true)
  fireEvent.click(saveButton(dialog))

  expect(await screen.findByText('담당자A2의 역할과 담당 조직을 저장했습니다.')).toBeTruthy()
  expect(server.db.memberships.filter((m) => m.app_user_id === 'u-a2' && m.organization_member_active).map((m) => m.organization_id)).toEqual(['org-b'])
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
  expect(within(screen.getByRole('row', { name: /^경영기획 담당자2 / })).getByText('ORG-A, ORG-B')).toBeTruthy()
  expect(within(dialog).queryByRole('radiogroup', { name: /책임 구분/ })).toBeNull()
  expect(saveButton(dialog).disabled).toBe(true)
  chooseOrganization(dialog, 'ORG-B')
  expect(within(dialog).queryByRole('radio', { name: 'ORG-C' })).toBeNull()
  fireEvent.click(within(dialog).getByRole('button', { name: '저장' }))

  expect(await screen.findByText('경영기획 담당자2의 역할과 담당 조직을 저장했습니다.')).toBeTruthy()
  expect(server.db.memberships.find((m) => m.organization_member_id === 'planner-a')?.organization_member_active).toBe(false)
  expect(server.db.memberships.find((m) => m.organization_member_id === 'planner-b')).toMatchObject({ organization_member_active: true, organization_member_row_version: 1 })
})

test('조직 담당자로 임시 선택한 신규 조직은 경영기획 역할 저장에 포함하지 않는다', async () => {
  const server = renderApp('/users')
  const dialog = await openDialog('신규 사용자1')
  fireEvent.click(within(dialog).getByRole('radio', { name: '조직 담당자' }))
  chooseOrganization(dialog, 'ORG-A')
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

  chooseOrganization(dialog, '미지정')
  fireEvent.click(within(dialog).getByRole('button', { name: '저장' }))

  expect((await within(dialog).findByRole('alert')).textContent).toMatch(/책임 정/)
  expect(screen.getByRole('dialog', { name: '담당자A1 권한 지정' })).toBeTruthy()
})

test('조직 담당자 편집은 정·부 한 자리씩을 안내한다', async () => {
  renderApp('/users')
  const dialog = await openDialog('담당자A2')

  expect(within(dialog).getByText(/정·부는 각각 한 명까지/)).toBeTruthy()
})
