import { useCallback, useEffect, useRef, useState } from 'react'

export interface AsyncState<T> {
  data: T | undefined
  error: unknown
  loading: boolean
  reload: () => void
}

type Loaded<T> = { data: T | undefined; error: unknown; loading: boolean; deps: readonly unknown[] }
const sameDeps = (a: readonly unknown[], b: readonly unknown[]) => a.length === b.length && a.every((value, index) => Object.is(value, b[index]))

/**
 * 불러오기 상태. 같은 조건을 다시 불러오는 동안(reload)에는 이전 데이터를 그대로 보여 화면이 깜박이지 않게 한다.
 * 조건(deps)이 바뀌면 이전 데이터를 바로 감춘다. 다른 버전·원장의 숫자가 새 조건의 이름 아래 보이면 안 되기 때문이다.
 */
export function useAsync<T>(load: () => Promise<T>, deps: readonly unknown[]): AsyncState<T> {
  const [state, setState] = useState<Loaded<T>>({ data: undefined, error: null, loading: true, deps })
  const [tick, setTick] = useState(0)
  const latest = useRef(0)

  useEffect(() => {
    const call = ++latest.current
    setState((previous) => (sameDeps(previous.deps, deps) ? { ...previous, loading: true } : { data: undefined, error: null, loading: true, deps }))
    load().then(
      (data) => call === latest.current && setState({ data, error: null, loading: false, deps }),
      // 다시 불러오기가 실패해도 이미 보이던 데이터는 지우지 않는다. 오류는 함께 알린다(Async).
      (error: unknown) => call === latest.current && setState((previous) => ({ ...previous, error, loading: false })),
    )
    // load는 매 렌더 새로 만들어지는 함수라 넣지 않고, 호출하는 쪽이 준 deps가 바뀔 때만 다시 부른다.
  }, [...deps, tick]) // eslint-disable-line react-hooks/exhaustive-deps

  const reload = useCallback(() => setTick((value) => value + 1), [])
  // effect가 돌기 전의 첫 렌더에서도 낡은 데이터가 보이지 않도록 렌더 때 조건을 견준다.
  const current = sameDeps(state.deps, deps)
  return { data: current ? state.data : undefined, error: current ? state.error : null, loading: current ? state.loading : true, reload }
}

export type Theme = 'system' | 'light' | 'dark'
const THEME_KEY = 'cellsure.theme'

function readTheme(): string | null {
  try {
    return localStorage.getItem(THEME_KEY)
  } catch {
    return null // 저장소를 막아 둔 브라우저에서는 시스템 설정을 따른다.
  }
}

export function useTheme(): [Theme, (theme: Theme) => void] {
  const [theme, setTheme] = useState<Theme>(() => {
    const saved = readTheme()
    return saved === 'light' || saved === 'dark' ? saved : 'system'
  })
  const change = useCallback((next: Theme) => {
    setTheme(next)
    if (next === 'system') delete document.documentElement.dataset.theme
    else document.documentElement.dataset.theme = next
    try {
      if (next === 'system') localStorage.removeItem(THEME_KEY)
      else localStorage.setItem(THEME_KEY, next)
    } catch {
      // 저장소를 막아 둔 브라우저에서는 이번 화면에만 적용된다.
    }
  }, [])
  return [theme, change]
}
