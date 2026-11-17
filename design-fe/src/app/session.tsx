import { createContext, useContext, type ReactNode } from 'react'
import { ApiError } from '../api/client'
import { api } from '../api/endpoints'
import type { Cycle, Identity, Organization, Template } from '../api/schema'
import mascot from '../assets/mascot.png'
import { Async } from '../components/ui'
import { CYCLE_STATUS, label, ROLE } from '../domain/codes'
import { useAsync } from './hooks'
import { MOCK_SIGN_IN_USER } from '../api/mock/shared'
import { MockUserSwitch, switchMockUser } from './MockUser'

export type OrgMember = { name: string; responsibility: string }

type Session = {
  identity: Identity
  isPlanning: boolean
  /** 목 서버로 띄웠는지. 합성 파일 넣기처럼 목에서만 뜻이 있는 조작을 가른다 */
  mock: boolean
  organizations: Organization[]
  templates: Template[]
  cycles: Cycle[]
  orgName: (organizationId: string | null | undefined) => string
  /** 이름을 알 수 없는 사용자는 줄표로 적는다(조직 담당자는 사용자 목록을 볼 수 없다) */
  userName: (userId: string | null | undefined) => string
  /** 조직의 책임 정·부. 사용자 목록을 볼 수 있는 경영기획에게만 채워진다 */
  orgMembers: (organizationId: string) => OrgMember[]
  /** 역할·배정을 바꾼 뒤 이름·책임 정·부를 다시 읽는다 */
  reload: () => void
}

const SessionContext = createContext<Session | null>(null)

const hasRole = (identity: Identity) => identity.user.app_user_role === ROLE.ORG || identity.user.app_user_role === ROLE.PLANNING

async function loadSession(mock: boolean): Promise<Omit<Session, 'reload'>> {
  const identity = await api.me()
  const isPlanning = identity.user.app_user_role === ROLE.PLANNING
  // 역할이 없는 계정은 /me 말고는 아무것도 부르지 않는다(자료 접근 없음, UI-01).
  const [organizations, templates, cycles, users]: [Organization[], Template[], Cycle[], Identity[]] = !hasRole(identity) ? [[], [], [], [identity]] : await Promise.all([
    api.organizations(),
    api.templates(),
    api.cycles(),
    // 사용자 목록은 경영기획만 볼 수 있다. 못 보면 자기 이름만 안다.
    isPlanning ? api.users().catch(() => [identity]) : Promise.resolve([identity]),
  ])
  const orgNames = new Map(organizations.map((o) => [o.organization_id, o.organization_name]))
  const userNames = new Map(users.map((u) => [u.user.app_user_id, u.user.app_user_display_name]))
  const members = users.flatMap((u) => u.memberships.filter((m) => m.organization_member_active).map((m) => ({ organizationId: m.organization_id, name: u.user.app_user_display_name, responsibility: m.organization_member_responsibility })))
  return {
    identity, isPlanning, mock, organizations, templates, cycles,
    orgName: (id) => (id && orgNames.get(id)) || '—',
    userName: (id) => (id && userNames.get(id)) || '—',
    orgMembers: (id) => (isPlanning ? members.filter((m) => m.organizationId === id).sort((a, b) => a.responsibility.localeCompare(b.responsibility)) : []),
  }
}

/** 로그인(UI-01)과 역할 지정 대기. 틀(내비) 없이 서비스 이름과 안내만 보인다. */
function Gate({ title, mock, current, children }: { title: string; mock: boolean; current: string; children: ReactNode }) {
  return (
    <main className="gate">
      <img src={mascot} alt="" width="132" height="87" />
      <p className="wordmark">Cell<i>Sure</i></p>
      <h1>{title}</h1>
      {children}
      {mock && <div className="gate-mock"><MockUserSwitch current={current} /></div>}
    </main>
  )
}

function SignIn({ mock }: { mock: boolean }) {
  return (
    <Gate title="로그인이 필요합니다" mock={mock} current="">
      <p>고정 양식 엑셀의 숫자를 읽고, 갭 소명·파일 승인·전사 추정 관리를 연결합니다.</p>
      {/* 목에는 Google 로그인 서버가 없어, 누르면 경영기획 담당자1로 들어간다. 다른 사용자는 아래 전환으로 고른다. */}
      {mock
        ? <button type="button" className="btn primary" onClick={() => switchMockUser(MOCK_SIGN_IN_USER)}>Google로 로그인</button>
        : <a className="btn primary" href="/api/v1/auth/google">Google로 로그인</a>}
      <p className="muted">로그인하면 지정된 역할과 조직에 맞는 화면이 열립니다.</p>
    </Gate>
  )
}

function Waiting({ identity, mock, onRecheck }: { identity: Identity; mock: boolean; onRecheck: () => void }) {
  return (
    <Gate title="역할 지정을 기다리고 있습니다" mock={mock} current={identity.user.app_user_id}>
      <p>{identity.user.app_user_display_name} 계정은 아직 {label(ROLE.NONE)} 상태입니다. 경영기획 담당자가 역할과 담당 조직을 지정하면 화면이 열립니다.</p>
      <button type="button" className="btn" onClick={onRecheck}>다시 확인</button>
    </Gate>
  )
}

export function SessionProvider({ children, mock = false }: { children: ReactNode; mock?: boolean }) {
  const state = useAsync(() => loadSession(mock), [mock])
  if (state.error instanceof ApiError && state.error.status === 401) return <SignIn mock={mock} />
  return (
    <Async state={state}>
      {(session) => (hasRole(session.identity) ? <SessionContext.Provider value={{ ...session, reload: state.reload }}>{children}</SessionContext.Provider> : <Waiting identity={session.identity} mock={mock} onRecheck={state.reload} />)}
    </Async>
  )
}

export function useSession(): Session {
  const session = useContext(SessionContext)
  if (!session) throw new Error('SessionProvider 밖에서 useSession을 불렀습니다.')
  return session
}

/** 지금 회차. 회차 선택·개폐 규칙은 TBD(D-14)라 열린 회차 가운데 가장 늦은 것을 쓰고, 열린 회차가 없으면 가장 늦은 회차를 쓴다. */
export function useCurrentCycle(): Cycle | undefined {
  const { cycles } = useSession()
  return cycles.filter((c) => c.collection_cycle_status === CYCLE_STATUS.OPEN).at(-1) ?? cycles.at(-1)
}
