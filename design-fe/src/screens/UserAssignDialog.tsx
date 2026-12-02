import { useState } from 'react'
import { api } from '../api/endpoints'
import type { Identity, Organization, User } from '../api/schema'
import { useSession } from '../app/session'
import { Dialog, useAction, useToast } from '../components/ui'
import { label, RESPONSIBILITY, ROLE } from '../domain/codes'

type Draft = { organizationId: string; responsibility: string; active: boolean; rowVersion?: number }

const ROLES = [
  { value: ROLE.PLANNING, hint: '전체 조직의 자료를 봅니다.' },
  { value: ROLE.ORG, hint: '담당 조직의 자료만 봅니다.' },
]
const PLANNER_NOTE = '경영기획 정·부는 표시용이며 저장되지 않습니다(동결 뒤 저장 지원)'
/** 12/1 PM 결정: 정은 조직마다 필수이고 바꿀 때까지 이어 맡는다. 부는 권한을 더 주는 자리라 필수가 아니다(서버가 정 0명 변경을 409로 막는다). */
const RESPONSIBILITY_RULE = '정은 조직마다 꼭 한 명 이상 있어야 합니다. 바꿀 때는 새 정을 먼저 지정한 뒤 기존 정을 해제합니다. 부는 없어도 됩니다.'
const RESPONSIBILITY_SHORT: Record<string, string> = { [RESPONSIBILITY.PRIMARY]: '정', [RESPONSIBILITY.BACKUP]: '부' }

const draftsOf = (identity: Identity): Draft[] => identity.memberships.map((m) => ({
  organizationId: m.organization_id, responsibility: m.organization_member_responsibility, active: m.organization_member_active, rowVersion: m.organization_member_row_version,
}))

