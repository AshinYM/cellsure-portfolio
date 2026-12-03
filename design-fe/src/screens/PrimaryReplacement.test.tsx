import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import { api } from '../api/endpoints'
import { ApiError } from '../api/client'
import { installMockServer } from '../api/mock/server'
import { renderApp } from '../test/app'

async function openReplacement(name = '담당자A2') {
  fireEvent.click(await screen.findByRole('button', { name }))
  const assignment = await screen.findByRole('dialog', { name: `${name} 권한 지정` })
  if (name === '신규 사용자1') {
    fireEvent.click(within(assignment).getByRole('radio', { name: '조직 담당자' }))
    fireEvent.click(within(assignment).getByRole('radio', { name: 'ORG-A' }))
  }
  fireEvent.click(within(assignment).getByRole('button', { name: '책임 정 교체' }))
  return screen.findByRole('dialog', { name: '책임 정 교체' })
}

test('기존 부를 정으로 올릴 때 담당 해제가 기본값이고 한 요청으로 저장한다', async () => {
  const server = renderApp('/users')
  const writes = vi.spyOn(api, 'replacePrimary')
  try {
    const dialog = await openReplacement()
    const release = await within(dialog).findByRole<HTMLInputElement>('radio', { name: '담당 해제' })
    expect(release.checked).toBe(true)
    expect(within(dialog).getByText('담당자A1')).toBeTruthy()
    expect(within(dialog).getByText('담당자A2')).toBeTruthy()
    fireEvent.click(within(dialog).getByRole('button', { name: '책임 정 교체 확정' }))

    expect(await screen.findByText('ORG-A의 책임 정을 담당자A2님으로 교체했습니다.')).toBeTruthy()
    expect(writes).toHaveBeenCalledExactlyOnceWith('org-a', {
      app_user_id: 'u-a2', app_user_row_version: 1,
      current_primary_app_user_id: 'u-a1', current_primary_organization_member_row_version: 1,
      current_primary_after: 'RELEASE',
    })
    expect(server.db.memberships.find((m) => m.app_user_id === 'u-a1')?.organization_member_active).toBe(false)
    expect(within(await screen.findByRole('row', { name: /^담당자A2 / })).getByText('ORG-A (책임 정)')).toBeTruthy()
  } finally { writes.mockRestore() }
})

test('기존 부와 정을 맞바꿀 수 있다', async () => {
  const server = renderApp('/users')
  const dialog = await openReplacement()
  const backup = await within(dialog).findByRole<HTMLInputElement>('radio', { name: '책임 부로 유지' })
  expect(backup.disabled).toBe(false)
  fireEvent.click(backup)
  fireEvent.click(within(dialog).getByRole('button', { name: '책임 정 교체 확정' }))

  expect(await screen.findByText('ORG-A의 책임 정을 담당자A2님으로 교체했습니다.')).toBeTruthy()
  expect(server.db.memberships.find((m) => m.app_user_id === 'u-a1')?.organization_member_responsibility).toBe('BACKUP')
  expect(server.db.memberships.find((m) => m.app_user_id === 'u-a2')?.organization_member_responsibility).toBe('PRIMARY')
})

test('부를 제삼자가 맡고 있으면 이름을 표시하고 부로 유지를 막는다', async () => {
  renderApp('/users')
  const dialog = await openReplacement('신규 사용자1')
  const backup = await within(dialog).findByRole<HTMLInputElement>('radio', { name: '책임 부로 유지' })
  expect(backup.disabled).toBe(true)
  expect(within(dialog).getByText(/담당자A2님이 책임 부/)).toBeTruthy()
})

test('기존 정이 여러 명이면 임의로 선택하지 않고 교체를 막는다', async () => {
  const server = installMockServer()
  const primary = server.db.memberships.find((m) => m.app_user_id === 'u-a1')!
  server.db.memberships.push({ ...primary, organization_member_id: 'legacy-duplicate', app_user_id: 'u-b1' })
  renderApp('/users', 'u-p1', server)
  fireEvent.click(await screen.findByRole('button', { name: '담당자A2' }))
  const dialog = await screen.findByRole('dialog', { name: '담당자A2 권한 지정' })
  expect(within(dialog).getByText(/책임 정이 여러 명/)).toBeTruthy()
  expect(within(dialog).queryByRole('button', { name: '책임 정 교체' })).toBeNull()
})

