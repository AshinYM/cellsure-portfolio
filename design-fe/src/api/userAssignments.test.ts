import { expect, test, vi } from 'vitest'
import { api } from './endpoints'
import { installMockServer } from './mock/server'
import { MOCK_USER_KEY } from './mock/shared'

const input = { app_user_id: 'u-a2', app_user_row_version: 1, current_primary_app_user_id: 'u-a1', current_primary_organization_member_row_version: 1, current_primary_after: 'BACKUP' } as const

test('교체 API는 합의 경로와 필드를 보내고 두 사람의 갱신된 배정을 반환한다', async () => {
  installMockServer()
  localStorage.setItem(MOCK_USER_KEY, 'u-p1')
  const fetch = vi.spyOn(globalThis, 'fetch')
  try {
    const result = await api.replacePrimary('org-a', input)
    expect(fetch).toHaveBeenCalledWith('/api/v1/organizations/org-a/primary', expect.objectContaining({ method: 'PUT', body: JSON.stringify(input) }))
    expect(result.primary.user.app_user_row_version).toBe(2)
    expect(result.previous_primary?.user.app_user_row_version).toBe(2)
    expect(result.primary.memberships[0]).toMatchObject({ organization_member_responsibility: 'PRIMARY', organization_member_row_version: 2 })
    expect(result.previous_primary?.memberships[0]).toMatchObject({ organization_member_responsibility: 'BACKUP', organization_member_row_version: 2 })
  } finally { fetch.mockRestore() }
})

test.each([null, {}, { primary: {}, previous_primary: null }])('잘못된 교체 응답을 성공으로 표시하지 않는다 (%j)', async (data) => {
  const fetch = vi.spyOn(globalThis, 'fetch').mockResolvedValue(Response.json({ data }))
  try { await expect(api.replacePrimary('org-a', input)).rejects.toMatchObject({ code: 'BAD_RESPONSE' }) }
  finally { fetch.mockRestore() }
})

test('다른 조직의 정을 가져오려는 요청이 실패하면 기존 두 배정을 보존한다', async () => {
  const server = installMockServer()
  localStorage.setItem(MOCK_USER_KEY, 'u-p1')
  const before = structuredClone(server.db.memberships)
  await expect(api.replacePrimary('org-a', { ...input, app_user_id: 'u-b1' })).rejects.toMatchObject({ status: 409 })
  expect(server.db.memberships).toEqual(before)
})
