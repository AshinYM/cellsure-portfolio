import { useState } from 'react'
import { api } from '../api/endpoints'
import type { Identity, Organization, RoleAssignment, User } from '../api/schema'
import { useSession } from '../app/session'
import { Dialog, useAction, useToast } from '../components/ui'
import { label, RESPONSIBILITY, ROLE } from '../domain/codes'

const ROLES = [
  { value: ROLE.PLANNING, hint: '전체 조직의 자료를 봅니다.' },
  { value: ROLE.ORG, hint: '담당 조직의 자료만 봅니다.' },
]
const RESPONSIBILITY_RULE = '조직마다 책임 정·부는 각각 한 명까지 지정합니다. 정은 필수이며 부는 비워 둘 수 있습니다.'
const RESPONSIBILITY_SHORT: Record<string, string> = { [RESPONSIBILITY.PRIMARY]: '정', [RESPONSIBILITY.BACKUP]: '부' }

function slotOwners(users: Identity[], organizationId: string, targetId: string): Map<string, string> {
  const owners = new Map<string, string>()
  for (const { user, memberships } of users) {
    if (user.app_user_id === targetId || !user.app_user_active || user.app_user_role !== ROLE.ORG) continue
    const membership = memberships.find((m) => m.organization_id === organizationId && m.organization_member_active)
    if (membership) owners.set(membership.organization_member_responsibility, user.app_user_display_name)
  }
  return owners
}

/** 기존 배정은 명시적으로 해제하고, 유지되는 배정은 전송하지 않는다(API-AUTH-05). */
function assignmentChanges(identity: Identity, organizationId: string, responsibility: string): RoleAssignment[] {
  const changes: RoleAssignment[] = identity.memberships.filter((m) => m.organization_member_active && m.organization_id !== organizationId).map((m) => ({
    organization_id: m.organization_id, organization_member_responsibility: m.organization_member_responsibility,
    organization_member_active: false, organization_member_row_version: m.organization_member_row_version,
  }))
  const existing = identity.memberships.find((m) => m.organization_id === organizationId)
  if (organizationId && responsibility && (!existing?.organization_member_active || existing.organization_member_responsibility !== responsibility)) {
    changes.push({ organization_id: organizationId, organization_member_responsibility: responsibility,
      organization_member_active: true, organization_member_row_version: existing?.organization_member_row_version })
  }
  return changes
}

function RoleChoices({ role, onChange }: { role: string; onChange: (role: string) => void }) {
  return (
    <div className="assign-grid cols-2 roles" role="radiogroup" aria-label="역할">
      {ROLES.map(({ value, hint }) => (
        <label key={value} className="assign-cell">
          <input type="radio" name="role" aria-label={label(value)} aria-describedby={`assign-role-${value}`} checked={role === value} onChange={() => onChange(value)} />
          <span><b>{label(value)}</b><small id={`assign-role-${value}`}>{hint}</small></span>
        </label>
      ))}
    </div>
  )
}

function ResponsibilityChoices({ organization, owners, value, onChange }: {
  organization: Organization; owners: Map<string, string>; value: string; onChange: (responsibility: string) => void
}) {
  return (
    <div className="assign-grid cols-2" role="radiogroup" aria-label={`${organization.organization_name} 책임 구분`}>
      {Object.values(RESPONSIBILITY).map((option) => {
        const occupied = owners.has(option)
        return (
          <label key={option} className="assign-cell">
            <input type="radio" name="responsibility" aria-label={RESPONSIBILITY_SHORT[option]} aria-describedby={`assign-slot-${option}`} checked={value === option && !occupied} disabled={occupied} onChange={() => onChange(option)} />
            <span><b>{label(option)}</b><small id={`assign-slot-${option}`}>{occupied ? `${owners.get(option)} 지정됨` : '지정 가능'}</small></span>
          </label>
        )
      })}
    </div>
  )
}

function OrganizationChoices({ organizations, selectedId, onChange }: {
  organizations: Organization[]; selectedId: string | null; onChange: (organizationId: string) => void
}) {
  return (
    <section>
      <h3 className="assign-heading">담당 조직</h3>
      <p className="hint">{selectedId === null ? '기존 배정이 여러 개입니다. 유지할 조직 하나를 고르거나 모두 해제하세요.' : '담당 조직은 한 곳만 지정할 수 있습니다.'}</p>
      <div className="assign-grid" role="radiogroup" aria-label="담당 조직">
        {organizations.map((org) => (
          <label key={org.organization_id} className="assign-cell">
            <input type="radio" name="organization" checked={selectedId === org.organization_id} onChange={() => onChange(org.organization_id)} />
            <b>{org.organization_name}</b>
          </label>
        ))}
        <label className="assign-cell">
          <input type="radio" name="organization" aria-label="미지정" aria-describedby="assign-no-org" checked={selectedId === ''} onChange={() => onChange('')} />
          <span><b>미지정</b><small id="assign-no-org">기존 담당 조직을 해제합니다.</small></span>
        </label>
      </div>
    </section>
  )
}

