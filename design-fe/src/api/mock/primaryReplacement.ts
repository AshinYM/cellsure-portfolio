// 테스트 전용 PM·FE 합의 교체 계약. 실제 서버의 트랜잭션·잠금 검증은 BE에서 수행한다.
import type { Identity, Membership, User } from '../schema'
import { organizationAssignees } from '../../domain/userAssignments'
import { RESPONSIBILITY, ROLE } from '../../domain/codes'
import { fail, now, requirePlanning, type Ctx, type Route } from './context'
import { nextId, type Db } from './db'

function identities(db: Db): Identity[] {
  return db.users.map((user) => {
    const memberships = db.memberships.filter((m) => m.app_user_id === user.app_user_id)
    return { user, memberships, organizations: db.orgs.filter((o) => memberships.some((m) => m.organization_id === o.organization_id && m.organization_member_active)) }
  })
}

function validateReplacement({ db, json, params }: Ctx) {
  if (!db.orgs.some((org) => org.organization_id === params[0])) fail(404, 'NOT_FOUND', '조직을 찾을 수 없습니다.')
  if (typeof json.app_user_id !== 'string' || !Number.isSafeInteger(json.app_user_row_version)) fail(400, 'INVALID_REQUEST', '새 담당자와 버전을 확인해 주세요.')
  const target = db.users.find((user) => user.app_user_id === json.app_user_id) ?? fail(404, 'NOT_FOUND', '사용자를 찾을 수 없습니다.')
  const fields = ['current_primary_app_user_id', 'current_primary_organization_member_row_version', 'current_primary_after']
  const supplied = fields.filter((key) => json[key] != null).length
  if (supplied !== 0 && supplied !== fields.length) fail(400, 'INVALID_REQUEST', '기존 정 정보는 모두 함께 보내야 합니다.')
  if (supplied && !['RELEASE', 'BACKUP'].includes(String(json.current_primary_after))) fail(400, 'INVALID_REQUEST', '기존 담당자 처리 방법을 확인해 주세요.')
  if (json.app_user_id === json.current_primary_app_user_id) fail(400, 'INVALID_REQUEST', '새 정과 기존 정이 같습니다.')
  const current = organizationAssignees(identities(db), params[0], RESPONSIBILITY.PRIMARY)
  const previous = current[0]?.user
  const membership = current[0]?.memberships.find((m) => m.organization_id === params[0] && m.organization_member_active)
  if (current.length > 1 || previous?.app_user_id !== json.current_primary_app_user_id || membership?.organization_member_row_version !== json.current_primary_organization_member_row_version) fail(409, 'CONFLICT', '책임 정 배정이 변경되었습니다. 다시 확인해 주세요.')
  if (!target.app_user_active || target.app_user_row_version !== json.app_user_row_version) fail(409, 'CONFLICT', '새 담당자의 상태가 변경되었습니다.')
  if (db.memberships.some((m) => m.app_user_id === target.app_user_id && m.organization_member_active && m.organization_id !== params[0])) fail(409, 'CONFLICT', '다른 조직 배정을 먼저 해제해 주세요.')
  if (json.current_primary_after === 'BACKUP' && organizationAssignees(identities(db), params[0], RESPONSIBILITY.BACKUP).some(({ user }) => user.app_user_id !== target.app_user_id)) fail(409, 'CONFLICT', '책임 부 자리가 이미 지정되어 있습니다.')
  if (target.app_user_role === ROLE.PLANNING && db.users.filter((user) => user.app_user_active && user.app_user_role === ROLE.PLANNING).length <= 2) fail(409, 'CONFLICT', '활성 경영기획은 최소 2명이어야 합니다.')
  return { target, previous }
}

function replace(ctx: Ctx) {
  requirePlanning(ctx)
  const { target, previous } = validateReplacement(ctx)
  const { db, json, params: [organizationId] } = ctx
  const at = now()
  const updateUser = (user: User) => [target.app_user_id, previous?.app_user_id].includes(user.app_user_id)
    ? { ...user, app_user_role: user.app_user_id === target.app_user_id ? ROLE.ORG : user.app_user_role, app_user_row_version: user.app_user_row_version + 1, app_user_updated_at: at } : user
  const updateMember = (member: Membership): Membership => {
    if (member.organization_id !== organizationId) return member
    if (member.app_user_id === target.app_user_id) return { ...member, organization_member_active: true, organization_member_responsibility: RESPONSIBILITY.PRIMARY, organization_member_row_version: member.organization_member_row_version + 1 }
    if (member.app_user_id === previous?.app_user_id) return { ...member, organization_member_active: json.current_primary_after === 'BACKUP', organization_member_responsibility: json.current_primary_after === 'BACKUP' ? RESPONSIBILITY.BACKUP : RESPONSIBILITY.PRIMARY, organization_member_row_version: member.organization_member_row_version + 1 }
    return member
  }
  const memberships = db.memberships.map(updateMember)
  if (!memberships.some((m) => m.organization_id === organizationId && m.app_user_id === target.app_user_id)) {
    memberships.push({ organization_member_id: nextId(db, 'mem'), organization_id: organizationId, app_user_id: target.app_user_id,
      organization_member_active: true, organization_member_responsibility: RESPONSIBILITY.PRIMARY, organization_member_receive_ping: true,
      organization_member_row_version: 1, organization_member_assigned_at: at, organization_member_updated_at: at })
  }
  db.users = db.users.map(updateUser)
  db.memberships = memberships
  const updated = identities(db)
  return { primary: updated.find(({ user }) => user.app_user_id === target.app_user_id)!, previous_primary: updated.find(({ user }) => user.app_user_id === previous?.app_user_id) ?? null }
}

export const primaryReplacementRoutes: Route[] = [['PUT', /^\/organizations\/([^/]+)\/primary$/, replace]]
