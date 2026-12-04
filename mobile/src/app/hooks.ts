import { useCallback, useEffect, useRef, useState } from 'react'
import { onResume } from './native'

const DEFAULT_POLL_INTERVAL_MS = 20_000
/** 이 폭 이상(태블릿 가로)이면 두 칸 */
const WIDE_MIN_WIDTH_PX = 840

export interface Loaded<T> {
  data: T | null
  error: string | null
  loading: boolean
  reload: () => Promise<void>
}

/**
 * 불러오기 + 주기적으로 다시 불러오기. 푸시가 없는 빌드에서도 새 확인 건이 보이게 화면이 보일 때만 다시 묻는다.
 * 다시 불러올 때 실패하면 이전 자료를 그대로 두고 오류만 알린다(화면이 비지 않게).
 */
export function useLoad<T>(load: () => Promise<T>, deps: readonly unknown[], intervalMs = DEFAULT_POLL_INTERVAL_MS): Loaded<T> {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const loadRef = useRef(load)
  loadRef.current = load

  const reload = useCallback(async () => {
    try {
      const next = await loadRef.current()
      setData(next)
      setError(null)
    } catch (e) {
      setError(e instanceof Error ? e.message : '불러오지 못했습니다.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    setLoading(true)
    setData(null)
    void reload()
    if (intervalMs <= 0) return undefined
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') void reload()
    }, intervalMs)
    const stopResume = onResume(() => void reload())
    return () => {
      window.clearInterval(timer)
      stopResume()
    }
    // deps는 부르는 쪽이 정한다
  }, deps)

  return { data, error, loading, reload }
}

/** 화면 폭이 넓으면(태블릿 가로, 840px 이상) 두 칸 */
export function useWide(min = WIDE_MIN_WIDTH_PX): boolean {
  const query = `(min-width: ${min}px)`
  const [wide, setWide] = useState(() => typeof window.matchMedia === 'function' && window.matchMedia(query).matches)
  useEffect(() => {
    if (typeof window.matchMedia !== 'function') return undefined
    const media = window.matchMedia(query)
    const listener = () => setWide(media.matches)
    media.addEventListener('change', listener)
    return () => media.removeEventListener('change', listener)
  }, [query])
  return wide
}
