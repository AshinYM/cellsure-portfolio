import { useState, type FormEvent } from 'react'
import { api } from '../api/endpoints'
import type { Identity, User } from '../api/schema'
import { useAsync } from '../app/hooks'
import { useSession } from '../app/session'
import { Async, Dialog, Empty, Page, SortHeader, useAction, useToast, type SortDirection } from '../components/ui'
import { label, RESPONSIBILITY, ROLE } from '../domain/codes'

type Draft = { organizationId: string; responsibility: string; active: boolean; rowVersion?: number }

const ROLES = [ROLE.ORG, ROLE.PLANNING]
const LEGEND_STYLE = { padding: 0, marginBottom: 4, fontSize: 12, fontWeight: 600 }
const FIELDSET_STYLE = { border: 0, padding: 0, margin: '0 0 14px' }
/** 12/1 PM 결정: 정은 조직마다 필수이고 바꿀 때까지 이어 맡는다. 부는 권한을 더 주는 자리라 필수가 아니다(서버가 정 0명 변경을 409로 막는다). */
const RESPONSIBILITY_RULE = '정은 조직마다 꼭 한 명 이상 있어야 합니다. 바꿀 때는 새 정을 먼저 지정한 뒤 기존 정을 해제합니다. 부는 없어도 됩니다.'

type UserSortKey = 'name' | 'role' | 'active'
type UserSort = { key: UserSortKey; dir: Exclude<SortDirection, null> } | null

function sortUsers(users: Identity[], sort: UserSort): Identity[] {
  if (!sort) return users
  const factor = sort.dir === 'asc' ? 1 : -1
  return users.toSorted((a, b) => {
    if (sort.key === 'name') return a.user.app_user_display_name.localeCompare(b.user.app_user_display_name, 'ko') * factor
    if (sort.key === 'role') return label(a.user.app_user_role).localeCompare(label(b.user.app_user_role), 'ko') * factor
    return (Number(a.user.app_user_active) - Number(b.user.app_user_active)) * factor
  })
}

const nextUserSort = (current: UserSort, key: UserSortKey): UserSort => {
  if (current?.key !== key) return { key, dir: 'asc' }
  return current.dir === 'asc' ? { key, dir: 'desc' } : null
}

