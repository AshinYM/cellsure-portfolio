import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { matchPath, useInRouterContext, useLocation, useNavigate } from 'react-router'
import { ApiError } from '../api/client'
import { api } from '../api/endpoints'
import type { Cycle, Identity, Organization, Template } from '../api/schema'
import mascot from '../assets/mascot.png'
import { Async, Banner, useAction } from '../components/ui'
import { CYCLE_STATUS, label, RESPONSIBILITY, ROLE } from '../domain/codes'
import { clearSourceFileCache } from '../screens/agent/sourceFile'
import { useAsync } from './hooks'
import { NAV } from './nav'

export type OrgMember = { name: string; responsibility: string }
// 책임 정을 먼저, 부를 다음에 보인다(값 이름의 알파벳 순서에 기대지 않는다).
const rank = (responsibility: string) => (responsibility === RESPONSIBILITY.PRIMARY ? 0 : 1)

type SessionData = {
  isPlanning: boolean
  organizations: Organization[]
  templates: Template[]
  cycles: Cycle[]
  orgName: (organizationId: string | null | undefined) => string
  /** 이름을 알 수 없는 사용자는 줄표로 적는다(조직 담당자는 사용자 목록을 볼 수 없다) */
  userName: (userId: string | null | undefined) => string
  /** 조직의 책임 정·부. 사용자 목록을 볼 수 있는 경영기획에게만 채워진다 */
  orgMembers: (organizationId: string) => OrgMember[]
}

type Session = SessionData & {
  identity: Identity
  /** 역할·배정을 바꾼 뒤 이름·책임 정·부를 다시 읽는다 */
  reload: () => void
  /** 자기 배정은 저장 응답을 먼저 반영한다(API-AUTH-05). */
  assignmentSaved: (identity: Identity) => void
}

const SessionContext = createContext<Session | null>(null)

const hasRole = (identity: Identity) => identity.user.app_user_role === ROLE.ORG || identity.user.app_user_role === ROLE.PLANNING

