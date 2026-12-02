import { useState } from 'react'
import { api } from '../api/endpoints'
import type { Identity } from '../api/schema'
import { useAsync } from '../app/hooks'
import { useSession } from '../app/session'
import { Async, Empty, Page, SortHeader, type SortDirection } from '../components/ui'
import { label, ROLE } from '../domain/codes'
import { UserAssignDialog } from './UserAssignDialog'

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

/** 사용자 역할·조직 지정(UI-02). 로그인 계정만으로는 소속을 알 수 없어 경영기획이 지정한다. */
export function Users() {
  const state = useAsync(() => api.users(), [])
  const [selectedId, setSelectedId] = useState('')
  const [roleFilter, setRoleFilter] = useState('')
  const [search, setSearch] = useState('')
  const closeDialog = () => setSelectedId('')
  const onDeleted = () => {
    closeDialog()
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
          const selected = orderedUsers.find((u) => u.user.app_user_id === selectedId)
          const filterOptions = [
            { code: '', text: '전체', count: orderedUsers.length },
            { code: ROLE.NONE, text: '역할 대기', count: waiting },
            { code: ROLE.PLANNING, text: '경영기획', count: orderedUsers.filter((u) => u.user.app_user_role === ROLE.PLANNING).length },
            { code: ROLE.ORG, text: '조직 담당자', count: orderedUsers.filter((u) => u.user.app_user_role === ROLE.ORG).length },
          ]
          return (
            <>
              <p className="lede" style={{ marginBottom: 12 }}>{waiting > 0 ? <><b>역할 지정을 기다리는 계정 {waiting}명</b>이 있습니다.</> : '역할 지정을 기다리는 계정이 없습니다.'} 이름을 누르면 역할, 담당 조직, 정·부를 단계별로 지정합니다.</p>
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
              <UserTable users={filtered} selectedId={selectedId} onSelect={setSelectedId} />
              {selected && <UserAssignDialog key={`${selectedId}-${selected.user.app_user_row_version}`} identity={selected} reload={state.reload} onClose={closeDialog} onDeleted={onDeleted} />}
            </>
          )
        }}
      </Async>
    </Page>
  )
}
