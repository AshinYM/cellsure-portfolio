import { createContext, useContext, type ReactNode } from 'react'
import { ApiError } from '../api/client'
import { api } from '../api/endpoints'
import type { Cycle, Identity, Organization, Template } from '../api/schema'
import mascot from '../assets/mascot.png'
import { Async, useAction } from '../components/ui'
import { CYCLE_STATUS, label, RESPONSIBILITY, ROLE } from '../domain/codes'
import { useAsync } from './hooks'

export type OrgMember = { name: string; responsibility: string }
// 책임 정을 먼저, 부를 다음에 보인다(값 이름의 알파벳 순서에 기대지 않는다).
const rank = (responsibility: string) => (responsibility === RESPONSIBILITY.PRIMARY ? 0 : 1)

type Session = {
  identity: Identity
  isPlanning: boolean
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

async function loadSession(): Promise<Omit<Session, 'reload'>> {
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
    identity, isPlanning, organizations, templates, cycles,
    orgName: (id) => (id && orgNames.get(id)) || '—',
    userName: (id) => (id && userNames.get(id)) || '—',
    orgMembers: (id) => (isPlanning ? members.filter((m) => m.organizationId === id).sort((a, b) => rank(a.responsibility) - rank(b.responsibility)) : []),
  }
}

/** 로그인(UI-01)과 역할 지정 대기. 틀(내비) 없이 서비스 이름과 안내만 보인다. */
function Gate({ title, children }: { title: string; children: ReactNode }) {
  return (
    <main className="gate">
      <div className="gate-brand">
        <div className="gate-wordmark"><img src={mascot} alt="" width="54" height="35" /><span>CellSure</span></div>
        <div className="gate-intro">
          <p>경영계획 · 월별 마감</p>
          <h2>제출부터 승인까지,<br />월별 추정을 한곳에서</h2>
          <ol aria-label="월별 마감 흐름"><li>회신 접수</li><li>갭 소명</li><li>승인·집계</li></ol>
        </div>
      </div>
      <section className="gate-entry">
        <h1>{title}</h1>
        {children}
      </section>
    </main>
  )
}

/** 로그아웃(API-AUTH-08). 세션을 끊은 뒤 세션을 다시 읽어 로그인 화면(UI-01)으로 돌아간다. */
export function LogoutButton({ onDone, className = 'btn' }: { onDone: () => void; className?: string }) {
  const action = useAction()
  const logout = () => action.run(async () => {
    await api.logout()
    onDone()
  })
  return (
    <>
      <button type="button" className={className} disabled={action.busy} onClick={() => void logout()}>로그아웃</button>
      {action.error && <p role="alert">로그아웃하지 못했습니다. {action.error}</p>}
    </>
  )
}

/** BE가 Google 로그인 실패 뒤 돌려보내는 표시(API-AUTH-02 실패 Location `/?login=failed`). */
const LOGIN_FAILED = 'failed'

function SignIn() {
  // 서버 리다이렉트로 온 주소라 라우터 밖에서도 읽을 수 있게 브라우저 주소를 직접 본다.
  const params = new URLSearchParams(window.location.search)
  const failed = params.get('login') === LOGIN_FAILED
  const returnTo = failed ? (params.get('return_to') ?? '/') : window.location.pathname + window.location.search + window.location.hash
  const loginUrl = '/api/v1/auth/google?' + new URLSearchParams({ return_to: returnTo })
  return (
    <Gate title="로그인이 필요합니다">
      {failed && <p role="alert">Google 로그인에 실패했습니다. 계정을 확인하고 다시 시도하세요.</p>}
      <p>배정된 조직의 제출과 검토 업무를 시작하세요.</p>
      <a className="btn primary" href={loginUrl}>{failed ? 'Google로 다시 로그인' : 'Google로 로그인'}</a>
    </Gate>
  )
}

function Waiting({ identity, onRecheck }: { identity: Identity; onRecheck: () => void }) {
  return (
    <Gate title="역할 지정을 기다리고 있습니다">
      <p>{identity.user.app_user_display_name} 계정은 아직 {label(ROLE.NONE)} 상태입니다. 경영기획 담당자가 역할과 담당 조직을 지정하면 화면이 열립니다.</p>
      <button type="button" className="btn" onClick={onRecheck}>다시 확인</button>
      <LogoutButton onDone={onRecheck} />
    </Gate>
  )
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const state = useAsync(() => loadSession(), [])
  if (state.error instanceof ApiError && state.error.status === 401) return <SignIn />
  return (
    <Async state={state}>
      {(session) => (hasRole(session.identity) ? <SessionContext.Provider value={{ ...session, reload: state.reload }}>{children}</SessionContext.Provider> : <Waiting identity={session.identity} onRecheck={state.reload} />)}
    </Async>
  )
}

export function useSession(): Session {
  const session = useContext(SessionContext)
  if (!session) throw new Error('SessionProvider 밖에서 useSession을 불렀습니다.')
  return session
}

/** 지금 회차. 회차 선택·개폐 규칙은 TBD(D-14)라 열린 회차 가운데 가장 늦은 것을 쓰고, 열린 회차가 없으면 가장 늦은 회차를 쓴다. */
export function useCurrentCycle(planningYear?: number): Cycle | undefined {
  const { cycles } = useSession()
  const candidates = planningYear === undefined ? cycles : cycles.filter((cycle) => cycle.collection_cycle_planning_year === planningYear)
  return candidates.filter((c) => c.collection_cycle_status === CYCLE_STATUS.OPEN).at(-1) ?? candidates.at(-1)
}