async function loadSessionData(identity: Identity): Promise<SessionData> {
  const isPlanning = identity.user.app_user_role === ROLE.PLANNING
  const [organizations, templates, cycles, users] = await Promise.all([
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
    isPlanning, organizations, templates, cycles,
    orgName: (id) => (id && orgNames.get(id)) || '—',
    userName: (id) => (id && userNames.get(id)) || '—',
    orgMembers: (id) => (isPlanning ? members.filter((m) => m.organizationId === id).sort((a, b) => rank(a.responsibility) - rank(b.responsibility)) : []),
  }
}

const IDENTITY_CHECK_INTERVAL_MS = 10_000
const denied = (error: unknown) => error instanceof ApiError && (error.status === 401 || error.status === 403)

function useIdentity() {
  const [state, setState] = useState<{ data: Identity | undefined; error: unknown; loading: boolean }>({ data: undefined, error: null, loading: true })
  const latest = useRef(0)
  const pending = useRef(false)
  const reload = useCallback(async (force = true) => {
    if (!force && pending.current) return
    const call = ++latest.current
    pending.current = true
    if (force) setState((previous) => previous.data === undefined && !previous.loading ? { ...previous, loading: true } : previous)
    try {
      const data = await api.me()
      if (call !== latest.current) return
      setState({ data, error: null, loading: false })
      return data
    } catch (error) {
      if (call === latest.current) setState((previous) => ({ data: denied(error) ? undefined : previous.data, error, loading: false }))
    } finally {
      if (call === latest.current) pending.current = false
    }
  }, [])

  useEffect(() => {
    void reload()
    const recheckVisible = () => { if (document.visibilityState === 'visible') void reload(false) }
    const timer = window.setInterval(recheckVisible, IDENTITY_CHECK_INTERVAL_MS)
    window.addEventListener('focus', recheckVisible)
    document.addEventListener('visibilitychange', recheckVisible)
    return () => {
      latest.current += 1
      window.clearInterval(timer)
      window.removeEventListener('focus', recheckVisible)
      document.removeEventListener('visibilitychange', recheckVisible)
    }
  }, [reload])

  const acceptAssignment = useCallback((data: Identity) => {
    setState((previous) => {
      const current = previous.data?.user
      if (current?.app_user_id !== data.user.app_user_id || current.app_user_row_version > data.user.app_user_row_version) return previous
      return { data, error: null, loading: false }
    })
  }, [])
  return { ...state, reload, acceptAssignment }
}

function accessScope(identity: Identity): string {
  const { user, memberships } = identity
  const active = memberships.filter((m) => m.organization_member_active).map((m) => `${m.organization_id}:${m.organization_member_responsibility}`)
  return JSON.stringify([user.app_user_id, user.app_user_role, active.toSorted()])
}

function PlanningAccessRedirect({ identity }: { identity?: Identity }) {
  const previous = useRef<Identity | undefined>(undefined)
  const { pathname } = useLocation()
  const navigate = useNavigate()
  useEffect(() => {
    const before = previous.current?.user
    const current = identity?.user
    previous.current = identity
    if (before?.app_user_role !== ROLE.PLANNING || current?.app_user_id !== before.app_user_id || current.app_user_role === ROLE.PLANNING) return
    if (NAV.some((group) => group.planningOnly && group.items.some(({ to }) => matchPath(to, pathname)))) {
      void navigate('/home', { replace: true })
    }
  }, [identity, navigate, pathname])
  return null
}

/** Google 공식 Identity 브랜딩 4색 G 마크(G-01). */
function GoogleMark() {
  return (
    <svg width="20" height="20" viewBox="0 0 18 18" aria-hidden="true">
      <path fill="#4285F4" d="M17.64 9.2c0-.64-.06-1.25-.16-1.84H9v3.48h4.84a4.14 4.14 0 0 1-1.8 2.72v2.26h2.92c1.7-1.57 2.68-3.88 2.68-6.62Z" />
      <path fill="#34A853" d="M9 18c2.43 0 4.47-.8 5.96-2.18l-2.92-2.26c-.8.54-1.84.86-3.04.86-2.34 0-4.33-1.58-5.04-3.71H.96v2.33A9 9 0 0 0 9 18Z" />
      <path fill="#FBBC05" d="M3.96 10.71a5.41 5.41 0 0 1 0-3.42V4.96H.96a9 9 0 0 0 0 8.08l3-2.33Z" />
      <path fill="#EA4335" d="M9 3.58c1.32 0 2.51.45 3.44 1.35l2.58-2.59C13.46.89 11.43 0 9 0A9 9 0 0 0 .96 4.96l3 2.33C4.67 5.16 6.66 3.58 9 3.58Z" />
    </svg>
  )
}

/** 로그인(UI-01)과 역할 지정 대기. 틀(내비) 없이 서비스 이름과 안내만 보인다. */
function Gate({ title, children }: { title: string; children: ReactNode }) {
  useEffect(() => {
    document.title = `${title} · CellSure`
  }, [title])

  return (
    <main className="gate">
      <div className="gate-brand">
        <div className="gate-wordmark">
          <img src={mascot} alt="" width="180" height="118" />
          <span>CellSure</span>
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

/** 같은 출처 상대 경로만 복귀 주소로 허용한다(UI-01). 그 외는 업무 홈(/)으로 보낸다. */
function safeReturnTo(raw: string | null): string {
  if (!raw || !raw.startsWith('/') || raw.startsWith('//')) return '/'
  return raw
}

function SignIn() {
  // 서버 리다이렉트로 온 주소라 라우터 밖에서도 읽을 수 있게 브라우저 주소를 직접 본다.
  const params = new URLSearchParams(window.location.search)
  const failed = params.get('login') === LOGIN_FAILED
  const returnTo = safeReturnTo(failed ? params.get('return_to') : window.location.pathname + window.location.search + window.location.hash)
  const loginUrl = '/api/v1/auth/google?' + new URLSearchParams({ return_to: returnTo })
  return (
    <Gate title="로그인이 필요합니다">
      <p className="gate-lead">사내 Google 계정으로 로그인하면 업무 홈으로 이동합니다. 알림 링크로 들어온 경우 해당 화면으로 바로 돌아갑니다.</p>
      {failed && <Banner tone="warn"><span><b>Google 로그인에 실패했습니다.</b> 사내 계정을 확인하고 다시 시도하세요.</span></Banner>}
      <a className="btn btn-google" href={loginUrl}>
        <GoogleMark />
        <span>{failed ? 'Google로 다시 로그인' : 'Google로 로그인'}</span>
      </a>
      <p className="gate-help">권한이 아직 없다면 로그인 후 경영기획 담당자에게 역할 지정을 요청하세요.</p>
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

function ScopedSession({ identity, refresh, acceptAssignment, children }: {
  identity: Identity; refresh: () => Promise<Identity | undefined>; acceptAssignment: (identity: Identity) => void; children: ReactNode
}) {
  const state = useAsync(() => loadSessionData(identity), [])
  const reloadData = state.reload
  const scope = accessScope(identity)
  const reload = useCallback(() => {
    void refresh().then((current) => {
      if (current && accessScope(current) === scope) reloadData()
    })
  }, [refresh, reloadData, scope])
  const assignmentSaved = (saved: Identity) => {
    acceptAssignment(saved)
    reload()
  }
  useEffect(() => clearSourceFileCache, [])
  return (
    <Async state={state}>
      {(data) => <SessionContext.Provider value={{ ...data, identity, reload, assignmentSaved }}>{children}</SessionContext.Provider>}
    </Async>
  )
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const state = useIdentity()
  const inRouter = useInRouterContext()
  if (state.error instanceof ApiError && state.error.status === 401) return <SignIn />
  return (
    <>
      {inRouter && <PlanningAccessRedirect identity={state.data} />}
      <Async state={state}>
        {(identity) => hasRole(identity) ? (
          // 기존 업무 데이터와 진행 중인 조회를 새 역할·조직 범위에 넘기지 않는다(FR-M8-03).
          <ScopedSession key={accessScope(identity)} identity={identity} refresh={state.reload} acceptAssignment={state.acceptAssignment}>{children}</ScopedSession>
        ) : <Waiting identity={identity} onRecheck={state.reload} />}
      </Async>
    </>
  )
}

export function useSession(): Session {
  const session = useContext(SessionContext)
  if (!session) throw new Error('SessionProvider 밖에서 useSession을 불렀습니다.')
  return session
}

/** 재개된 선행 월을 먼저 처리하고, 열린 회차가 없으면 가장 최근 마감 회차를 보인다. */
export function useCurrentCycle(planningYear?: number): Cycle | undefined {
  const { cycles } = useSession()
  const candidates = planningYear === undefined ? cycles : cycles.filter((cycle) => cycle.collection_cycle_planning_year === planningYear)
  const ordered = candidates.toSorted((a, b) => a.collection_cycle_collection_month.localeCompare(b.collection_cycle_collection_month))
  return ordered.find((c) => c.collection_cycle_status === CYCLE_STATUS.OPEN) ?? ordered.filter((c) => c.collection_cycle_status === CYCLE_STATUS.CLOSED).at(-1)
}
