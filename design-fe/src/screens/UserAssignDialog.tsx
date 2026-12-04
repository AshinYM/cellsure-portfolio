import { useId, useState, type ReactNode } from 'react'
import { api } from '../api/endpoints'
import type { Identity, Organization, RoleAssignment, User } from '../api/schema'
import { useSession } from '../app/session'
import { Dialog, useAction, useToast } from '../components/ui'
import { label, RESPONSIBILITY, ROLE } from '../domain/codes'
import { organizationAssignees } from '../domain/userAssignments'
import type { PrimaryReplacementResult } from '../api/userAssignments'
import { PrimaryReplacementDialog } from './PrimaryReplacementDialog'

const ROLES = [
  { value: ROLE.PLANNING, hint: '전체 조직의 자료를 봅니다.' },
  { value: ROLE.ORG, hint: '담당 조직의 자료만 봅니다.' },
]
const RESPONSIBILITY_RULE = '조직마다 책임 정·부는 각각 한 명까지 지정합니다. 정은 필수이며 부는 비워 둘 수 있습니다.'
const RESPONSIBILITY_SHORT: Record<string, string> = { [RESPONSIBILITY.PRIMARY]: '정', [RESPONSIBILITY.BACKUP]: '부' }

function slotOwners(users: Identity[], organizationId: string, targetId: string): Map<string, string> {
  const owners = new Map<string, string>()
  for (const responsibility of Object.values(RESPONSIBILITY)) {
    const names = organizationAssignees(users, organizationId, responsibility)
      .filter(({ user }) => user.app_user_id !== targetId).map(({ user }) => user.app_user_display_name)
    if (names.length) owners.set(responsibility, names.join(', '))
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

/** 역할 저장과 다른 동작인 책임 정 교체를 연한 테두리 묶음으로 따로 보여 준다. */
function PrimaryHandoverBox({ title, note, action, children }: { title: string; note: string; action: ReactNode; children?: ReactNode }) {
  const id = useId()
  return (
    <section className="primary-handover" aria-labelledby={id}>
      <h4 id={id}>{title}</h4>
      <p>{note}</p>
      {children}
      <div className="primary-handover-actions">{action}</div>
    </section>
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

function useAssignDraft(identity: Identity) {
  const active = identity.memberships.filter((m) => m.organization_member_active)
  const initialOrg = active.length > 1 ? null : active[0]?.organization_id ?? ''
  const [role, setRole] = useState<string>(identity.user.app_user_role)
  const [memberOrg, setMemberOrg] = useState(initialOrg)
  const [plannerOrg, setPlannerOrg] = useState(initialOrg)
  const [responsibility, setResponsibility] = useState(initialOrg ? active[0].organization_member_responsibility : '')
  const [latestUsers, setLatestUsers] = useState<Identity[] | null>(null)
  const [replacementId, setReplacementId] = useState('')
  const [replacing, setReplacing] = useState(false)
  return { active, role, setRole, memberOrg, setMemberOrg, plannerOrg, setPlannerOrg, responsibility, setResponsibility, latestUsers, setLatestUsers, replacementId, setReplacementId, replacing, setReplacing }
}

type AssignDraft = ReturnType<typeof useAssignDraft>

/** 고른 역할·조직·책임 구분에서 화면과 저장 가능 여부를 정하는 값들. */
function deriveAssignment(identity: Identity, sessionOrganizations: Organization[], currentUsers: Identity[], draft: AssignDraft) {
  const { user } = identity
  const { role, memberOrg, plannerOrg, responsibility } = draft
  const isPlanner = role === ROLE.PLANNING
  const organizations = isPlanner ? identity.organizations : sessionOrganizations
  const organizationId = isPlanner ? plannerOrg : memberOrg
  const org = organizations.find((o) => o.organization_id === organizationId)
  const owners = role === ROLE.ORG && org ? slotOwners(currentUsers, org.organization_id, user.app_user_id) : new Map<string, string>()
  const primaries = org ? organizationAssignees(currentUsers, org.organization_id, RESPONSIBILITY.PRIMARY) : []
  const isCurrentPrimary = primaries.length === 1 && primaries[0].user.app_user_id === user.app_user_id
  const candidates = currentUsers.filter((candidate) => candidate.user.app_user_active
    && candidate.user.app_user_id !== user.app_user_id
    && (candidate.user.app_user_role === ROLE.ORG || candidate.user.app_user_role === ROLE.PLANNING)
    && candidate.memberships.every((m) => !m.organization_member_active || (m.organization_id === organizationId && m.organization_member_responsibility === RESPONSIBILITY.BACKUP)))
  const roleChosen = isPlanner || role === ROLE.ORG
  const needsSlot = role === ROLE.ORG && Boolean(organizationId)
  const canSave = roleChosen && organizationId !== null && (!needsSlot || (org && Object.hasOwn(RESPONSIBILITY_SHORT, responsibility) && !owners.has(responsibility)))
  return { isPlanner, organizations, organizationId, org, owners, primaries, isCurrentPrimary, candidates, roleChosen, needsSlot, canSave }
}

type SaveContext = {
  identity: Identity; role: string; organizationId: string; responsibility: string
  isPlanner: boolean; needsSlot: boolean; session: ReturnType<typeof useSession>; notify: (message: string) => void
  reload: () => void; onClose: () => void; setLatestUsers: (users: Identity[]) => void
}

/** 저장 직전에 최신 사용자 목록으로 책임 자리가 비었는지 다시 확인한 뒤 한 요청으로 저장한다. */
async function saveAssignment(ctx: SaveContext) {
  const { identity, role, organizationId, responsibility, isPlanner, needsSlot, session, notify } = ctx
  const { user } = identity
  if (needsSlot) {
    const fresh = await api.users()
    const currentOwners = slotOwners(fresh, organizationId, user.app_user_id)
    if (currentOwners.has(responsibility)) {
      ctx.setLatestUsers(fresh)
      throw new Error(`${label(responsibility)} 자리에 ${currentOwners.get(responsibility)}님이 이미 지정되어 있습니다.`)
    }
  }
  const saved = await api.assignUser(user.app_user_id, { app_user_role: role, app_user_row_version: user.app_user_row_version,
    memberships: assignmentChanges(identity, organizationId, isPlanner ? '' : responsibility) })
  notify(`${user.app_user_display_name}의 역할과 담당 조직을 저장했습니다.`)
  if (user.app_user_id !== session.identity.user.app_user_id || isPlanner) ctx.reload()
  session.assignmentSaved(saved)
  ctx.onClose()
}

type ResponsibilitySectionProps = {
  user: User; org: Organization; owners: Map<string, string>; responsibility: string; onResponsibility: (value: string) => void
  primaries: Identity[]; isCurrentPrimary: boolean; candidates: Identity[]
  replacementId: string; onReplacementId: (id: string) => void; onReplace: () => void
}

function ResponsibilitySection({ user, org, owners, responsibility, onResponsibility, primaries, isCurrentPrimary, candidates, replacementId, onReplacementId, onReplace }: ResponsibilitySectionProps) {
  return (
    <section>
      <h3 className="assign-heading">책임 구분</h3>
      <p className="hint">{RESPONSIBILITY_RULE}</p>
      <ResponsibilityChoices organization={org} owners={owners} value={responsibility} onChange={onResponsibility} />
      {primaries.length > 1 ? <p className="form-error" role="alert">책임 정이 여러 명입니다. 기존 중복 배정을 먼저 정리해 주세요.</p>
        : isCurrentPrimary ? (
          <PrimaryHandoverBox title="책임 정 넘기기"
            note={`${user.app_user_display_name}님이 지금 ${org.organization_name}의 책임 정입니다. 부로 남길지는 다음 창에서 고릅니다.`}
            action={<button type="button" className="btn" disabled={!candidates.some(({ user: candidate }) => candidate.app_user_id === replacementId)} onClick={onReplace}>넘기기</button>}>
            <label className="primary-handover-field">새 책임 정
              <select value={replacementId} onChange={(event) => onReplacementId(event.target.value)}>
                <option value="">선택하세요</option>
                {candidates.map(({ user: candidate }) => <option key={candidate.app_user_id} value={candidate.app_user_id}>{candidate.app_user_display_name}</option>)}
              </select>
            </label>
          </PrimaryHandoverBox>
        ) : primaries.length === 1 && (
          <PrimaryHandoverBox title="책임 정 맡기기"
            note={`지금 ${org.organization_name}의 책임 정은 ${primaries[0].user.app_user_display_name}님입니다. ${user.app_user_display_name}님이 맡도록 바꿀 수 있습니다.`}
            action={<button type="button" className="btn" onClick={onReplace}>책임 정 교체</button>} />
        )}
    </section>
  )
}

/** 사용자 권한 지정(UI-02, API-AUTH-05). 역할과 담당 조직 변경을 한 요청으로 저장한다. */
export function UserAssignDialog({ identity, users, reload, onClose, onDeleted, onReplaced }: {
  identity: Identity; users: Identity[]; reload: () => void; onClose: () => void; onDeleted: () => void
  onReplaced: (result: PrimaryReplacementResult) => void
}) {
  const { user } = identity
  const session = useSession()
  const draft = useAssignDraft(identity)
  const { active, role, setRole, setMemberOrg, setPlannerOrg, responsibility, setResponsibility, latestUsers, setLatestUsers, replacementId, setReplacementId, replacing, setReplacing } = draft
  const save = useAction()
  const notify = useToast()
  const { isPlanner, organizations, organizationId, org, owners, primaries, isCurrentPrimary, candidates, roleChosen, needsSlot, canSave } =
    deriveAssignment(identity, session.organizations, latestUsers ?? users, draft)
  const selectOrganization = (id: string) => {
    save.clear()
    setReplacementId('')
    if (isPlanner) return setPlannerOrg(id)
    setMemberOrg(id)
    setResponsibility(active.find((m) => m.organization_id === id)?.organization_member_responsibility ?? '')
  }
  const submit = () => {
    if (!canSave || organizationId === null || save.busy) return
    void save.run(() => saveAssignment({ identity, role, organizationId, responsibility, isPlanner, needsSlot, session, notify, reload, onClose, setLatestUsers }))
  }
  const actions = <button type="button" className="btn primary" disabled={save.busy || !canSave} onClick={submit}>
    {save.busy ? '저장하는 중…' : '저장'}
  </button>

  if (replacing && org) return <PrimaryReplacementDialog organization={org} targetId={isCurrentPrimary ? replacementId : user.app_user_id}
    onCancel={() => { setReplacing(false); reload(); session.reload() }}
    onSaved={(result) => { notify(`${org.organization_name}의 책임 정을 ${result.primary.user.app_user_display_name}님으로 교체했습니다.`); onReplaced(result); session.reload() }} />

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
          <ResponsibilitySection user={user} org={org} owners={owners} responsibility={responsibility} onResponsibility={(value) => { setResponsibility(value); save.clear() }}
            primaries={primaries} isCurrentPrimary={isCurrentPrimary} candidates={candidates}
            replacementId={replacementId} onReplacementId={setReplacementId} onReplace={() => setReplacing(true)} />
        )}
      </fieldset>
      {user.app_user_role === ROLE.NONE && <UserDeletion user={user} onDeleted={onDeleted} />}
      {save.error && <p className="form-error" role="alert">{save.error}</p>}
    </Dialog>
  )
}