test('기존 정 본인 모달에서 후보를 선택해 정·부를 맞바꾼다', async () => {
  renderApp('/users')
  fireEvent.click(await screen.findByRole('button', { name: '담당자A1' }))
  const dialog = await screen.findByRole('dialog', { name: '담당자A1 권한 지정' })
  const handover = within(dialog).getByRole('region', { name: '책임 정 넘기기' })
  expect(handover.textContent).toContain('담당자A1님이 지금 ORG-A의 책임 정입니다.')
  const candidates = within(handover).getByRole<HTMLSelectElement>('combobox', { name: '새 책임 정' })
  expect(within(handover).getByRole<HTMLButtonElement>('button', { name: '넘기기' }).disabled).toBe(true)
  expect(within(candidates).queryByRole('option', { name: '담당자B1' })).toBeNull()
  expect(within(candidates).queryByRole('option', { name: '신규 사용자1' })).toBeNull()
  expect(within(candidates).getByRole('option', { name: '경영기획 담당자2' })).toBeTruthy()
  fireEvent.change(candidates, { target: { value: 'u-a2' } })
  fireEvent.click(within(handover).getByRole('button', { name: '넘기기' }))
  const replacement = await screen.findByRole('dialog', { name: '책임 정 교체' })
  fireEvent.click(await within(replacement).findByRole('radio', { name: '책임 부로 유지' }))
  fireEvent.click(within(replacement).getByRole('button', { name: '책임 정 교체 확정' }))
  expect(await screen.findByText('ORG-A의 책임 정을 담당자A2님으로 교체했습니다.')).toBeTruthy()
})

test('교체를 취소하면 저장하지 않고 이전 모달로 돌아간다', async () => {
  renderApp('/users')
  const writes = vi.spyOn(api, 'replacePrimary')
  try {
    const dialog = await openReplacement()
    await within(dialog).findByRole('radio', { name: '담당 해제' })
    fireEvent.click(within(dialog).getByRole('button', { name: '취소' }))
    expect(await screen.findByRole('dialog', { name: '담당자A2 권한 지정' })).toBeTruthy()
    expect(writes).not.toHaveBeenCalled()
  } finally { writes.mockRestore() }
})

test('교체 중 중복 클릭과 취소를 막는다', async () => {
  renderApp('/users')
  let release!: () => void
  const gate = new Promise<void>((resolve) => { release = resolve })
  const original = api.replacePrimary.bind(api)
  const writes = vi.spyOn(api, 'replacePrimary').mockImplementation(async (...args) => { await gate; return original(...args) })
  try {
    const dialog = await openReplacement()
    await within(dialog).findByRole('radio', { name: '담당 해제' })
    const button = within(dialog).getByRole<HTMLButtonElement>('button', { name: '책임 정 교체 확정' })
    fireEvent.click(button)
    fireEvent.click(button)
    expect(button.disabled).toBe(true)
    fireEvent.click(within(dialog).getByRole('button', { name: '취소' }))
    const cancel = new Event('cancel', { cancelable: true })
    fireEvent(dialog, cancel)
    expect(cancel.defaultPrevented).toBe(true)
    expect(screen.getByRole('dialog', { name: '책임 정 교체' })).toBeTruthy()
    expect(writes).toHaveBeenCalledTimes(1)
    release()
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  } finally { release(); writes.mockRestore() }
})

test('409가 나면 바뀐 기존 정과 버전을 다시 읽고 재확정하기 전에는 요청하지 않는다', async () => {
  const server = renderApp('/users')
  const dialog = await openReplacement()
  await within(dialog).findByRole('radio', { name: '담당 해제' })
  const writes = vi.spyOn(api, 'replacePrimary').mockImplementationOnce(async () => {
    server.db.memberships = server.db.memberships.map((m) => m.app_user_id === 'u-a1'
      ? { ...m, app_user_id: 'u-n1', organization_member_row_version: 4 } : m)
    server.db.users = server.db.users.map((u) => u.app_user_id === 'u-n1' ? { ...u, app_user_role: 'ORG_MEMBER' } : u)
    throw new ApiError('CONFLICT', '다른 담당자가 먼저 교체했습니다.', 409)
  })
  try {
    fireEvent.click(within(dialog).getByRole('button', { name: '책임 정 교체 확정' }))
    expect(await within(dialog).findByText('다른 담당자가 먼저 교체했습니다.')).toBeTruthy()
    const review = await within(dialog).findByRole<HTMLButtonElement>('button', { name: '변경 내용 확인' })
    await waitFor(() => expect(review.disabled).toBe(false))
    expect(within(dialog).getByText('신규 사용자1')).toBeTruthy()
    fireEvent.click(review)
    expect(writes).toHaveBeenCalledTimes(1)
    fireEvent.click(within(dialog).getByRole('button', { name: '책임 정 교체 확정' }))
    expect(await screen.findByText('ORG-A의 책임 정을 담당자A2님으로 교체했습니다.')).toBeTruthy()
    expect(writes).toHaveBeenLastCalledWith('org-a', expect.objectContaining({ current_primary_app_user_id: 'u-n1', current_primary_organization_member_row_version: 4 }))
  } finally { writes.mockRestore() }
})

