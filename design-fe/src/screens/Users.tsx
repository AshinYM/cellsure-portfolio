import { useState, type FormEvent } from 'react'
import { api } from '../api/endpoints'
import type { Identity } from '../api/schema'
import { useAsync } from '../app/hooks'
import { useSession } from '../app/session'
import { Async, Empty, Page, useAction, useToast } from '../components/ui'
import { label, RESPONSIBILITY, ROLE } from '../domain/codes'

type Draft = { organizationId: string; responsibility: string; active: boolean; rowVersion?: number }

const ROLES = [ROLE.ORG, ROLE.PLANNING]
const LEGEND_STYLE = { padding: 0, marginBottom: 4, fontSize: 12, fontWeight: 600 }
const FIELDSET_STYLE = { border: 0, padding: 0, margin: '0 0 14px' }

function UserTable({ users, selectedId, onSelect }: { users: Identity[]; selectedId: string; onSelect: (userId: string) => void }) {
  const { orgName } = useSession()
  const waitingForRole = ({ user }: Identity) => user.app_user_role === ROLE.NONE
  const orderedUsers = users.toSorted((a, b) => Number(waitingForRole(b)) - Number(waitingForRole(a)))
  const assignments = (identity: Identity) => identity.memberships.filter((m) => m.organization_member_active).map((m) => `${orgName(m.organization_id)} (${label(m.organization_member_responsibility)})`).join(', ')
  return (
    <div className="table-wrap">
      <table className="data users-table">
        <thead><tr><th>표시명</th><th>이메일</th><th>역할</th><th>담당 조직</th><th>활성</th></tr></thead>
        <tbody>
          {orderedUsers.map((identity) => (
            <tr key={identity.user.app_user_id} className={waitingForRole(identity) ? 'attention' : undefined}>
              <th scope="row"><button type="button" className="btn quiet" aria-pressed={identity.user.app_user_id === selectedId} onClick={() => onSelect(identity.user.app_user_id)}>{identity.user.app_user_display_name}</button></th>
              <td className="muted">{identity.user.app_user_email}</td>
              <td>{label(identity.user.app_user_role)}</td>
              <td>{assignments(identity) || '—'}</td>
              <td>{identity.user.app_user_active ? '활성' : '비활성'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** 담당 조직 추가·해제와 책임 정·부. 해제한 배정은 지우지 않고 비활성으로 보낸다(API-AUTH-05). */
function OrgAssignments({ drafts, onChange }: { drafts: Draft[]; onChange: (next: Draft[]) => void }) {
  const { organizations, orgName } = useSession()
  const active = drafts.filter((d) => d.active)
  const addable = organizations.filter((o) => !active.some((d) => d.organizationId === o.organization_id))
  const [adding, setAdding] = useState('')
  const patch = (organizationId: string, change: Partial<Draft>) => onChange(drafts.map((d) => (d.organizationId === organizationId ? { ...d, ...change } : d)))
  const release = (draft: Draft) => (draft.rowVersion == null ? onChange(drafts.filter((d) => d !== draft)) : patch(draft.organizationId, { active: false }))
  const add = () => {
    const known = drafts.some((d) => d.organizationId === adding)
    onChange(known ? drafts.map((d) => (d.organizationId === adding ? { ...d, active: true } : d)) : [...drafts, { organizationId: adding, responsibility: RESPONSIBILITY.PRIMARY, active: true }])
    setAdding('')
  }
  return (
    <fieldset className="field" style={FIELDSET_STYLE}>
      <legend className="label" style={LEGEND_STYLE}>담당 조직</legend>
      {active.length === 0 && <p className="muted">지정된 조직이 없습니다.</p>}
      {active.map((draft) => (
        <div key={draft.organizationId} className="row-actions" style={{ marginBottom: 6 }}>
          <b style={{ minWidth: 72 }}>{orgName(draft.organizationId)}</b>
          <select aria-label={`${orgName(draft.organizationId)} 책임 구분`} value={draft.responsibility} onChange={(event) => patch(draft.organizationId, { responsibility: event.target.value })}>
            {Object.values(RESPONSIBILITY).map((value) => <option key={value} value={value}>{label(value)}</option>)}
          </select>
          <button type="button" className="btn quiet" aria-label={`${orgName(draft.organizationId)} 담당 해제`} onClick={() => release(draft)}>해제</button>
        </div>
      ))}
      <div className="row-actions" style={{ marginTop: 8 }}>
        <select aria-label="담당 조직 추가" value={adding} onChange={(event) => setAdding(event.target.value)}>
          <option value="">조직을 고르세요</option>
          {addable.map((o) => <option key={o.organization_id} value={o.organization_id}>{o.organization_name}</option>)}
        </select>
        <button type="button" className="btn" disabled={!adding} onClick={add}>담당 조직에 추가</button>
      </div>
    </fieldset>
  )
}

function AssignmentForm({ identity, reload }: { identity: Identity; reload: () => void }) {
  const { user } = identity
  const session = useSession()
  // 마지막 경영기획이 스스로 권한을 내려 아무도 관리하지 못하게 되는 일을 막는다. 서버 규칙은 TBD(D-20).
  const isSelf = user.app_user_id === session.identity.user.app_user_id
  const [role, setRole] = useState(user.app_user_role)
  const [drafts, setDrafts] = useState<Draft[]>(() => identity.memberships.map((m) => ({ organizationId: m.organization_id, responsibility: m.organization_member_responsibility, active: m.organization_member_active, rowVersion: m.organization_member_row_version })))
  const save = useAction()
  const notify = useToast()
  const submit = (event: FormEvent) => {
    event.preventDefault()
    void save.run(async () => {
      await api.assignUser(user.app_user_id, {
        app_user_role: role, app_user_row_version: user.app_user_row_version,
        memberships: drafts.map((d) => ({ organization_id: d.organizationId, organization_member_responsibility: d.responsibility, organization_member_active: d.active, organization_member_row_version: d.rowVersion })),
      })
      notify(`${user.app_user_display_name}의 역할과 담당 조직을 저장했습니다.`)
      reload()
      session.reload()
    })
  }
  return (
    <form className="panel" onSubmit={submit} noValidate>
      <h2>{user.app_user_display_name}</h2>
      <fieldset className="field" style={FIELDSET_STYLE}>
        <legend className="label" style={LEGEND_STYLE}>역할</legend>
        <div className="choice">
          {ROLES.map((value) => <label key={value}><input type="radio" name="role" disabled={isSelf} checked={role === value} onChange={() => setRole(value)} />{label(value)}</label>)}
        </div>
        <span className="hint">{isSelf ? '자기 역할은 스스로 바꿀 수 없습니다. 다른 경영기획 담당자가 바꿉니다.' : '경영기획은 전체 조직을 봅니다. 조직 담당자는 담당 조직의 자료만 봅니다.'}</span>
      </fieldset>
      <OrgAssignments drafts={drafts} onChange={setDrafts} />
      {save.error && <p className="form-error" role="alert">{save.error}</p>}
      <button type="submit" className="btn primary" disabled={save.busy || !ROLES.some((value) => value === role)}>{save.busy ? '저장하는 중…' : '역할·조직 저장'}</button>
    </form>
  )
}

/** 사용자 역할·조직 지정(UI-02). 로그인 계정만으로는 소속을 알 수 없어 경영기획이 지정한다. */
export function Users() {
  const state = useAsync(() => api.users(), [])
  const [selectedId, setSelectedId] = useState('')
  return (
    <Page title="사용자 관리" purpose="로그인한 사람에게 역할(조직 담당자·경영기획)과 담당 조직, 책임 정·부를 지정합니다. 저장하면 감사 기록에 남습니다.">
      <Async state={state}>
        {(users) => {
          if (users.length === 0) return <Empty title="가입한 사용자가 없습니다" />
          const waiting = users.filter((u) => u.user.app_user_role === ROLE.NONE).length
          const selected = users.find((u) => u.user.app_user_id === selectedId)
          return (
            <>
              <p className="lede" style={{ marginBottom: 16 }}>{waiting > 0 ? <><b>역할 지정을 기다리는 계정 {waiting}명</b>이 있습니다.</> : '역할 지정을 기다리는 계정이 없습니다.'} 이름을 누르면 상세 영역에서 고칩니다.</p>
              <div className="lineage wide-first">
                <UserTable users={users} selectedId={selectedId} onSelect={setSelectedId} />
                {selected ? <AssignmentForm key={`${selectedId}-${selected.user.app_user_row_version}`} identity={selected} reload={state.reload} /> : <div className="panel"><h2>역할·조직 지정</h2><p className="muted">목록에서 이름을 누르면 그 사용자의 역할과 소속 조직을 여기서 바꿉니다.</p></div>}
              </div>
            </>
          )
        }}
      </Async>
    </Page>
  )
}
