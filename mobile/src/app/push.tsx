import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { useNavigate, type NavigateFunction } from 'react-router'
import type { Client } from '../api/client'
import { api } from '../api/endpoints'
import { routeForLink } from '../domain/thread'
import * as native from './native'
import { useSession } from './session'

// 푸시(FN-MO-02). 로그인하면 FCM 토큰을 받아 BE에 이 기기로 등록하고(API-MO-05), 알림을 누르면 그 대화방으로 간다.
// 끄면 BE 등록을 지운다(API-MO-06). Firebase 설정이 없는 빌드는 아무것도 하지 않는다(native.pushAvailable).

interface Push {
  enabled: boolean
  error: string | null
  setEnabled: (on: boolean) => Promise<void>
}

const PushContext = createContext<Push>({ enabled: false, error: null, setEnabled: async () => undefined })
export const usePush = (): Push => useContext(PushContext)

const KEY = 'cellsure.push'

/** 알림 링크 → 대화방. 제안 링크면 제안을 읽어 그 버전·회차 방으로 */
async function openLinkedThread(client: Client, navigate: NavigateFunction, link: string | null): Promise<void> {
  const route = routeForLink(link)
  if (!route) return navigate('/threads')
  if (route.kind === 'version') return navigate(`/threads/version/${route.id}`)
  try {
    const p = await api.proposal(client, route.id)
    navigate(p.collection_cycle_id ? `/threads/cycle/${p.collection_cycle_id}` : `/threads/version/${p.document_version_id}`)
  } catch {
    navigate('/threads')   // 이미 다른 담당자가 처리했거나 볼 수 없는 제안
  }
}

export function PushProvider({ children }: { children: ReactNode }) {
  const session = useSession()
  const navigate = useNavigate()
  const [enabled, setEnabledState] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const stop = useRef<() => void>(() => undefined)
  const client = session.client

  const open = useCallback((link: string | null) => openLinkedThread(client, navigate, link), [client, navigate])

  const start = useCallback(async () => {
    stop.current()
    stop.current = await native.startPush({
      onToken: (token) => void api.registerDevice(client, token).then(() => setError(null))
        .catch(() => setError('이 기기를 알림 받을 곳으로 등록하지 못했어요.')),
      onOpen: (link) => void open(link),
      onError: setError,
    })
  }, [client, open])

  useEffect(() => {
    if (session.status !== 'signed-in' || !native.pushAvailable()) return undefined
    let alive = true
    void native.load(KEY).then((saved) => {
      if (!alive) return
      const on = saved !== 'off'
      setEnabledState(on)
      if (on) void start()
    })
    return () => {
      alive = false
      stop.current()
    }
  }, [session.status, start])

  const setEnabled = async (on: boolean) => {
    setEnabledState(on)
    await native.save(KEY, on ? null : 'off')
    if (on) return start()
    stop.current()
    await native.stopPush()
    await api.unregisterDevice(client).catch(() => undefined)
  }

  return <PushContext.Provider value={{ enabled, error, setEnabled }}>{children}</PushContext.Provider>
}