function UserTable({ users, selectedId, onSelect }: { users: Identity[]; selectedId: string; onSelect: (userId: string) => void }) {
  const { orgName } = useSession()
  const [sort, setSort] = useState<UserSort>(null)
  const waitingForRole = ({ user }: Identity) => user.app_user_role === ROLE.NONE
  const assignments = (identity: Identity) => identity.memberships.filter((m) => m.organization_member_active).map((m) => `${orgName(m.organization_id)} (${label(m.organization_member_responsibility)})`).join(', ')
  if (users.length === 0) return <div className="panel"><Empty title="조건에 맞는 사용자가 없습니다" /></div>
  const ordered = sortUsers(users, sort)
  const dirOf = (key: UserSortKey): SortDirection => (sort?.key === key ? sort.dir : null)
  return (
    <div className="table-wrap">
      <table className="data users-table">
        <thead>
          <tr>
            <SortHeader label="표시명" direction={dirOf('name')} onToggle={() => setSort((s) => nextUserSort(s, 'name'))} />
            <th>이메일</th>
            <SortHeader label="역할" direction={dirOf('role')} onToggle={() => setSort((s) => nextUserSort(s, 'role'))} />
            <th>담당 조직</th>
            <SortHeader label="활성" direction={dirOf('active')} onToggle={() => setSort((s) => nextUserSort(s, 'active'))} />
          </tr>
        </thead>
        <tbody>
          {ordered.map((identity) => {
            const picked = identity.user.app_user_id === selectedId
            const classes = [waitingForRole(identity) ? 'attention' : '', picked ? 'picked' : ''].filter(Boolean).join(' ') || undefined
            return (
              <tr key={identity.user.app_user_id} className={classes}>
                <th scope="row" className="cell-btn">
                  <button
                    type="button"
                    className="user-pick-btn"
                    aria-label={identity.user.app_user_display_name}
                    aria-pressed={picked}
                    onClick={() => onSelect(identity.user.app_user_id)}
                  >
                    <span>{identity.user.app_user_display_name}</span>
                  </button>
                </th>
                <td className="muted" data-label="이메일">{identity.user.app_user_email}</td>
                <td data-label="역할">{label(identity.user.app_user_role)}</td>
                <td data-label="담당 조직">{assignments(identity) || '—'}</td>
                <td data-label="활성">{identity.user.app_user_active ? <span className="tag ok">활성</span> : <span className="tag">비활성</span>}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

/** 담당 조직 추가·해제와 책임 정·부. 해제한 배정은 지우지 않고 비활성으로 보낸다(API-AUTH-05). */
function OrgAssignments({ drafts, onChange, isLocked }: { drafts: Draft[]; onChange: (next: Draft[]) => void; isLocked: boolean }) {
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
    <fieldset className="field" style={FIELDSET_STYLE} disabled={isLocked}>
      <legend className="label" style={LEGEND_STYLE}>담당 조직</legend>
      {isLocked
        ? <p className="hint">경영기획은 전체 조직을 보므로 담당 조직을 지정하지 않습니다.</p>
        : <p className="hint">{RESPONSIBILITY_RULE}</p>}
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
      if (!(user.app_user_id === session.identity.user.app_user_id && role !== ROLE.PLANNING)) reload()
      session.reload()
    })
  }
  return (
    <form onSubmit={submit} noValidate>
      <h2>{user.app_user_display_name}</h2>
      <fieldset className="field" style={FIELDSET_STYLE}>
        <legend className="label" style={LEGEND_STYLE}>역할</legend>
        <div className="choice">
          {ROLES.map((value) => <label key={value}><input type="radio" name="role" checked={role === value} onChange={() => setRole(value)} />{label(value)}</label>)}
        </div>
        <span className="hint">경영기획은 전체 조직을 봅니다. 조직 담당자는 담당 조직의 자료만 봅니다.</span>
      </fieldset>
      <OrgAssignments drafts={drafts} onChange={setDrafts} isLocked={role === ROLE.PLANNING} />
      {save.error && <p className="form-error" role="alert">{save.error}</p>}
      <button type="submit" className="btn primary" disabled={save.busy || !ROLES.some((value) => value === role)}>{save.busy ? '저장하는 중…' : '역할·조직 저장'}</button>
    </form>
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

/** 사용자 역할·조직 지정(UI-02). 로그인 계정만으로는 소속을 알 수 없어 경영기획이 지정한다. */
export function Users() {
  const state = useAsync(() => api.users(), [])
  const [selectedId, setSelectedId] = useState('')
  const [roleFilter, setRoleFilter] = useState('')
  const [search, setSearch] = useState('')
  const onDeleted = (userId: string) => {
    setSelectedId((current) => current === userId ? '' : current)
    state.reload()
  }
  return (
    <Page title="사용자 관리" purpose="사용자의 역할, 담당 조직, 정·부 담당을 지정합니다. 변경은 감사 기록에 남습니다.">
      <Async state={state}>
        {(users) => {
          if (users.length === 0) return <Empty title="가입한 사용자가 없습니다" />
          const waitingForRole = ({ user }: Identity) => user.app_user_role === ROLE.NONE
          const orderedUsers = users.toSorted((a, b) => Number(waitingForRole(b)) - Number(waitingForRole(a)))
          const waiting = orderedUsers.filter(waitingForRole).length
          const keyword = search.trim().toLowerCase()
          const filtered = orderedUsers.filter(({ user }) => {
            if (roleFilter && user.app_user_role !== roleFilter) return false
            if (!keyword) return true
            return user.app_user_display_name.toLowerCase().includes(keyword) || user.app_user_email.toLowerCase().includes(keyword)
          })
          const activeId = selectedId && filtered.some((u) => u.user.app_user_id === selectedId)
            ? selectedId
            : (filtered[0]?.user.app_user_id ?? '')
          const selected = filtered.find((u) => u.user.app_user_id === activeId)
          const filterOptions = [
            { code: '', text: '전체', count: orderedUsers.length },
            { code: ROLE.NONE, text: '역할 대기', count: waiting },
            { code: ROLE.PLANNING, text: '경영기획', count: orderedUsers.filter((u) => u.user.app_user_role === ROLE.PLANNING).length },
            { code: ROLE.ORG, text: '조직 담당자', count: orderedUsers.filter((u) => u.user.app_user_role === ROLE.ORG).length },
          ]
          return (
            <>
              <p className="lede" style={{ marginBottom: 12 }}>{waiting > 0 ? <><b>역할 지정을 기다리는 계정 {waiting}명</b>이 있습니다.</> : '역할 지정을 기다리는 계정이 없습니다.'} 이름을 누르면 오른쪽에서 역할과 담당 조직을 지정합니다.</p>
              <div className="filters">
                <div className="seg" role="group" aria-label="역할 필터">
                  {filterOptions.map((opt) => (
                    <button key={opt.code} type="button" aria-pressed={roleFilter === opt.code} onClick={() => setRoleFilter(opt.code)}>
                      {opt.text}<span className="count">{opt.count}</span>
                    </button>
                  ))}
                </div>
                <label className="grow">검색
                  <input type="search" aria-label="사용자 검색" placeholder="이름 또는 이메일 검색" value={search} onChange={(event) => setSearch(event.target.value)} />
                </label>
              </div>
              <div className="lineage wide-first">
                <UserTable users={filtered} selectedId={activeId} onSelect={setSelectedId} />
                {selected ? (
                  <div className="panel" key={`${activeId}-${selected.user.app_user_row_version}`}>
                    <AssignmentForm identity={selected} reload={state.reload} />
                    {selected.user.app_user_role === ROLE.NONE && <UserDeletion user={selected.user} onDeleted={() => onDeleted(activeId)} />}
                  </div>
                ) : <div className="panel"><h2>역할·조직 지정</h2><p className="muted">목록에서 이름을 누르면 그 사용자의 역할과 소속 조직을 여기서 바꿉니다.</p></div>}
              </div>
            </>
          )
        }}
      </Async>
    </Page>
  )
}
