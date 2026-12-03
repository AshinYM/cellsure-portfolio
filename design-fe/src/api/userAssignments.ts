import { ApiError, request } from './client'
import type { Identity } from './schema'

// PM·FE 합의 교체 계약. OpenAPI 반영과 API 번호 부여는 BE·PM 후속이다.
export type PreviousPrimaryAfter = 'RELEASE' | 'BACKUP'
export type PrimaryReplacementInput = {
  app_user_id: string
  app_user_row_version: number
} & ({
  current_primary_app_user_id: string
  current_primary_organization_member_row_version: number
  current_primary_after: PreviousPrimaryAfter
} | {
  current_primary_app_user_id?: never
  current_primary_organization_member_row_version?: never
  current_primary_after?: never
})
export type PrimaryReplacementResult = { primary: Identity; previous_primary: Identity | null }

const record = (value: unknown): value is Record<string, unknown> => value !== null && typeof value === 'object'
const version = (value: unknown): value is number => typeof value === 'number' && Number.isSafeInteger(value) && value >= 0

function identity(value: unknown): value is Identity {
  if (!record(value) || !record(value.user) || !Array.isArray(value.memberships) || !Array.isArray(value.organizations)) return false
  const user = value.user
  return ['app_user_id', 'app_user_display_name', 'app_user_email', 'app_user_role'].every((key) => typeof user[key] === 'string')
    && typeof user.app_user_active === 'boolean' && version(user.app_user_row_version)
    && value.memberships.every((m: unknown) => record(m) && typeof m.organization_id === 'string' && typeof m.app_user_id === 'string'
      && typeof m.organization_member_responsibility === 'string' && typeof m.organization_member_active === 'boolean' && version(m.organization_member_row_version))
    && value.organizations.every((o: unknown) => record(o) && typeof o.organization_id === 'string' && typeof o.organization_name === 'string')
}

export async function replacePrimary(organizationId: string, input: PrimaryReplacementInput): Promise<PrimaryReplacementResult> {
  const data = await request<unknown>('PUT', `/organizations/${encodeURIComponent(organizationId)}/primary`, { json: input })
  if (!record(data) || !identity(data.primary) || !(data.previous_primary === null || identity(data.previous_primary))) {
    throw new ApiError('BAD_RESPONSE', '교체 결과를 확인하지 못했습니다. 현재 배정을 다시 조회합니다.', 200)
  }
  const primaryMember = data.primary.memberships.some((m) => m.organization_id === organizationId && m.organization_member_active && m.organization_member_responsibility === 'PRIMARY')
  const previousId = data.previous_primary?.user.app_user_id
  if (data.primary.user.app_user_id !== input.app_user_id || data.primary.user.app_user_role !== 'ORG_MEMBER' || !primaryMember
    || previousId !== input.current_primary_app_user_id) {
    throw new ApiError('BAD_RESPONSE', '교체 결과의 담당자가 요청과 다릅니다. 현재 배정을 다시 조회합니다.', 200)
  }
  return { primary: data.primary, previous_primary: data.previous_primary }
}
