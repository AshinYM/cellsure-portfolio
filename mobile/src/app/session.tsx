import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { createClient, type Client } from '../api/client'
import { api } from '../api/endpoints'
import type { Identity } from '../api/types'
import * as native from './native'

// 앱 로그인 상태(CELL-216). 토큰은 기기 저장소(Capacitor Preferences)에 두고, BE에는 해시만 있다.
// 로그인: 시스템 브라우저로 BE /auth/mobile/start → Google → cellsure://auth?code= → 코드를 앱 토큰으로.

const DEFAULT_API = import.meta.env.VITE_CELLSURE_API
  ?? (import.meta.env.DEV && !native.isNative() ? '/api/v1' : 'http://10.0.2.2:8080/api/v1')
const DEFAULT_WEB = import.meta.env.VITE_CELLSURE_WEB ?? 'http://10.0.2.2:5173'
const KEYS = { token: 'cellsure.token', api: 'cellsure.api', web: 'cellsure.web' }

export interface Session {
  status: 'loading' | 'signed-out' | 'signed-in'
  me: Identity | null
  apiBase: string
  webBase: string
  client: Client
  error: string | null
  startGoogleLogin: () => Promise<void>
  finishLogin: (url: string) => Promise<void>
  devLogin: (appUserId: string) => Promise<void>
  logout: () => Promise<void>
  setServers: (apiBase: string, webBase: string) => Promise<void>
  clearError: () => void
}

const SessionContext = createContext<Session | null>(null)

export function useSession(): Session {
  const session = useContext(SessionContext)
  if (!session) throw new Error('SessionProvider 밖입니다.')
  return session
}

/** BE 주소에서 로그인 시작 주소를 만든다. http://h:8080/api/v1 → http://h:8080/api/v1/auth/mobile/start */
const loginStartUrl = (apiBase: string): string => apiBase.replace(/\/+$/, '') + '/auth/mobile/start'

/** cellsure://auth?code=… 에서 코드 또는 오류 */
function parseAuthUrl(url: string): { code: string } | { error: string } | null {
  if (!url.startsWith('cellsure://auth')) return null
  const query = new URLSearchParams(url.split('?')[1] ?? '')
  const code = query.get('code')
  if (code) return { code }
  return { error: query.get('error') ?? 'unknown' }
}

type InitialSession = Partial<{ token: string; apiBase: string; webBase: string }>

const DEV_LOGIN_DISABLED = '이 서버는 개발용 로그인을 쓰지 않아요(CELLSURE_DEV_USER_HEADER가 꺼져 있음).'

function devLoginErrorMessage(e: unknown): string {
  if (e instanceof Error && 'status' in e && (e as { status: number }).status === 404) return DEV_LOGIN_DISABLED
  return e instanceof Error ? e.message : '로그인하지 못했어요.'
}

/** 앱을 열면 저장한 토큰으로 들어가 본다 */
function useRestoreSession(opts: {
  initial: InitialSession | undefined
  enter: (base: string, newToken: string) => Promise<void>
  signOutLocally: () => Promise<void>
  setApiBase: (base: string) => void
  setWebBase: (base: string) => void
  setStatus: (status: Session['status']) => void
}) {
  const { initial, enter, signOutLocally, setApiBase, setWebBase, setStatus } = opts
  useEffect(() => {
    let alive = true
    void (async () => {
      const [savedToken, savedApi, savedWeb] = await Promise.all([native.load(KEYS.token), native.load(KEYS.api), native.load(KEYS.web)])
      const base = savedApi ?? initial?.apiBase ?? DEFAULT_API
      if (!alive) return
      setApiBase(base)
      setWebBase(savedWeb ?? initial?.webBase ?? DEFAULT_WEB)
      const t = savedToken ?? initial?.token ?? null
      if (!t) return setStatus('signed-out')
      try {
        await enter(base, t)
      } catch {
        if (alive) await signOutLocally()
      }
    })()
    return () => {
      alive = false
    }
    // 처음 한 번만(저장한 토큰으로 들어가 보기)
  }, [])
}