function UserDeletion({ user, onDeleted }: { user: User; onDeleted: () => void }) {
  const [confirming, setConfirming] = useState(false)
  const removal = useAction()
  const notify = useToast()
  const confirm = () => void removal.run(async () => {
    await api.deleteUser(user.app_user_id)
    notify(`${user.app_user_display_name}을 삭제했습니다.`)
    onDeleted()
  })
  const open = () => {
    removal.clear()
    setConfirming(true)
  }
  return (
    <div className="row-actions">
      <button type="button" className="btn quiet" disabled={removal.busy} onClick={open}>사용자 삭제</button>
      {confirming && (
        <Dialog title="사용자를 삭제할까요?" onClose={() => setConfirming(false)} actions={<button type="button" className="btn danger" disabled={removal.busy} onClick={confirm}>{removal.busy ? '삭제하는 중…' : '삭제'}</button>}>
          <p><b>{user.app_user_display_name}</b> 계정을 삭제합니다.</p>
          <p>다시 로그인하면 역할 미지정 사용자로 다시 만들어집니다.</p>
          {removal.error && <p className="form-error" role="alert">{removal.error}</p>}
        </Dialog>
      )}
    </div>
  )
}

/** 사용자 권한 지정(UI-02, API-AUTH-05). 역할과 담당 조직 변경을 한 요청으로 저장한다. */
export function UserAssignDialog({ identity, users, reload, onClose, onDeleted }: {
  identity: Identity; users: Identity[]; reload: () => void; onClose: () => void; onDeleted: () => void
}) {
  const { user } = identity
  const session = useSession()
  const active = identity.memberships.filter((m) => m.organization_member_active)
  const initialOrg = active.length > 1 ? null : active[0]?.organization_id ?? ''
  const [role, setRole] = useState<string>(user.app_user_role)
  const [memberOrg, setMemberOrg] = useState(initialOrg)
  const [plannerOrg, setPlannerOrg] = useState(initialOrg)
  const [responsibility, setResponsibility] = useState(initialOrg ? active[0].organization_member_responsibility : '')
  const [latestUsers, setLatestUsers] = useState<Identity[] | null>(null)
  const save = useAction()
  const notify = useToast()
  const isPlanner = role === ROLE.PLANNING
  const organizations = isPlanner ? identity.organizations : session.organizations
  const organizationId = isPlanner ? plannerOrg : memberOrg
  const org = organizations.find((o) => o.organization_id === organizationId)
  const owners = role === ROLE.ORG && org ? slotOwners(latestUsers ?? users, org.organization_id, user.app_user_id) : new Map<string, string>()
  const roleChosen = isPlanner || role === ROLE.ORG
  const needsSlot = role === ROLE.ORG && Boolean(organizationId)
  const canSave = roleChosen && organizationId !== null && (!needsSlot || (org && Object.hasOwn(RESPONSIBILITY_SHORT, responsibility) && !owners.has(responsibility)))
  const selectOrganization = (id: string) => {
    save.clear()
    if (isPlanner) return setPlannerOrg(id)
    setMemberOrg(id)
    setResponsibility(active.find((m) => m.organization_id === id)?.organization_member_responsibility ?? '')
  }
  const submit = () => {
    if (!canSave || organizationId === null || save.busy) return
    void save.run(async () => {
      if (needsSlot) {
        const fresh = await api.users()
        const currentOwners = slotOwners(fresh, organizationId, user.app_user_id)
        if (currentOwners.has(responsibility)) {
          setLatestUsers(fresh)
          throw new Error(`${label(responsibility)} 자리에 ${currentOwners.get(responsibility)}님이 이미 지정되어 있습니다.`)
        }
      }
      await api.assignUser(user.app_user_id, { app_user_role: role, app_user_row_version: user.app_user_row_version,
        memberships: assignmentChanges(identity, organizationId, isPlanner ? '' : responsibility) })
      notify(`${user.app_user_display_name}의 역할과 담당 조직을 저장했습니다.`)
      if (user.app_user_id !== session.identity.user.app_user_id || isPlanner) reload()
      session.reload()
      onClose()
    })
  }
  const actions = <button type="button" className="btn primary" disabled={save.busy || !canSave} onClick={submit}>
    {save.busy ? '저장하는 중…' : '저장'}
  </button>

  return (
    <Dialog title={`${user.app_user_display_name} 권한 지정`} onClose={onClose} actions={actions} className="assign-dialog">
      <fieldset className="assign-form" disabled={save.busy}>
        <section>
          <h3 className="assign-heading">역할</h3>
          <RoleChoices role={role} onChange={(value) => { setRole(value); save.clear() }} />
        </section>
        {roleChosen && organizations.length > 0 && (
          <OrganizationChoices organizations={organizations} selectedId={organizationId} onChange={selectOrganization} />
        )}
        {needsSlot && org && (
          <section>
            <h3 className="assign-heading">책임 구분</h3>
            <p className="hint">{RESPONSIBILITY_RULE}</p>
            <ResponsibilityChoices organization={org} owners={owners} value={responsibility} onChange={(value) => { setResponsibility(value); save.clear() }} />
          </section>
        )}
      </fieldset>
      {user.app_user_role === ROLE.NONE && <UserDeletion user={user} onDeleted={onDeleted} />}
      {save.error && <p className="form-error" role="alert">{save.error}</p>}
    </Dialog>
  )
}
