import { useEffect, useRef, useState } from 'react'
import { api } from '../api/endpoints'
import type { Identity, Organization, User } from '../api/schema'
import { useSession } from '../app/session'
import { Dialog, useAction, useToast } from '../components/ui'
import { label, RESPONSIBILITY, ROLE } from '../domain/codes'

type Draft = { organizationId: string; responsibility: string; active: boolean; rowVersion?: number }
type StepId = 'role' | 'orgs' | 'responsibility' | 'confirm'

const ROLES = [
  { value: ROLE.PLANNING, hint: '전체 조직의 자료를 봅니다.' },
  { value: ROLE.ORG, hint: '담당 조직의 자료만 봅니다.' },
]
const STEP_TITLE: Record<StepId, { tab: string; heading: string }> = {
  role: { tab: '역할', heading: '역할을 지정합니다' },
  orgs: { tab: '조직', heading: '담당할 조직을 고릅니다' },
  responsibility: { tab: '정·부', heading: '조직마다 정·부를 지정합니다' },
  confirm: { tab: '확인', heading: '저장하기 전에 확인합니다' },
}
const PLANNER_NOTE = '경영기획 정·부는 표시용이며 저장되지 않습니다(동결 뒤 저장 지원)'
/** 12/1 PM 결정: 정은 조직마다 필수이고 바꿀 때까지 이어 맡는다. 부는 권한을 더 주는 자리라 필수가 아니다(서버가 정 0명 변경을 409로 막는다). */
const RESPONSIBILITY_RULE = '정은 조직마다 꼭 한 명 이상 있어야 합니다. 바꿀 때는 새 정을 먼저 지정한 뒤 기존 정을 해제합니다. 부는 없어도 됩니다.'
const RESPONSIBILITY_SHORT: Record<string, string> = { [RESPONSIBILITY.PRIMARY]: '정', [RESPONSIBILITY.BACKUP]: '부' }

const stepsFor = (showOrganizations: boolean): StepId[] => (showOrganizations ? ['role', 'orgs', 'responsibility', 'confirm'] : ['role', 'responsibility', 'confirm'])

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