/** 담당 조직 선택 해제. 해제한 배정은 지우지 않고 비활성으로 보낸다(API-AUTH-05). */
function toggleOrg(drafts: Draft[], organizationId: string): Draft[] {
  const found = drafts.find((d) => d.organizationId === organizationId)
  if (!found) return [...drafts, { organizationId, responsibility: RESPONSIBILITY.PRIMARY, active: true }]
  if (found.active && found.rowVersion == null) return drafts.filter((d) => d !== found)
  return drafts.map((d) => (d === found ? { ...d, active: !d.active } : d))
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

function ResponsibilityChoices({ name, group, value, onChange }: {
  name: string; group: string; value: string; onChange: (responsibility: string) => void
}) {
  return (
    <div className="assign-responsibility" role="radiogroup" aria-label={group}>
      {Object.values(RESPONSIBILITY).map((option) => (
        <label key={option} className="assign-cell">
          <input type="radio" name={name} aria-label={RESPONSIBILITY_SHORT[option]} checked={value === option} onChange={() => onChange(option)} />
          <span>{RESPONSIBILITY_SHORT[option]}</span>
        </label>
      ))}
    </div>
  )
}

function OrganizationChoices({ organizations, drafts, isPlanner, onToggle, onPatch }: {
  organizations: Organization[]; drafts: Draft[]; isPlanner: boolean
  onToggle: (organizationId: string) => void; onPatch: (organizationId: string, responsibility: string) => void
}) {
  return (
    <>
      <p className="hint">기존 담당 조직의 선택을 해제하면 저장할 때 담당에서 빠집니다.</p>
      <div className="assign-grid" role="group" aria-label="담당 조직">
        {organizations.map((org) => {
          const draft = drafts.find((item) => item.organizationId === org.organization_id)
          return (
            <div key={org.organization_id} className="assign-org-row">
              <label className="assign-cell">
                <input type="checkbox" checked={draft?.active ?? false} onChange={() => onToggle(org.organization_id)} />
                <b>{org.organization_name}</b>
              </label>
              {!isPlanner && draft?.active && (
                <ResponsibilityChoices name={`resp-${org.organization_id}`} group={`${org.organization_name} 책임 구분`}
                  value={draft.responsibility} onChange={(value) => onPatch(org.organization_id, value)} />
              )}
            </div>
          )
        })}
      </div>
      {!isPlanner && <p className="hint">{RESPONSIBILITY_RULE}</p>}
    </>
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
export function UserAssignDialog({ identity, reload, onClose, onDeleted }: { identity: Identity; reload: () => void; onClose: () => void; onDeleted: () => void }) {
  const { user } = identity
  const session = useSession()
  const [role, setRole] = useState<string>(user.app_user_role)
  const [drafts, setDrafts] = useState<Draft[]>(() => draftsOf(identity))
  const [plannerResponsibility, setPlannerResponsibility] = useState<string>(RESPONSIBILITY.PRIMARY)
  const save = useAction()
  const notify = useToast()

  const isPlanner = role === ROLE.PLANNING
  const organizations = isPlanner ? identity.organizations : session.organizations
  const savedDrafts = draftsOf(identity)
  const savedByOrganization = new Map(savedDrafts.map((d) => [d.organizationId, d]))
  // 경영기획 역할에서는 기존 배정의 해제만 편집한다. 조직 담당자 단계에서 고른 신규 조직이나 정·부는 적용하지 않는다.
  const roleDrafts = isPlanner ? savedDrafts.filter((d) => d.active).map((saved) => ({
    ...saved,
    active: drafts.some((d) => d.organizationId === saved.organizationId && d.active),
  })) : drafts
  const changes = roleDrafts.filter((d) => {
    const saved = savedByOrganization.get(d.organizationId)
    return !saved || saved.active !== d.active || saved.responsibility !== d.responsibility
  })

  const roleChosen = ROLES.some((option) => option.value === role)

  const submit = () => void save.run(async () => {
    await api.assignUser(user.app_user_id, {
      app_user_role: role, app_user_row_version: user.app_user_row_version,
      memberships: changes.map((d) => ({ organization_id: d.organizationId, organization_member_responsibility: d.responsibility, organization_member_active: d.active, organization_member_row_version: d.rowVersion })),
    })
    notify(`${user.app_user_display_name}의 역할과 담당 조직을 저장했습니다.`)
    if (role === ROLE.PLANNING) notify(`경영기획 ${label(plannerResponsibility)}은 표시용이라 저장하지 않았습니다.`)
    if (!(user.app_user_id === session.identity.user.app_user_id && role !== ROLE.PLANNING)) reload()
    session.reload()
    onClose()
  })
  const patchResponsibility = (organizationId: string, responsibility: string) => setDrafts((current) => current.map((d) => (d.organizationId === organizationId ? { ...d, responsibility } : d)))

  const actions = <button type="button" className="btn primary" disabled={save.busy || !roleChosen} onClick={submit}>
    {save.busy ? '저장하는 중…' : '저장'}
  </button>

  return (
    <Dialog title={`${user.app_user_display_name} 권한 지정`} onClose={onClose} actions={actions} className="assign-dialog">
      <fieldset className="assign-form" disabled={save.busy}>
        <section>
          <h3 className="assign-heading">역할</h3>
          <RoleChoices role={role} onChange={setRole} />
        </section>
        {(role === ROLE.ORG || (isPlanner && organizations.length > 0)) && (
          <section>
            <h3 className="assign-heading">담당 조직</h3>
            <OrganizationChoices organizations={organizations} drafts={roleDrafts} isPlanner={isPlanner}
              onToggle={(organizationId) => setDrafts((current) => toggleOrg(current, organizationId))} onPatch={patchResponsibility} />
          </section>
        )}
        {isPlanner && (
          <section>
            <h3 className="assign-heading">경영기획 정·부</h3>
            <p className="hint">{PLANNER_NOTE}</p>
            <ResponsibilityChoices name="planner-resp" group="경영기획 책임 구분" value={plannerResponsibility} onChange={setPlannerResponsibility} />
          </section>
        )}
      </fieldset>
      {user.app_user_role === ROLE.NONE && <UserDeletion user={user} onDeleted={onDeleted} />}
      {save.error && <p className="form-error" role="alert">{save.error}</p>}
    </Dialog>
  )
}
