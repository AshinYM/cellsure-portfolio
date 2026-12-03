import type { Identity } from '../api/schema'
import { RESPONSIBILITY, ROLE } from './codes'

export function organizationAssignees(users: Identity[], organizationId: string, responsibility: string): Identity[] {
  return users.filter(({ user, memberships }) => user.app_user_active && user.app_user_role === ROLE.ORG
    && memberships.some((m) => m.organization_id === organizationId && m.organization_member_active && m.organization_member_responsibility === responsibility))
}

/** 교체 화면은 조회 결과 전체를 기준으로 기존 정·부와 새 담당자의 자격을 확인한다. */
export function primaryReplacementView(users: Identity[], organizationId: string, targetId: string) {
  const target = users.find(({ user }) => user.app_user_id === targetId)
  const primaries = organizationAssignees(users, organizationId, RESPONSIBILITY.PRIMARY)
  const primary = primaries.length === 1 ? primaries[0] : undefined
  const membership = primary?.memberships.find((m) => m.organization_id === organizationId && m.organization_member_active && m.organization_member_responsibility === RESPONSIBILITY.PRIMARY)
  const backups = organizationAssignees(users, organizationId, RESPONSIBILITY.BACKUP).filter(({ user }) => user.app_user_id !== targetId)
  let issue = ''
  if (!target?.user.app_user_active) issue = '새 책임 정으로 지정할 수 있는 활성 사용자가 아닙니다.'
  else if (primaries.length > 1) issue = '책임 정이 여러 명입니다. 기존 중복 배정을 먼저 정리해 주세요.'
  else if (primary?.user.app_user_id === targetId) issue = '이미 이 조직의 책임 정입니다.'
  else if (!primary) issue = '현재 책임 정이 없습니다. 권한 지정 화면에서 빈 자리에 지정해 주세요.'
  else if (target.memberships.some((m) => m.organization_member_active && m.organization_id !== organizationId)) issue = '다른 조직의 담당 배정을 먼저 해제해 주세요.'
  return { target, primary, membership, backups, issue }
}