function RoleStep({ role, onChange }: { role: string; onChange: (role: string) => void }) {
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

function OrgStep({ organizations, drafts, onToggle }: { organizations: Organization[]; drafts: Draft[]; onToggle: (organizationId: string) => void }) {
  return (
    <>
      <p className="hint">기존 담당 조직의 선택을 해제하면 저장할 때 담당에서 빠집니다.</p>
      <div className="assign-grid cols-2" role="group" aria-label="담당 조직">
        {organizations.map((o) => (
          <label key={o.organization_id} className="assign-cell">
            <input type="checkbox" aria-label={o.organization_name} checked={drafts.some((d) => d.active && d.organizationId === o.organization_id)} onChange={() => onToggle(o.organization_id)} />
            <span><b>{o.organization_name}</b></span>
          </label>
        ))}
        {organizations.length % 2 === 1 && <span className="assign-cell filler" aria-hidden="true" />}
      </div>
    </>
  )
}

/** 경영기획 정·부는 백엔드에 저장 칸이 없어 화면에만 보인다(PM 12/2). */
function PlannerResponsibilityStep({ value, onChange }: { value: string; onChange: (responsibility: string) => void }) {
  return (
    <>
      <p className="hint">{PLANNER_NOTE}</p>
      <div className="assign-grid rows">
        <div className="assign-row" role="radiogroup" aria-label="경영기획 책임 구분">
          <b className="assign-cell">경영기획</b>
          {Object.values(RESPONSIBILITY).map((option) => (
            <label key={option} className="assign-cell">
              <input type="radio" name="planner-resp" aria-label={RESPONSIBILITY_SHORT[option]} checked={value === option} onChange={() => onChange(option)} />
              <span>{RESPONSIBILITY_SHORT[option]}</span>
            </label>
          ))}
        </div>
      </div>
    </>
  )
}

function ResponsibilityStep({ drafts, onPatch }: { drafts: Draft[]; onPatch: (organizationId: string, responsibility: string) => void }) {
  const { orgName } = useSession()
  const active = drafts.filter((d) => d.active)
  if (active.length === 0) return <p className="muted">고른 조직이 없습니다. 이대로 저장하면 담당 조직 없이 저장됩니다.</p>
  return (
    <>
      <p className="hint">{RESPONSIBILITY_RULE}</p>
      <div className="assign-grid rows">
        {active.map((d) => (
          <div key={d.organizationId} className="assign-row" role="radiogroup" aria-label={`${orgName(d.organizationId)} 책임 구분`}>
            <b className="assign-cell">{orgName(d.organizationId)}</b>
            {Object.values(RESPONSIBILITY).map((value) => (
              <label key={value} className="assign-cell">
                <input type="radio" name={`resp-${d.organizationId}`} aria-label={RESPONSIBILITY_SHORT[value]} checked={d.responsibility === value} onChange={() => onPatch(d.organizationId, value)} />
                <span>{RESPONSIBILITY_SHORT[value]}</span>
              </label>
            ))}
          </div>
        ))}
      </div>
    </>
  )
}

function ConfirmStep({ role, drafts, changes, plannerResponsibility }: { role: string; drafts: Draft[]; changes: Draft[]; plannerResponsibility: string }) {
  const { orgName } = useSession()
  const rows: [string, string][] = [['역할', label(role)]]
  if (role === ROLE.PLANNING) rows.push(['정·부(표시용)', label(plannerResponsibility)])
  drafts.filter((d) => d.active).forEach((d) => rows.push([orgName(d.organizationId), label(d.responsibility)]))
  changes.filter((d) => !d.active).forEach((d) => rows.push([orgName(d.organizationId), '담당 해제']))
  if (role === ROLE.ORG && rows.length === 1) rows.push(['담당 조직', '없음'])
  return (
    <>
      <dl className="assign-grid rows">
        {rows.map(([term, value]) => <div key={term} className="assign-row two"><dt className="assign-cell">{term}</dt><dd className="assign-cell">{value}</dd></div>)}
      </dl>
      {role === ROLE.PLANNING && <p className="muted">{PLANNER_NOTE}</p>}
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

/** 사용자 권한 지정 단계형 상자(UI-02, API-AUTH-05). 역할과 담당 조직 변경을 한 요청으로 저장한다. */
export function UserAssignDialog({ identity, reload, onClose, onDeleted }: { identity: Identity; reload: () => void; onClose: () => void; onDeleted: () => void }) {
  const { user } = identity
  const session = useSession()
  const [role, setRole] = useState<string>(user.app_user_role)
  const [drafts, setDrafts] = useState<Draft[]>(() => draftsOf(identity))
  const [plannerResponsibility, setPlannerResponsibility] = useState<string>(RESPONSIBILITY.PRIMARY)
  const [stepIndex, setStepIndex] = useState(0)
  const save = useAction()
  const notify = useToast()
  const headingRef = useRef<HTMLHeadingElement>(null)
  const moved = useRef(false)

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

  const steps = stepsFor(role === ROLE.ORG || (isPlanner && organizations.length > 0))
  const step = steps[Math.min(stepIndex, steps.length - 1)]
  const heading = isPlanner && step === 'orgs' ? '기존 담당 조직을 확인합니다' : STEP_TITLE[step].heading
  const isLast = step === 'confirm'
  const roleChosen = ROLES.some((r) => r.value === role)

  // 단계가 바뀌면 새 단계 제목으로 초점을 옮겨 스크린리더가 새 내용을 읽게 한다.
  useEffect(() => {
    if (moved.current) headingRef.current?.focus()
    moved.current = true
  }, [step])

  const go = (delta: number) => {
    save.clear()
    setStepIndex((index) => Math.max(0, Math.min(steps.length - 1, index + delta)))
  }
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

  const actions = (
    <>
      {stepIndex > 0 && <button type="button" className="btn" disabled={save.busy} onClick={() => go(-1)}>이전</button>}
      {isLast
        ? <button type="button" className="btn primary" disabled={save.busy || !roleChosen} onClick={submit}>{save.busy ? '저장하는 중…' : '저장'}</button>
        : <button type="button" className="btn primary" disabled={!roleChosen} onClick={() => go(1)}>다음</button>}
    </>
  )

  return (
    <Dialog title={`${user.app_user_display_name} 권한 지정`} onClose={onClose} actions={actions} className="assign-dialog">
      <ol className="assign-steps" aria-label="진행 단계" style={{ '--steps': steps.length } as React.CSSProperties}>
        {steps.map((id, index) => (
          <li key={id} aria-current={id === step ? 'step' : undefined} className={index < stepIndex ? 'done' : undefined}><span className="n">{index + 1}</span>{STEP_TITLE[id].tab}</li>
        ))}
      </ol>
      <h3 className="assign-heading" ref={headingRef} tabIndex={-1}>{heading}</h3>
      {step === 'role' && <RoleStep role={role} onChange={setRole} />}
      {step === 'orgs' && <OrgStep organizations={organizations} drafts={roleDrafts} onToggle={(organizationId) => setDrafts((current) => toggleOrg(current, organizationId))} />}
      {step === 'responsibility' && (role === ROLE.PLANNING
        ? <PlannerResponsibilityStep value={plannerResponsibility} onChange={setPlannerResponsibility} />
        : <ResponsibilityStep drafts={drafts} onPatch={patchResponsibility} />)}
      {step === 'confirm' && <ConfirmStep role={role} drafts={roleDrafts} changes={changes} plannerResponsibility={plannerResponsibility} />}
      {step === 'role' && user.app_user_role === ROLE.NONE && <UserDeletion user={user} onDeleted={onDeleted} />}
      {save.error && <p className="form-error" role="alert">{save.error}</p>}
    </Dialog>
  )
}