test('통신 오류 뒤 이미 반영된 배정이면 조회 결과를 보여주고 다시 교체하지 않는다', async () => {
  renderApp('/users')
  const dialog = await openReplacement()
  await within(dialog).findByRole('radio', { name: '담당 해제' })
  const original = api.replacePrimary.bind(api)
  const writes = vi.spyOn(api, 'replacePrimary').mockImplementationOnce(async (...args) => {
    await original(...args)
    throw new ApiError('NETWORK', '서버 응답을 받지 못했습니다.', 0)
  })
  try {
    fireEvent.click(within(dialog).getByRole('button', { name: '책임 정 교체 확정' }))
    expect(await within(dialog).findByText('서버 응답을 받지 못했습니다.')).toBeTruthy()
    expect(await within(dialog).findByText('이미 이 조직의 책임 정입니다.')).toBeTruthy()
    expect(within(dialog).getByRole<HTMLButtonElement>('button', { name: '변경 내용 확인' }).disabled).toBe(true)
    expect(writes).toHaveBeenCalledTimes(1)
    fireEvent.click(within(dialog).getByRole('button', { name: '취소' }))
    await screen.findByRole('dialog', { name: '담당자A2 권한 지정' })
    await waitFor(() => expect(within(screen.getByRole('dialog', { name: '담당자A2 권한 지정' })).getByRole<HTMLButtonElement>('button', { name: '넘기기' }).disabled).toBe(true))
  } finally { writes.mockRestore() }
})

test('교체 화면 진입 시 조회한 최신 버전을 저장 요청에 쓴다', async () => {
  const server = renderApp('/users')
  fireEvent.click(await screen.findByRole('button', { name: '담당자A2' }))
  const assignment = await screen.findByRole('dialog', { name: '담당자A2 권한 지정' })
  server.db.users = server.db.users.map((u) => u.app_user_id === 'u-a2' ? { ...u, app_user_row_version: 8 } : u)
  const writes = vi.spyOn(api, 'replacePrimary')
  try {
    fireEvent.click(within(assignment).getByRole('button', { name: '책임 정 교체' }))
    const dialog = await screen.findByRole('dialog', { name: '책임 정 교체' })
    await within(dialog).findByRole('radio', { name: '담당 해제' })
    fireEvent.click(within(dialog).getByRole('button', { name: '책임 정 교체 확정' }))
    expect(await screen.findByText('ORG-A의 책임 정을 담당자A2님으로 교체했습니다.')).toBeTruthy()
    expect(writes).toHaveBeenCalledWith('org-a', expect.objectContaining({ app_user_row_version: 8 }))
  } finally { writes.mockRestore() }
})

test('경영기획을 새 정으로 지정하면 역할 전환과 서버 최소 인원 거부를 안내한다', async () => {
  renderApp('/users')
  fireEvent.click(await screen.findByRole('button', { name: '경영기획 담당자2' }))
  const assignment = await screen.findByRole('dialog', { name: '경영기획 담당자2 권한 지정' })
  fireEvent.click(within(assignment).getByRole('radio', { name: '조직 담당자' }))
  fireEvent.click(within(assignment).getByRole('radio', { name: 'ORG-A' }))
  fireEvent.click(within(assignment).getByRole('button', { name: '책임 정 교체' }))
  const dialog = await screen.findByRole('dialog', { name: '책임 정 교체' })
  expect(await within(dialog).findByText(/경영기획에서 조직 담당자로 변경/)).toBeTruthy()
  fireEvent.click(within(dialog).getByRole('button', { name: '책임 정 교체 확정' }))
  expect(await within(dialog).findByText('활성 경영기획은 최소 2명이어야 합니다.')).toBeTruthy()
})

test('최신 조회 실패 시 확정을 막고 다시 조회할 수 있다', async () => {
  renderApp('/users')
  fireEvent.click(await screen.findByRole('button', { name: '담당자A2' }))
  const assignment = await screen.findByRole('dialog', { name: '담당자A2 권한 지정' })
  const read = vi.spyOn(api, 'users').mockRejectedValueOnce(new ApiError('NETWORK', '사용자를 읽지 못했습니다.', 0))
  try {
    fireEvent.click(within(assignment).getByRole('button', { name: '책임 정 교체' }))
    const dialog = await screen.findByRole('dialog', { name: '책임 정 교체' })
    expect(await within(dialog).findByText('사용자를 읽지 못했습니다.')).toBeTruthy()
    expect(within(dialog).getByRole<HTMLButtonElement>('button', { name: '책임 정 교체 확정' }).disabled).toBe(true)
    fireEvent.click(within(dialog).getByRole('button', { name: '다시 조회' }))
    await within(dialog).findByRole('radio', { name: '담당 해제' })
    expect(within(dialog).getByRole<HTMLButtonElement>('button', { name: '책임 정 교체 확정' }).disabled).toBe(false)
  } finally { read.mockRestore() }
})

test('책임 정이 아닌 담당자 모달은 지금 책임 정을 알려 주는 맡기기 묶음에서 교체를 시작한다', async () => {
  renderApp('/users')
  fireEvent.click(await screen.findByRole('button', { name: '담당자A2' }))
  const dialog = await screen.findByRole('dialog', { name: '담당자A2 권한 지정' })
  const takeover = within(dialog).getByRole('region', { name: '책임 정 맡기기' })
  expect(takeover.textContent).toContain('지금 ORG-A의 책임 정은 담당자A1님입니다.')
  expect(within(takeover).getByRole('button', { name: '책임 정 교체' })).toBeTruthy()
})