/** 딥링크로 받은 코드를 앱 토큰으로 바꿔 들어간다 */
function useFinishLogin(apiBase: string, enter: (base: string, newToken: string) => Promise<void>, setError: (message: string | null) => void) {
  return useCallback(async (url: string) => {
    const parsed = parseAuthUrl(url)
    if (!parsed) return
    await native.closeExternal()
    if ('error' in parsed) {
      setError('Google 로그인에 실패했어요. 다시 시도해 주세요.')
      return
    }
    try {
      const issued = await api.exchangeCode(createClient({ baseUrl: apiBase, token: null }), parsed.code)
      await enter(apiBase, issued.mobile_token)
      setError(null)
    } catch (e) {
      setError(e instanceof Error ? e.message : '로그인하지 못했어요.')
    }
  }, [apiBase, enter, setError])
}

function useSessionActions(deps: {
  apiBase: string
  client: Client
  enter: (base: string, newToken: string) => Promise<void>
  signOutLocally: () => Promise<void>
  setError: (message: string | null) => void
  setApiBase: (base: string) => void
  setWebBase: (base: string) => void
}) {
  const { apiBase, client, enter, signOutLocally, setError, setApiBase, setWebBase } = deps
  return {
    startGoogleLogin: async () => {
      setError(null)
      await native.openExternal(loginStartUrl(apiBase))
    },
    devLogin: async (appUserId: string) => {
      setError(null)
      try {
        const issued = await api.devToken(createClient({ baseUrl: apiBase, token: null }), appUserId.trim())
        await enter(apiBase, issued.mobile_token)
      } catch (e) {
        setError(devLoginErrorMessage(e))
      }
    },
    logout: async () => {
      await native.stopPush()
      await api.logout(client).catch(() => undefined)   // 서버에 못 닿아도 이 기기에서는 나간다
      await signOutLocally()
    },
    setServers: async (nextApi: string, nextWeb: string) => {
      await native.save(KEYS.api, nextApi.trim())
      await native.save(KEYS.web, nextWeb.trim())
      setApiBase(nextApi.trim())
      setWebBase(nextWeb.trim())
    },
    clearError: () => setError(null),
  }
}

export function SessionProvider({ children, initial }: { children: ReactNode; initial?: InitialSession }) {
  const [status, setStatus] = useState<Session['status']>('loading')
  const [token, setToken] = useState<string | null>(null)
  const [me, setMe] = useState<Identity | null>(null)
  const [apiBase, setApiBase] = useState(initial?.apiBase ?? DEFAULT_API)
  const [webBase, setWebBase] = useState(initial?.webBase ?? DEFAULT_WEB)
  const [error, setError] = useState<string | null>(null)
  const signOutRef = useRef<() => void>(() => undefined)
  const tokenRef = useRef<string | null>(null)
  tokenRef.current = token

  // 401이면 로그인 화면으로. 단, 지금 쓰는 토큰의 401일 때만이다. 로그아웃 직전에 보낸 요청(끊긴 옛 토큰)의
  // 401이 다시 로그인한 새 세션을 쫓아내지 않게(실기기에서 계정을 바꿀 때 발견).
  const client = useMemo(
    () => createClient({
      baseUrl: apiBase, token,
      onUnauthorized: () => { if (token && tokenRef.current === token) signOutRef.current() },
    }),
    [apiBase, token],
  )

  const signOutLocally = useCallback(async () => {
    await native.save(KEYS.token, null)
    setToken(null)
    setMe(null)
    setStatus('signed-out')
  }, [])
  signOutRef.current = () => {
    setError('로그인이 끝났어요. 다시 로그인해 주세요.')
    void signOutLocally()
  }

  const enter = useCallback(async (base: string, newToken: string) => {
    const identity = await api.me(createClient({ baseUrl: base, token: newToken }))
    await native.save(KEYS.token, newToken)
    setToken(newToken)
    setMe(identity)
    setStatus('signed-in')
  }, [])

  useRestoreSession({ initial, enter, signOutLocally, setApiBase, setWebBase, setStatus })
  const finishLogin = useFinishLogin(apiBase, enter, setError)
  useEffect(() => native.onAppUrl((url) => void finishLogin(url)), [finishLogin])
  const actions = useSessionActions({ apiBase, client, enter, signOutLocally, setError, setApiBase, setWebBase })

  const value: Session = { status, me, apiBase, webBase, client, error, finishLogin, ...actions }
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>
}
